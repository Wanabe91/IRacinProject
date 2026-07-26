"""Абстракция источника телеметрии и её реализации.

`TelemetrySource` даёт движку одно: поток кадров `Frame` (значения нужных каналов
на один тик). Реализации:
- `IrsdkSource` — обёртка над pyirsdk (живой сим), `irsdk` импортируется ЛЕНИВО.
- `ReplaySource` — проигрывает .ibt через `ibt.IbtFile` как таймированный поток;
  те же каналы, что в бою, но из файла — тесты и разработка идут без сима.

Источник ТОЛЬКО читает: broadcast-канала здесь нет и не будет (C советует, не
командует).
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

import numpy as np

from .. import session_info
from ..ibt import IbtFile

#: Каналы, которые realtime читает из сима/файла. Отсутствующие в конкретном
#: источнике `frame_from_columns` подставляет нулём (см. `_get`).
CHANNELS: tuple[str, ...] = (
    "SessionTime",
    "Lap",
    "LapDistPct",
    "LapCompleted",
    "FuelLevel",
    "Speed",
    "OnPitRoad",
    "PlayerTrackSurface",
    "SessionFlags",
    "SessionLapsRemain",
    "SessionTimeRemain",
    "LapLastLapTime",
    "LapBestLapTime",
    # Быстрые каналы: сами по себе стратегии не нужны, но именно они доказывают
    # пилоту, что поток живой. Без них страница в боксах неотличима от зависшей —
    # все числа стратегии там либо константы, либо ещё не посчитаны.
    "Gear",
    "RPM",
    "Throttle",
    "Brake",
    "SteeringWheelAngle",
    # Пороги шифт-лайтов текущей машины: без них шкалу тахометра пришлось бы
    # калибровать по наблюдённому максимуму, и в начале сессии она врала бы.
    "PlayerCarSLFirstRPM",
    "PlayerCarSLShiftRPM",
    "PlayerCarSLBlinkRPM",
)

#: iRacing шлёт это в `SessionLapsRemain`, когда лимита кругов нет (практика,
#: тренировка, гонка по времени). Это не «осталось 32767 кругов».
UNLIMITED_LAPS = 32767

#: Тот же приём в `SessionTimeRemain`: 604800 с — семь суток, то есть «времени
#: не ограничено». Порог берём с запасом — реальных сессий такой длины не бывает.
UNLIMITED_TIME_S = 86400.0

# Биты SessionFlags iRacing (см. irsdk_Flags). Берём только те, что означают фазу.
_FLAG_CHECKERED = 0x0001
_FLAG_WHITE = 0x0002
_FLAG_GREEN = 0x0004
_FLAG_YELLOW = 0x0008
_FLAG_RED = 0x0010
_FLAG_YELLOW_WAVING = 0x0100
_FLAG_START_GO = 0x80000000

# Значения PlayerTrackSurface (irsdk_TrkLoc).
SURFACE_NOT_IN_WORLD = -1
SURFACE_OFF_TRACK = 0
SURFACE_IN_PIT_STALL = 1
SURFACE_APPROACHING_PITS = 2
SURFACE_ON_TRACK = 3


def phase_of(flags: int) -> str:
    """Грубая фаза сессии из битового поля SessionFlags.

    Порядок — от терминального к рабочему: на финише подняты и зелёный, и
    клетчатый одновременно, и пилоту важен клетчатый. Биты вне этого набора
    (`start_hidden`, `servicible` и прочая сервисная мелочь) фазой не являются:
    в практике сим шлёт именно их, и выдавать это за флаг гонки нельзя.
    """
    flags = int(flags)
    if flags & _FLAG_CHECKERED:
        return "checkered"
    if flags & _FLAG_RED:
        return "red"
    if flags & (_FLAG_YELLOW | _FLAG_YELLOW_WAVING):
        return "yellow"
    if flags & _FLAG_WHITE:
        return "white"
    if flags & (_FLAG_GREEN | _FLAG_START_GO):
        return "green"
    return "unknown"


@dataclass(frozen=True)
class Frame:
    """Значения каналов на один тик, приведённые к питоновским типам."""

    session_time: float
    lap: int
    lap_dist_pct: float
    lap_completed: int
    fuel_level: float
    speed: float
    on_pit_road: bool
    track_surface: int
    session_flags: int
    session_laps_remain: int
    session_time_remain: float
    lap_last_time: float
    lap_best_time: float
    # Быстрые каналы HUD. С дефолтами: источники, собранные до их появления
    # (тестовые дублёры, старые записи), остаются валидными.
    gear: int = 0
    rpm: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0
    steering: float = 0.0
    rpm_first: float = 0.0
    rpm_shift: float = 0.0
    rpm_blink: float = 0.0


@dataclass(frozen=True)
class Identity:
    """Кто едет и где — ключ, по которому ищется эталон.

    Поля названы по колонкам базы намеренно: `track_name` — это `tracks.ir_name`,
    `car_path` — `cars.ir_path`. Эталон размечен на связку трасса+машина, потому
    что и границы поворотов, и точка торможения зависят от машины.
    """

    track_name: str
    car_path: str


def _get(cols: dict[str, np.ndarray], name: str, i: int, default):
    """Значение канала на индексе `i`, либо дефолт, если канала нет в источнике."""
    arr = cols.get(name)
    return arr[i] if arr is not None else default


def frame_from_columns(cols: dict[str, np.ndarray], i: int) -> Frame:
    """Собрать `Frame` из колоночного чтения .ibt на индексе `i`."""
    return Frame(
        session_time=float(_get(cols, "SessionTime", i, 0.0)),
        lap=int(_get(cols, "Lap", i, 0)),
        lap_dist_pct=float(_get(cols, "LapDistPct", i, 0.0)),
        lap_completed=int(_get(cols, "LapCompleted", i, 0)),
        fuel_level=float(_get(cols, "FuelLevel", i, 0.0)),
        speed=float(_get(cols, "Speed", i, 0.0)),
        on_pit_road=bool(_get(cols, "OnPitRoad", i, False)),
        track_surface=int(_get(cols, "PlayerTrackSurface", i, 3)),
        session_flags=int(_get(cols, "SessionFlags", i, 0)),
        session_laps_remain=int(_get(cols, "SessionLapsRemain", i, -1)),
        session_time_remain=float(_get(cols, "SessionTimeRemain", i, -1.0)),
        lap_last_time=float(_get(cols, "LapLastLapTime", i, 0.0)),
        lap_best_time=float(_get(cols, "LapBestLapTime", i, 0.0)),
        gear=int(_get(cols, "Gear", i, 0)),
        rpm=float(_get(cols, "RPM", i, 0.0)),
        throttle=float(_get(cols, "Throttle", i, 0.0)),
        brake=float(_get(cols, "Brake", i, 0.0)),
        steering=float(_get(cols, "SteeringWheelAngle", i, 0.0)),
        rpm_first=float(_get(cols, "PlayerCarSLFirstRPM", i, 0.0)),
        rpm_shift=float(_get(cols, "PlayerCarSLShiftRPM", i, 0.0)),
        rpm_blink=float(_get(cols, "PlayerCarSLBlinkRPM", i, 0.0)),
    )


@runtime_checkable
class TelemetrySource(Protocol):
    """Что движок ждёт от источника: связь, поток кадров и признак возобновимости.

    `reconnects` разделяет два разных «поток кончился». У файла это конец данных
    — движку больше нечего ждать. У живого сима это обычная жизнь: пилот вышел в
    меню, сменилась сессия, перезапустился iRacing. Движок обязан различать их,
    иначе один разрыв связи хоронит `/live` до перезапуска сервера.

    `identity()` отдаёт связку трасса+машина либо None, если её нельзя прочитать.
    None — обычный ответ, а не сбой: без сима, на неполном session info и на
    чужом источнике эталона просто не будет.
    """

    reconnects: bool

    def connected(self) -> bool: ...

    def frames(self) -> Iterator[Frame]: ...

    def identity(self) -> Identity | None: ...


@dataclass
class ReplaySource:
    """Проигрывает .ibt покадрово. `interval_s=0` — как можно быстрее (тесты);
    положительный интервал эмулирует темп сима для демо."""

    path: str | Path
    interval_s: float = 0.0
    reconnects: bool = False

    def connected(self) -> bool:
        return Path(self.path).is_file()

    def identity(self) -> Identity | None:
        try:
            with IbtFile(self.path) as fh:
                info = fh.session_info
        except Exception:  # noqa: BLE001 — файла нет или он битый: эталона не будет
            return None
        return Identity(track_name=info.track_name, car_path=info.car_path)

    def frames(self) -> Iterator[Frame]:
        with IbtFile(self.path) as fh:
            cols = fh.read(CHANNELS)
            count = len(cols["SessionTime"]) if "SessionTime" in cols else 0
            for i in range(count):
                if self.interval_s:
                    time.sleep(self.interval_s)
                yield frame_from_columns(cols, i)


@dataclass
class IrsdkSource:
    """Живой источник: локальная shared memory симулятора через pyirsdk.

    `irsdk` импортируется ЛЕНИВО (в `_sdk`), чтобы импорт пакета/`api.py` не тянул
    его и не падал там, где сима нет (Инвариант). Источник только читает; частота
    опроса `poll_hz` прорежает 60-Гц буфер до движка.
    """

    poll_hz: float = 60.0
    reconnects: bool = True
    _ir: object = None

    #: Блоки session info, из которых собирается идентичность. WeekendInfo даёт
    #: трассу, DriverInfo — машину игрока (через DriverCarIdx).
    _IDENTITY_BLOCKS = ("WeekendInfo", "DriverInfo")

    def _sdk(self):
        if self._ir is None:
            import irsdk  # ленивый импорт: только когда реально идём в сим

            self._ir = irsdk.IRSDK()
        return self._ir

    def connected(self) -> bool:
        """Полная проверка со `startup()`: годится для статуса и для входа в поток,
        но НЕ для каждого тика — см. `_still_live`."""
        ir = self._sdk()
        try:
            ir.startup()
        except Exception:  # noqa: BLE001 — сим не запущен: это не связь, а не сбой кода
            return False
        return bool(getattr(ir, "is_initialized", False) and getattr(ir, "is_connected", False))

    def _still_live(self, ir) -> bool:
        """Дешёвая проверка связи внутри цикла: только чтение статуса из уже
        отображённой памяти.

        `startup()` здесь звать нельзя. Он ходит по HTTP в сервис iRacing
        (`_check_sim_status`) — замерено 35 мс на вызов, то есть потолок цикла
        ~20 Гц вместо 60 — и каждый раз заново делает `OpenEventW`, утекая
        хэндлом Windows на каждом тике.
        """
        try:
            return bool(getattr(ir, "is_initialized", False) and getattr(ir, "is_connected", False))
        except Exception:  # noqa: BLE001 — сим исчез из-под mmap: это обрыв связи
            return False

    def identity(self) -> Identity | None:
        """Связка трасса+машина из session info сима.

        Блоки берутся СЫРЫМИ и разбираются нашим `session_info.parse`, а не
        YAML-разбором внутри pyirsdk: DriverInfo несёт имена пилотов, а строгий
        парсер на них ломается — ровно поэтому `session_info.py` и написан
        регэкспами.

        `_get_session_info_binary` — приватный метод pyirsdk. Версия зафиксирована
        в lock-файле, а обёртка превращает её пропажу в «нет эталона» вместо
        падения цикла чтения.

        Самодостаточен по инициализации: метод держит свой контракт независимо
        от того, кто и когда его позвал, а не только когда движок уже прошёл
        через `frames()`. Если SDK ещё не поднят (`_header` внутри pyirsdk
        `None` до `startup()`), пробуем поднять его сами через `connected()` —
        и если сим всё равно не встал, честно отдаём `None`, а не наблюдаем,
        как `_get_session_info_binary` падает `AttributeError` на неинициализированном
        `_header`.
        """
        ir = self._sdk()
        if not getattr(ir, "is_initialized", True):
            self.connected()  # дозвать startup(), раз ещё не звали
            if not getattr(ir, "is_initialized", True):
                return None
        try:
            encoding = "utf-8" if ir.is_session_info_utf8 else "cp1252"
            blocks = []
            for key in self._IDENTITY_BLOCKS:
                raw = ir._get_session_info_binary(key)
                if raw is None:
                    return None
                blocks.append(bytes(raw).decode(encoding, errors="replace"))
            info = session_info.parse("\n".join(blocks))
        except Exception:  # noqa: BLE001 — сима нет или SDK сменил внутренности
            return None
        return Identity(track_name=info.track_name, car_path=info.car_path)

    def frames(self) -> Iterator[Frame]:
        ir = self._sdk()
        interval = 1.0 / self.poll_hz if self.poll_hz > 0 else 0.0
        if not self.connected():
            return
        while self._still_live(ir):
            ir.freeze_var_buffer_latest()
            # `ir[name]` — распаковка из mmap, поэтому читаем КАЖДЫЙ канал ровно
            # один раз: у отсутствующего в телеметрии имени `__getitem__` уходит
            # в разбор session info, и лишнее чтение стоит дорого.
            cols = {}
            for name in CHANNELS:
                value = ir[name]
                if value is not None:
                    cols[name] = [value]
            # Один «тик»: индекс 0 в списках длины 1.
            yield frame_from_columns(cols, 0)
            if interval:
                time.sleep(interval)
