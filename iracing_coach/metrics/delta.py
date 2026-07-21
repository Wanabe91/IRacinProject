"""Сравнение круга с эталоном.

Главный вопрос инструмента — «где я теряю время». Ответ даёт разность времён
прохождения одной и той же точки трассы: оба круга приведены к общей сетке по
дистанции, поэтому вычитание корректно поточечно.
"""

from __future__ import annotations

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


def _split_points(turns: list[Turn], points: int) -> list[int]:
    """Точки разреза круга — входы в повороты.

    Каждый участок получается «поворот плюс следующая прямая», то есть у него
    есть понятный владелец, и не нужно отдельно вести учёт прямых.
    """
    marks = sorted({to_index(turn.start_pct, points) for turn in turns})
    return marks or [0]


def ideal_lap_time(
    laps: list[tuple[dict[str, np.ndarray], float]],
    turns: list[Turn],
) -> tuple[float, dict[int, float]]:
    """Идеальный круг: сумма лучших участков за всю выборку.

    Возвращает время идеального круга и лучшее время каждого участка,
    ключ участка — индекс его начала на сетке.
    """
    if not laps:
        return 0.0, {}

    points = laps[0][0]["dist_pct"].size
    marks = _split_points(turns, points)

    best: dict[int, float] = {}
    for start, end in zip(marks, marks[1:] + marks[:1]):
        for trace, lap_time in laps:
            span = segment_duration(trace["t"], lap_time, start, end)
            if span <= 0:
                continue
            if start not in best or span < best[start]:
                best[start] = span
    return float(sum(best.values())), best
