"""Чтение файлов телеметрии iRacing (.ibt).

Раскладка файла:
    0    заголовок, 12 int32
    48   var_buf[4], по 4 int32 — у дискового файла используется только нулевой
    112  дисковый подзаголовок: дата старта, времена, число кругов и записей
    ...  varHeader'ы по 144 Б, по одному на канал
    ...  session info (см. session_info.py)
    ...  плотный массив записей по buf_len байт

Каналы читаются одним np.frombuffer со structured dtype: у типичного файла
283 канала и 56 тысяч записей, поканальные seek'и на таком объёме неоправданно
медленные, а весь буфер описывается одним dtype с явными offsets.
"""

from __future__ import annotations

import hashlib
import mmap
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .session_info import SessionInfo, parse as parse_session_info

_HEADER = struct.Struct("<12i")
_VAR_BUF = struct.Struct("<4i")
_DISK_SUB = struct.Struct("<qddii")
_VAR_HEADER_SIZE = 144
_DISK_SUB_OFFSET = 112

#: Типы iRacing -> типы numpy.
_TYPES: dict[int, str] = {
    0: "S1",  # char
    1: "?",  # bool
    2: "<i4",  # int
    3: "<u4",  # bitfield
    4: "<f4",  # float
    5: "<f8",  # double
}

#: Каналы пилотажа и разметки — на них держится анализ мастерства.
_DRIVER_CHANNELS: tuple[str, ...] = (
    "SessionTime",
    "SessionNum",
    "Lap",
    "LapDist",
    "LapDistPct",
    "LapCurrentLapTime",
    "LapLastLapTime",
    "Speed",
    "RPM",
    "Gear",
    "Throttle",
    "Brake",
    "Clutch",
    "SteeringWheelAngle",
    "LatAccel",
    "LongAccel",
    "YawRate",
    "VelocityX",
    "VelocityY",
    "BrakeABSactive",
    "OnPitRoad",
    "PlayerTrackSurface",
    "PlayerCarMyIncidentCount",
    "PlayerCarPosition",
    "FuelLevel",
)

#: Углы машины для поканальных префиксов: левый/правый перёд, левый/правый зад.
CORNERS: tuple[str, ...] = ("LF", "RF", "LR", "RR")

#: Поканальные суффиксы, на которых работает инженер по сетапу. Раскрываются в
#: `<угол><суффикс>` (LFtempL, RRshockVel, ...). До подпроекта A проект их не
#: читал — это ровно те каналы, что отличают разбор машины от разбора пилота.
_CORNER_SUFFIXES: tuple[str, ...] = (
    "tempL", "tempM", "tempR",        # температура каркаса по ширине протектора
    "tempCL", "tempCM", "tempCR",     # температура поверхности за круг
    "wearL", "wearM", "wearR",        # остаток протектора
    "pressure", "coldPressure",       # горячее и холодное давление
    "shockVel", "shockDefl",          # скорость и ход амортизатора
    "rideHeight",                     # клиренс угла
    "speed",                          # скорость колеса: блокировки и пробуксовка
)

#: Поканальные каналы шин и шасси по всем четырём углам.
SETUP_CHANNELS: tuple[str, ...] = tuple(
    f"{corner}{suffix}" for corner in CORNERS for suffix in _CORNER_SUFFIXES
)

#: Условия заезда: сетап всегда «под условия», без них разбор половинчатый.
ENV_CHANNELS: tuple[str, ...] = ("FuelUsePerHour", "TrackTemp", "AirTemp", "TrackWetness")

#: Всё, что проект читает из .ibt. Отсутствующие в конкретном файле каналы
#: `read` молча пропускает, поэтому список безопасно держать широким.
DEFAULT_CHANNELS: tuple[str, ...] = _DRIVER_CHANNELS + SETUP_CHANNELS + ENV_CHANNELS

#: PlayerTrackSurface == 3 означает «на трассе». Остальное — вылет, пит или отсутствие.
TRACK_SURFACE_ON_TRACK = 3


class IbtError(RuntimeError):
    """Файл не является телеметрией iRacing или повреждён."""


@dataclass(frozen=True)
class Channel:
    """Описание канала из varHeader."""

    name: str
    type_id: int
    offset: int
    count: int
    unit: str
    description: str

    @property
    def numpy_format(self) -> str | tuple[str, int]:
        base = _TYPES[self.type_id]
        return base if self.count == 1 else (base, self.count)


