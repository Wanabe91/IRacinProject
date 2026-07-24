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
)

# Биты SessionFlags iRacing, нужные для грубой фазы сессии.
_FLAG_CHECKERED = 0x0001
_FLAG_GREEN = 0x0004
_FLAG_YELLOW = 0x0008


def phase_of(flags: int) -> str:
    """Грубая фаза сессии из битового поля SessionFlags."""
    flags = int(flags)
    if flags & _FLAG_GREEN:
        return "green"
    if flags & _FLAG_YELLOW:
        return "yellow"
    if flags & _FLAG_CHECKERED:
        return "checkered"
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
    )


@runtime_checkable
class TelemetrySource(Protocol):
    """Что движок ждёт от источника: связь и поток кадров."""

    def connected(self) -> bool: ...

    def frames(self) -> Iterator[Frame]: ...


@dataclass
class ReplaySource:
    """Проигрывает .ibt покадрово. `interval_s=0` — как можно быстрее (тесты);
    положительный интервал эмулирует темп сима для демо."""

    path: str | Path
    interval_s: float = 0.0

    def connected(self) -> bool:
        return Path(self.path).is_file()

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
    _ir: object = None

    def _sdk(self):
        if self._ir is None:
            import irsdk  # ленивый импорт: только когда реально идём в сим

            self._ir = irsdk.IRSDK()
        return self._ir

    def connected(self) -> bool:
        ir = self._sdk()
        try:
            ir.startup()
        except Exception:  # noqa: BLE001 — сим не запущен: это не связь, а не сбой кода
            return False
        return bool(getattr(ir, "is_initialized", False) and getattr(ir, "is_connected", False))

    def frames(self) -> Iterator[Frame]:
        ir = self._sdk()
        interval = 1.0 / self.poll_hz if self.poll_hz > 0 else 0.0
        while self.connected():
            ir.freeze_var_buffer_latest()
            cols = {name: [ir[name]] for name in CHANNELS if ir[name] is not None}
            # Один «тик»: индекс 0 в списках длины 1.
            yield frame_from_columns(cols, 0)
            if interval:
                time.sleep(interval)
