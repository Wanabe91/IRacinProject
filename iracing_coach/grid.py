"""Работа с сеткой круга.

Круг замкнут, поэтому участок может пересекать линию старт-финиша: у него
начальный индекс больше конечного. Вся арифметика по участкам собрана здесь,
чтобы каждый модуль метрик не переоткрывал этот случай заново.
"""

from __future__ import annotations

import numpy as np


def to_index(pct: float, points: int) -> int:
    """Доля дистанции -> индекс сетки."""
    return int(round(pct * points)) % points


def segment_indices(start_pct: float, end_pct: float, points: int) -> np.ndarray:
    """Индексы участка от начала к концу в порядке движения."""
    start = to_index(start_pct, points)
    end = to_index(end_pct, points)
    if end >= start:
        return np.arange(start, end + 1)
    return np.concatenate((np.arange(start, points), np.arange(0, end + 1)))


def segment_duration(t: np.ndarray, lap_time: float, start_idx: int, end_idx: int) -> float:
    """Время прохождения участка. Участок через линию считается корректно."""
    if end_idx >= start_idx:
        return float(t[end_idx] - t[start_idx])
    return float((lap_time - t[start_idx]) + t[end_idx])


def sample_intervals(t: np.ndarray, lap_time: float) -> np.ndarray:
    """Длительность каждой точки сетки в секундах.

    Нужна, чтобы считать доли круга по времени, а не по числу точек: сетка
    равномерна по дистанции, поэтому на прямой одна точка «стоит» втрое меньше
    времени, чем в шпильке, и простое усреднение по точкам врёт.
    """
    return np.diff(np.append(t, lap_time))
