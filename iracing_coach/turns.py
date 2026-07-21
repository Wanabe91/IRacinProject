"""Автоматическая разметка поворотов трассы.

У iRacing есть собственные секторы, но их всего 3–4 на круг, а поворотов 11–12 —
для разбора «где именно теряю» это слишком грубо. Поэтому повороты ищем сами.

Признак — кривизна траектории `κ = |YawRate| / Speed` (рад/м), то есть величина,
обратная радиусу поворота. Сырое боковое ускорение для этого не годится: оно
равно `v²/R`, поэтому быстрая пологая дуга и медленная шпилька дают похожие
значения и сливаются в один сегмент. На Okayama порог по LatAccel находил 7
сегментов вместо 11, кривизна находит все 11.

Порог по кривизне подбирается автоматически под число поворотов, которое сим
сообщает в session info (`TrackNumTurns`) — это избавляет от подгонки констант
под каждую трассу.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import find_peaks

#: Окно сглаживания кривизны в точках сетки (около 0.8% круга).
_SMOOTH_WINDOW = 8

#: Минимальное расстояние между апексами, в метрах.
#: Именно в метрах, а не в долях круга: поворот — физический объект, и на
#: коротком кольце фиксированный процент склеивает соседние повороты
#: (на Oran Park 2.5% круга это 65 м, и два поворота из двенадцати терялись).
MIN_TURN_SEPARATION_M = 35.0

#: Запасное разделение в точках сетки, если длина трассы неизвестна.
_FALLBACK_SEPARATION = 14

#: Границы поворота — там, где кривизна падает до этой доли от пика.
_BOUNDARY_FRACTION = 0.35

#: Минимальная выраженность пика, в долях от максимальной кривизны круга.
#: Используется, когда сим не сообщил число поворотов.
_MIN_PROMINENCE_FRACTION = 0.08


@dataclass(frozen=True)
class Turn:
    """Поворот трассы, размеченный по эталонному кругу."""

    number: int
    start_pct: float
    apex_pct: float
    end_pct: float
    direction: str  # 'L' | 'R'
    radius_m: float


def curvature(speed: np.ndarray, yaw_rate: np.ndarray) -> np.ndarray:
    """Кривизна траектории в рад/м. На стоянке скорость зануляем осторожно."""
    return np.abs(yaw_rate) / np.maximum(speed, 1.0)


def _smooth(values: np.ndarray, window: int) -> np.ndarray:
    """Скользящее среднее по кольцу — круг замкнут, разрыва на старте нет."""
    kernel = np.ones(2 * window + 1) / (2 * window + 1)
    padded = np.concatenate((values[-window:], values, values[:window]))
    return np.convolve(padded, kernel, mode="same")[window:-window]


def _find_apexes(k: np.ndarray, separation: int, count: int | None) -> list[int]:
    """Апексы как пики кривизны, отобранные по выраженности (prominence).

    Отбирать по абсолютному порогу нельзя: у длинного поворота вершина кривизны
    неровная, и два соседних бугра на одном плато проходят порог как два разных
    поворота, вытесняя настоящий, но пологий поворот. Prominence измеряет, на
    сколько пик поднимается над окрестностью, поэтому бугры плато отсеиваются, а
    одиночная пологая дуга — нет.
    """
    n = k.size
    # Круг замкнут: продлеваем массив с обеих сторон, чтобы пик у линии
    # старт-финиша не обрезался краем, затем возвращаемся в исходный диапазон.
    pad = n // 4
    extended = np.concatenate((k[-pad:], k, k[:pad]))
    peaks, props = find_peaks(extended, distance=max(separation, 1), prominence=0.0)

    positions = peaks - pad
    inside = (positions >= 0) & (positions < n)
    positions = positions[inside]
    prominences = props["prominences"][inside]
    if positions.size == 0:
        return []

    order = np.argsort(-prominences)
    if count and count > 0:
        chosen = order[:count]
    else:
        chosen = order[prominences[order] >= _MIN_PROMINENCE_FRACTION * float(k.max())]
    return sorted(int(i) for i in positions[chosen])


def _boundaries(k: np.ndarray, apexes: list[int]) -> list[tuple[int, int]]:
    """Границы каждого поворота: спад кривизны, но не дальше соседнего апекса."""
    n = k.size
    bounds: list[tuple[int, int]] = []
    for position, apex in enumerate(apexes):
        level = k[apex] * _BOUNDARY_FRACTION
        previous = apexes[position - 1] if len(apexes) > 1 else apex
        following = apexes[(position + 1) % len(apexes)] if len(apexes) > 1 else apex

        limit = ((apex - previous) % n) // 2
        start = apex
        for step in range(1, max(limit, 1)):
            if k[(apex - step) % n] < level:
                break
            start = (apex - step) % n

        limit = ((following - apex) % n) // 2
        end = apex
        for step in range(1, max(limit, 1)):
            if k[(apex + step) % n] < level:
                break
            end = (apex + step) % n

        bounds.append((start, end))
    return bounds


def detect_turns(
    speed: np.ndarray,
    yaw_rate: np.ndarray,
    lat_accel: np.ndarray | None = None,
    expected_count: int | None = None,
    track_length_m: float | None = None,
) -> list[Turn]:
    """Разметить повороты по эталонному кругу.

    `expected_count` — TrackNumTurns из session info. Если задан, порог кривизны
    подбирается так, чтобы получить ровно столько поворотов; при неудаче берётся
    порог с наиболее близким результатом.
    """
    k = _smooth(curvature(speed, yaw_rate), _SMOOTH_WINDOW)
    peak = float(k.max())
    if peak <= 0:
        return []

    n = k.size
    if track_length_m and track_length_m > 0:
        separation = max(int(round(MIN_TURN_SEPARATION_M / track_length_m * n)), 4)
    else:
        separation = _FALLBACK_SEPARATION

    best = _find_apexes(k, separation, expected_count)
    if not best:
        return []

    turns: list[Turn] = []
    for number, (apex, (start, end)) in enumerate(zip(best, _boundaries(k, best)), start=1):
        if lat_accel is not None:
            direction = "L" if lat_accel[apex] > 0 else "R"
        else:
            direction = "L" if yaw_rate[apex] > 0 else "R"
        turns.append(
            Turn(
                number=number,
                start_pct=start / n,
                apex_pct=apex / n,
                end_pct=end / n,
                direction=direction,
                radius_m=float(1.0 / max(k[apex], 1e-9)),
            )
        )
    return turns