class IbtFile:
    """Открытый .ibt. Используется как контекстный менеджер."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._fh = open(self.path, "rb")
        self._mm = mmap.mmap(self._fh.fileno(), 0, access=mmap.ACCESS_READ)
        try:
            self._parse_header()
        except Exception:
            self.close()
            raise

    # -- жизненный цикл -------------------------------------------------

    def __enter__(self) -> IbtFile:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        if getattr(self, "_mm", None) is not None:
            self._mm.close()
            self._mm = None
        if getattr(self, "_fh", None) is not None:
            self._fh.close()
            self._fh = None

    # -- разбор ---------------------------------------------------------

    def _parse_header(self) -> None:
        if len(self._mm) < _DISK_SUB_OFFSET + _DISK_SUB.size:
            raise IbtError(f"{self.path.name}: файл слишком мал для заголовка")

        fields = _HEADER.unpack_from(self._mm, 0)
        (
            self.version,
            self.status,
            self.tick_rate,
            self._si_update,
            self._si_len,
            self._si_offset,
            self.num_channels,
            self._var_header_offset,
            self.num_buffers,
            self.buffer_length,
        ) = fields[:10]

        if self.tick_rate <= 0 or self.buffer_length <= 0 or self.num_channels <= 0:
            raise IbtError(f"{self.path.name}: не похоже на .ibt (tick_rate={self.tick_rate})")

        _, self._data_offset, _, _ = _VAR_BUF.unpack_from(self._mm, 48)

        (
            self.session_start_date,
            self.session_start_time,
            self.session_end_time,
            self.session_lap_count,
            declared_records,
        ) = _DISK_SUB.unpack_from(self._mm, _DISK_SUB_OFFSET)

        available = (len(self._mm) - self._data_offset) // self.buffer_length
        # Заявленное число записей — ориентир, но обрезанный файл встречается
        # (краш сима, выход из бокса), поэтому доверяем фактическому размеру.
        self.num_records = min(available, declared_records) if declared_records > 0 else available
        if self.num_records <= 0:
            raise IbtError(f"{self.path.name}: нет записей телеметрии")

        self._channels: dict[str, Channel] = {}
        for i in range(self.num_channels):
            base = self._var_header_offset + i * _VAR_HEADER_SIZE
            type_id, offset, count = struct.unpack_from("<iii", self._mm, base)
            if type_id not in _TYPES:
                continue
            raw = self._mm[base + 16: base + _VAR_HEADER_SIZE]
            name = raw[:32].split(b"\x00")[0].decode("latin-1")
            desc = raw[32:96].split(b"\x00")[0].decode("latin-1")
            unit = raw[96:128].split(b"\x00")[0].decode("latin-1")
            self._channels[name] = Channel(name, type_id, offset, count, unit, desc)

    # -- доступ к данным ------------------------------------------------

    @property
    def channels(self) -> dict[str, Channel]:
        return self._channels

    @property
    def duration_s(self) -> float:
        return self.num_records / self.tick_rate

    def read(self, names: tuple[str, ...] | list[str] = DEFAULT_CHANNELS) -> dict[str, np.ndarray]:
        """Прочитать указанные каналы. Отсутствующие в файле молча пропускаются.

        Возвращает независимые массивы: mmap закрывается вместе с объектом,
        а данные должны его пережить.
        """
        present = [n for n in names if n in self._channels]
        if not present:
            return {}

        chans = [self._channels[n] for n in present]
        dtype = np.dtype(
            {
                "names": present,
                "formats": [c.numpy_format for c in chans],
                "offsets": [c.offset for c in chans],
                "itemsize": self.buffer_length,
            }
        )
        block = np.frombuffer(
            self._mm, dtype=dtype, count=self.num_records, offset=self._data_offset
        )
        return {name: np.ascontiguousarray(block[name]) for name in present}

    @property
    def raw_session_info(self) -> str:
        return self._mm[self._si_offset: self._si_offset + self._si_len].decode(
            "latin-1", errors="replace"
        )

    @property
    def session_info(self) -> SessionInfo:
        return parse_session_info(self.raw_session_info)

    def file_hash(self) -> str:
        """Хеш содержимого — ключ идемпотентности импорта."""
        digest = hashlib.blake2b(digest_size=16)
        digest.update(self._mm)
        return digest.hexdigest()
