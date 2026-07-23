"""Нарезка телеметрии на круги и приведение кругов к общей сетке.

Сравнивать круги во времени бессмысленно: один и тот же поворот на разных кругах
проходится в разные моменты. Поэтому каждый круг приводится к сетке по доле
пройденной дистанции (LapDistPct), и все сравнения идут «точка трассы к точке
трассы». Сетка в 1000 точек даёт около 3.7 м разрешения на трассе средней длины —
достаточно, чтобы различать точки торможения, и на порядок компактнее сырых 60 Гц.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .ibt import SETUP_CHANNELS, TRACK_SURFACE_ON_TRACK

#: Число точек в сетке круга.
GRID_POINTS = 1000

#: Круг считается полным, если он покрывает почти всю дистанцию.
_COMPLETE_START_PCT = 0.05
_COMPLETE_END_PCT = 0.95

#: Скачок доли дистанции между соседними отсчётами, означающий телепорт.
#: На 60 Гц даже 300 км/ч дают меньше 0.001 за отсчёт, так что порог с запасом.
_TELEPORT_JUMP_PCT = 0.05

#: Насколько близко к линии должен начинаться сегмент, чтобы обойтись без
#: контекста соседнего круга.
_AT_LINE_PCT = 0.002

#: Сколько секунд соседних кругов подмешивать по краям при интерполяции.
_CONTEXT_SECONDS = 2.0

#: Доля дистанции, отделяющая «конец предыдущего круга» от «начала текущего».
_LAP_MIDPOINT = 0.5

#: Каналы пилотажа в сохранённой трассировке круга.
_DRIVER_TRACE_CHANNELS: tuple[str, ...] = (
    "Speed",
    "Throttle",
    "Brake",
    "Clutch",
    "Gear",
    "RPM",
    "SteeringWheelAngle",
    "LatAccel",
    "LongAccel",
    "YawRate",
    "FuelLevel",
    "BrakeABSactive",
    "PlayerTrackSurface",
)

#: Условия заезда в трассировке: почти постоянны за круг, но нужны инженеру как
#: контекст, и удобнее читать их из той же трассировки, что и остальное.
_ENV_TRACE_CHANNELS: tuple[str, ...] = ("TrackTemp", "AirTemp", "TrackWetness")

#: Каналы, попадающие в сохранённую трассировку круга. Поканальные каналы шин и
#: шасси (`SETUP_CHANNELS`) кладутся сюда для метрик инженера; в старых сессиях
#: их нет, пока не прогнан `reparse`, а в файле без них `resample_lap` их
#: молча пропустит.
TRACE_CHANNELS: tuple[str, ...] = (
    _DRIVER_TRACE_CHANNELS + SETUP_CHANNELS + _ENV_TRACE_CHANNELS
)


@dataclass(frozen=True)
class Lap:
    """Один круг: границы в сырых отсчётах и его характеристики."""

    number: int
    start_idx: int
    end_idx: int
    #: Официальное время круга по версии сима — оно идёт в таблицы и рекорды.
    lap_time: float
    #: Время от линии до линии по SessionTime. Совпадает с lap_time почти всегда,
    #: но на первом круге гонки официальное время включает ещё и старт с решётки
    #: (117.6 против 108.2 с). Вся арифметика по трассировке идёт по этому полю:
    #: сетка круга покрывает ровно путь от линии до линии.
    duration_s: float
    is_complete: bool
    is_out_lap: bool
    is_in_lap: bool
    is_clean: bool
    incidents: int
    fuel_used: float

    @property
    def is_valid(self) -> bool:
        """Годен ли круг для статистики темпа."""
        return self.is_complete and not self.is_out_lap and not self.is_in_lap and self.lap_time > 0


def _segment_bounds(lap_counter: np.ndarray) -> list[tuple[int, int, int]]:
    """Границы участков с постоянным номером круга: (номер, начало, конец включительно)."""
    changes = np.flatnonzero(np.diff(lap_counter)) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes - 1, [len(lap_counter) - 1]))
    return [(int(lap_counter[s]), int(s), int(e)) for s, e in zip(starts, ends)]


def _context_before(pct: np.ndarray, start: int, tick_rate: int) -> np.ndarray:
    """Отсчёты предыдущего круга перед линией — материал для интерполяции края.

    Годятся только те, что и правда с прошлого круга: если счётчик переключился
    с запозданием, соседние отсчёты принадлежат этому же кругу и сдвиг их доли
    дистанции на круг назад сломает ось.
    """
    window = np.arange(max(0, start - int(_CONTEXT_SECONDS * tick_rate)), start)
    return window[pct[window] > _LAP_MIDPOINT]


def _context_after(pct: np.ndarray, end: int, tick_rate: int) -> np.ndarray:
    """Отсчёты следующего круга за линией — материал для правого края сетки."""
    window = np.arange(end + 1, min(pct.size, end + 1 + int(_CONTEXT_SECONDS * tick_rate)))
    return window[pct[window] < _LAP_MIDPOINT]


def _official_lap_time(
    data: dict[str, np.ndarray],
    segment: tuple[int, int, int],
    next_segment: tuple[int, int, int] | None,
    fallback: float,
) -> float:
    """Время круга по таймеру сима, с точностью до миллисекунды.

    Считать по числу отсчётов нельзя — получится квантование в 1/60 с.

    LapLastLapTime обновляется не на линии, а с задержкой уже внутри следующего
    круга: в конце сегмента N там лежит время круга N−1. Поэтому официальное
    время круга берём как последнее ненулевое значение в *следующем* сегменте.
    Для последнего круга сессии такого сегмента нет — тогда используем показания
    LapCurrentLapTime на выходе с круга (ошибка в один отсчёт).
    """
    last = data.get("LapLastLapTime")
    if last is not None and next_segment is not None:
        _, next_start, next_end = next_segment
        window = last[next_start: next_end + 1]
        positive = window[window > 0]
        if positive.size:
            return float(positive[-1])

    current = data.get("LapCurrentLapTime")
    if current is not None:
        value = float(current[segment[2]])
        if value > 0:
            return value
    return fallback


def split_laps(data: dict[str, np.ndarray], tick_rate: int) -> list[Lap]:
    """Разрезать сессию на круги и разметить их пригодность."""
    lap_counter = data["Lap"]
    pct = data["LapDistPct"]
    session_time = data["SessionTime"]
    surface = data.get("PlayerTrackSurface")
    on_pit = data.get("OnPitRoad")
    incidents = data.get("PlayerCarMyIncidentCount")
    fuel = data.get("FuelLevel")

    segments = _segment_bounds(lap_counter)
    laps: list[Lap] = []
    for position, (number, start, end) in enumerate(segments):
        if end - start < tick_rate:  # меньше секунды — не круг
            continue

        span = pct[start: end + 1]
        covers_lap = bool(span.min() < _COMPLETE_START_PCT and span.max() > _COMPLETE_END_PCT)
        # Машину могло перенести на решётку или в бокс: дистанция тогда скачет,
        # покрывая «весь круг», который на самом деле не проехали.
        teleported = bool((np.abs(np.diff(span)) > _TELEPORT_JUMP_PCT).any())
        # Оба края круга должны быть покрыты данными, иначе интерполяция зажмёт
        # их и подарит секунды, которых не было: слева — если счётчик кругов
        # переключился уже после линии, справа — если пилот встал перед ней и
        # линию не пересёк. Проверяем тем же отбором, что и сама интерполяция.
        covered = (
            float(span[0]) <= _AT_LINE_PCT
            or _context_before(pct, start, tick_rate).size > 0
        ) and (
            float(span[-1]) >= 1.0 - _AT_LINE_PCT
            or _context_after(pct, end, tick_rate).size > 0
        )
        is_complete = covers_lap and not teleported and covered

        elapsed = float(session_time[end] - session_time[start])
        next_segment = segments[position + 1] if position + 1 < len(segments) else None
        lap_time = (
            _official_lap_time(data, (number, start, end), next_segment, elapsed)
            if is_complete
            else elapsed
        )

        pit = on_pit[start: end + 1] if on_pit is not None else None
        head = max(1, (end - start) // 5)
        is_out_lap = bool(pit[:head].any()) if pit is not None else False
        is_in_lap = bool(pit[-head:].any()) if pit is not None else False

        inc = 0
        if incidents is not None:
            inc = int(incidents[end]) - int(incidents[start])

        off_track = (
            bool((surface[start: end + 1] != TRACK_SURFACE_ON_TRACK).any())
            if surface is not None
            else False
        )

        laps.append(
            Lap(
                number=number,
                start_idx=start,
                end_idx=end,
                lap_time=lap_time,
                duration_s=elapsed,
                is_complete=is_complete,
                is_out_lap=is_out_lap,
                is_in_lap=is_in_lap,
                is_clean=is_complete and not off_track and inc == 0 and not (is_out_lap or is_in_lap),
                incidents=inc,
                fuel_used=float(fuel[start] - fuel[end]) if fuel is not None else 0.0,
            )
        )
    return laps


def _monotonic(pct: np.ndarray) -> np.ndarray:
    """Сделать долю дистанции строго неубывающей.

    В сырых данных попадаются микрооткаты назад (пересчёт позиции, задний ход
    на вылете), а np.interp требует неубывающую опорную сетку.
    """
    fixed = np.maximum.accumulate(pct.astype(np.float64))
    # Строго возрастающей делаем добавкой ничтожного наклона: на 1000 точек
    # сетки это ниже разрешения, но снимает деление на ноль в интерполяции.
    return fixed + np.arange(fixed.size) * 1e-12


def _interpolation_axis(
    data: dict[str, np.ndarray], lap: Lap, tick_rate: int
) -> tuple[np.ndarray, np.ndarray]:
    """Ось дистанции и индексы отсчётов, с запасом за пределы круга.

    Счётчик кругов переключается не строго на линии, поэтому сегмент круга может
    начинаться уже после неё. Если интерполировать только по нему, точки сетки
    левее первого отсчёта будут зажаты к его значению: время замрёт, скорость
    станет константой, и сравнение с эталоном подарит кругу секунды, которых не
    было. Поэтому по краям подмешиваем отсчёты соседних кругов, сдвигая их долю
    дистанции на круг назад или вперёд.
    """
    pct = data["LapDistPct"]
    start, end = lap.start_idx, lap.end_idx

    before = _context_before(pct, start, tick_rate)
    after = _context_after(pct, end, tick_rate)

    indices = np.concatenate((before, np.arange(start, end + 1), after))
    axis = np.concatenate(
        (
            pct[before].astype(np.float64) - 1.0,
            pct[start: end + 1].astype(np.float64),
            pct[after].astype(np.float64) + 1.0,
        )
    )
    return indices, _monotonic(axis)


def resample_lap(
    data: dict[str, np.ndarray],
    lap: Lap,
    tick_rate: int = 60,
    channels: tuple[str, ...] = TRACE_CHANNELS,
    points: int = GRID_POINTS,
) -> tuple[dict[str, np.ndarray], float]:
    """Привести круг к сетке по дистанции.

    Возвращает трассировку и точную длительность круга от линии до линии.
    Помимо запрошенных каналов трассировка всегда содержит `dist_pct` (сетка) и
    `t` — время от пересечения линии. На `t` строится дельта между кругами.
    """
    indices, axis = _interpolation_axis(data, lap, tick_rate)
    grid = np.linspace(0.0, 1.0, points, endpoint=False)

    session_time = data["SessionTime"][indices].astype(np.float64)
    at_line = float(np.interp(0.0, axis, session_time))
    duration = float(np.interp(1.0, axis, session_time)) - at_line

    out: dict[str, np.ndarray] = {
        "dist_pct": grid.astype(np.float32),
        "t": (np.interp(grid, axis, session_time) - at_line).astype(np.float32),
    }
    for name in channels:
        values = data.get(name)
        if values is None:
            continue
        out[name] = np.interp(
            grid, axis, values[indices].astype(np.float64)
        ).astype(np.float32)
    return out, duration
