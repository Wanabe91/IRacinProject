"""Метрики отдельного поворота на отдельном круге.

Именно здесь появляются числа, которые можно сравнить с эталоном и превратить
в конкретную подсказку: где начал тормозить, сколько скорости осталось в апексе,
когда открыл газ, доводил ли торможение в поворот.
"""

from __future__ import annotations

import numpy as np

from ..grid import segment_duration, segment_indices, to_index
from ..turns import Turn
from .lap import count_steering_reversals

#: Давление на тормоз, с которого считаем, что торможение началось.
_BRAKE_ON = 0.08

#: Открытие газа, с которого считаем, что пилот поехал на выход.
_THROTTLE_ON = 0.5

#: Доля круга перед поворотом, где ищем точку торможения.
_BRAKE_SEARCH_PCT = 0.12

#: Доля от максимального угла руля в повороте, с которой руль считается «в повороте».
_STEER_ENGAGED_FRACTION = 0.25


def _wrap_slice(values: np.ndarray, indices: np.ndarray) -> np.ndarray:
    return values[indices]


def _brake_point(
    trace: dict[str, np.ndarray], turn: Turn, points: int
) -> tuple[int | None, np.ndarray]:
    """Индекс начала торможения перед поворотом и окно поиска.

    Ищем назад от входа в поворот: берём последний непрерывный участок
    торможения, а не первое касание педали, — иначе подтормаживание на прошлой
    прямой будет принято за точку торможения этого поворота.
    """
    start = to_index(turn.start_pct, points)
    window_len = int(_BRAKE_SEARCH_PCT * points)
    window = (np.arange(start - window_len, start + 1)) % points
    brake = trace["Brake"][window]

    pressed = brake > _BRAKE_ON
    if not pressed.any():
        return None, window

    # Идём от входа в поворот назад, пока педаль остаётся нажатой.
    i = len(pressed) - 1
    while i >= 0 and not pressed[i]:
        i -= 1
    if i < 0:
        return None, window
    while i > 0 and pressed[i - 1]:
        i -= 1
    return int(window[i]), window


def turn_metrics(
    trace: dict[str, np.ndarray],
    turn: Turn,
    lap_time: float,
    track_length_m: float,
    points: int | None = None,
) -> dict[str, float]:
    """Числа по одному повороту одного круга."""
    points = points or trace["dist_pct"].size
    idx = segment_indices(turn.start_pct, turn.end_pct, points)

    speed = _wrap_slice(trace["Speed"], idx).astype(np.float64)
    throttle = _wrap_slice(trace["Throttle"], idx).astype(np.float64)
    brake = _wrap_slice(trace["Brake"], idx).astype(np.float64)
    steer = _wrap_slice(trace["SteeringWheelAngle"], idx).astype(np.float64)
    t = trace["t"].astype(np.float64)

    apex_local = int(np.argmin(speed))
    apex_idx = int(idx[apex_local])

    metrics: dict[str, float] = {
        "entry_speed_kph": float(speed[0] * 3.6),
        "apex_speed_kph": float(speed[apex_local] * 3.6),
        "exit_speed_kph": float(speed[-1] * 3.6),
        "apex_pct_actual": float(apex_idx / points),
        "time_s": segment_duration(t, lap_time, int(idx[0]), int(idx[-1])),
    }

    if "LatAccel" in trace:
        metrics["lat_accel_max"] = float(np.abs(_wrap_slice(trace["LatAccel"], idx)).max())

    brake_idx, _ = _brake_point(trace, turn, points)
    if brake_idx is not None:
        metrics["brake_point_pct"] = float(brake_idx / points)
        # Дистанция от начала торможения до апекса — то, чем меряют «тормозишь
        # рано» на понятном языке: в метрах, а не в долях круга.
        gap = (apex_idx - brake_idx) % points
        metrics["brake_to_apex_m"] = float(gap / points * track_length_m)

    # Доводка торможения в поворот: какая доля времени с нажатым тормозом
    # приходится на уже повёрнутый руль.
    engaged = np.abs(steer) > _STEER_ENGAGED_FRACTION * max(float(np.abs(steer).max()), 1e-6)
    braking = brake > _BRAKE_ON
    if braking.any():
        metrics["trail_brake_index"] = float((braking & engaged).sum() / braking.sum())

    # Момент открытия газа на выходе, относительно апекса.
    after_apex = throttle[apex_local:]
    opened = np.flatnonzero(after_apex > _THROTTLE_ON)
    if opened.size:
        throttle_idx = int(idx[apex_local + int(opened[0])])
        metrics["throttle_pct"] = float(throttle_idx / points)
        metrics["apex_to_throttle_m"] = float(
            ((throttle_idx - apex_idx) % points) / points * track_length_m
        )

    metrics["steering_reversals"] = float(count_steering_reversals(steer))
    return metrics
