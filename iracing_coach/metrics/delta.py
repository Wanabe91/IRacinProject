"""Сравнение круга с эталоном.

Главный вопрос инструмента — «где я теряю время». Ответ даёт разность времён
прохождения одной и той же точки трассы: оба круга приведены к общей сетке по
дистанции, поэтому вычитание корректно поточечно.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..grid import segment_duration, to_index
from ..turns import Turn


def delta_curve(lap_trace: dict[str, np.ndarray], ref_trace: dict[str, np.ndarray]) -> np.ndarray:
    """Δ(d) в секундах: положительное значение — круг медленнее эталона."""
    return (lap_trace["t"].astype(np.float64) - ref_trace["t"].astype(np.float64))


def per_turn_delta(
    lap_trace: dict[str, np.ndarray],
    ref_trace: dict[str, np.ndarray],
    turns: list[Turn],
    lap_duration: float,
    ref_duration: float,
) -> dict[int, float]:
    """Сколько секунд потеряно (или выиграно) на счету каждого поворота.

    Считаем не по геометрическим границам поворота, а по разбиению круга на
    участки «вход в поворот — вход в следующий», то есть поворот вместе со
    следующей за ним прямой. Две причины:

    * участки покрывают круг целиком, поэтому сумма дельт в точности равна
      отставанию круга — по списку подсказок видно реальный бюджет времени, а не
      завышенный в разы;
    * медленный выход стоит времени на всей последующей прямой, и эта потеря
      принадлежит повороту, который её создал, а не прямой.
    """
    points = lap_trace["dist_pct"].size
    ordered = sorted(turns, key=lambda turn: turn.start_pct)
    marks = [to_index(turn.start_pct, points) for turn in ordered]

    result: dict[int, float] = {}
    for position, turn in enumerate(ordered):
        start = marks[position]
        end = marks[(position + 1) % len(marks)]
        lap_span = segment_duration(lap_trace["t"], lap_duration, start, end)
        ref_span = segment_duration(ref_trace["t"], ref_duration, start, end)
        result[turn.number] = lap_span - ref_span
    return result


def per_turn_durations(
    lap_trace: dict[str, np.ndarray],
    turns: list[Turn],
    lap_duration: float,
) -> dict[int, float]:
    """Время прохождения каждого участка поворота на круге (в секундах)."""
    points = lap_trace["dist_pct"].size
    ordered = sorted(turns, key=lambda turn: turn.start_pct)
    marks = [to_index(turn.start_pct, points) for turn in ordered]

    result: dict[int, float] = {}
    for position, turn in enumerate(ordered):
        start = marks[position]
        end = marks[(position + 1) % len(marks)]
        result[turn.number] = segment_duration(lap_trace["t"], lap_duration, start, end)
    return result


def _split_points(turns: list[Turn], points: int) -> list[int]:
    """Точки разреза круга — входы в повороты.

    Каждый участок получается «поворот плюс следующая прямая», то есть у него
    есть понятный владелец, и не нужно отдельно вести учёт прямых.
    """
    marks = sorted({to_index(turn.start_pct, points) for turn in turns})
    return marks or [0]


def _turn_by_mark(turns: list[Turn], points: int) -> dict[int, int]:
    """Индекс начала участка -> номер поворота, который его открывает.

    Тот же разрез, что и в `per_turn_delta`, поэтому участок идеала соответствует
    тому же повороту. Если два поворота сходятся в одну точку сетки, участок
    достаётся младшему по номеру.
    """
    mapping: dict[int, int] = {}
    for turn in sorted(turns, key=lambda t: t.number):
        mapping.setdefault(to_index(turn.start_pct, points), turn.number)
    return mapping


@dataclass(frozen=True)
class IdealSegment:
    """Лучший участок идеального круга и круг, откуда он взят."""

    start_idx: int
    turn_no: int | None
    duration_s: float
    #: Позиция круга-источника в переданной выборке (не идентификатор в БД).
    source: int


def ideal_lap_time(
    laps: list[tuple[dict[str, np.ndarray], float]],
    turns: list[Turn],
) -> tuple[float, list[IdealSegment]]:
    """Идеальный круг: сумма лучших участков за всю выборку.

    Возвращает время идеального круга и список участков — по одному на отрезок
    «вход в поворот → вход в следующий», с временем лучшего прохождения и
    позицией круга-источника в переданном списке (чтобы показать, из какого
    круга взят каждый участок).
    """
    if not laps:
        return 0.0, []

    points = laps[0][0]["dist_pct"].size
    marks = _split_points(turns, points)
    turn_by_mark = _turn_by_mark(turns, points)

    segments: list[IdealSegment] = []
    for start, end in zip(marks, marks[1:] + marks[:1]):
        best_span: float | None = None
        best_source = -1
        for position, (trace, lap_time) in enumerate(laps):
            span = segment_duration(trace["t"], lap_time, start, end)
            if span <= 0:
                continue
            if best_span is None or span < best_span:
                best_span = span
                best_source = position
        if best_span is None:
            continue
        segments.append(IdealSegment(start, turn_by_mark.get(start), best_span, best_source))

    return float(sum(seg.duration_s for seg in segments)), segments
