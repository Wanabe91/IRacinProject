"""Метрики круга целиком.

Все доли считаются по времени, а не по числу точек сетки: сетка равномерна по
дистанции, поэтому точка на прямой занимает втрое меньше времени, чем точка в
шпильке, и усреднение по точкам систематически завышает вес медленных участков.
"""

from __future__ import annotations

import numpy as np

from ..grid import sample_intervals

#: Газ считается полностью открытым выше этого значения.
_FULL_THROTTLE = 0.95

#: Порог, ниже которого педаль считается отпущенной.
_PEDAL_IDLE = 0.05

#: Мёртвая зона руля в радианах: ниже — дрожание, а не действие пилота.
_STEER_DEADBAND = 0.012


def count_steering_reversals(steering: np.ndarray, deadband: float = _STEER_DEADBAND) -> int:
    """Число смен направления вращения руля.

    Показатель чистоты работы рулём: лишние реверсы означают, что машину
    приходится ловить, а каждая поимка — потерянная скорость.
    """
    delta = np.diff(steering.astype(np.float64))
    direction = np.where(np.abs(delta) > deadband, np.sign(delta), 0.0)
    moving = direction[direction != 0]
    if moving.size < 2:
        return 0
    return int(np.count_nonzero(np.diff(moving)))


def lap_metrics(trace: dict[str, np.ndarray], lap_time: float) -> dict[str, float]:
    """Посчитать метрики круга по его трассировке."""
    t = trace["t"].astype(np.float64)
    dt = sample_intervals(t, lap_time)
    total = float(dt.sum()) or 1.0

    throttle = trace["Throttle"].astype(np.float64)
    brake = trace["Brake"].astype(np.float64)
    speed = trace["Speed"].astype(np.float64)

    braking = brake > _PEDAL_IDLE
    coasting = (throttle < _PEDAL_IDLE) & ~braking

    metrics: dict[str, float] = {
        "full_throttle_pct": float(dt[throttle > _FULL_THROTTLE].sum() / total),
        "braking_pct": float(dt[braking].sum() / total),
        # Накат — классический индикатор нерешительности: время, когда машина
        # не разгоняется и не замедляется, потеряно целиком.
        "coasting_pct": float(dt[coasting].sum() / total),
        "speed_max_kph": float(speed.max() * 3.6),
        "speed_avg_kph": float((speed * dt).sum() / total * 3.6),
        "steering_reversals": float(count_steering_reversals(trace["SteeringWheelAngle"])),
    }

    if "BrakeABSactive" in trace:
        metrics["abs_pct"] = float(dt[trace["BrakeABSactive"] > 0.5].sum() / total)

    if "LatAccel" in trace:
        metrics["lat_accel_max"] = float(np.abs(trace["LatAccel"]).max())

    # Резкость нажатия на тормоз: скорость роста давления в долях в секунду.
    with np.errstate(divide="ignore", invalid="ignore"):
        brake_rate = np.diff(brake) / np.maximum(np.diff(t), 1e-6)
    metrics["brake_rate_max"] = float(np.nanmax(brake_rate)) if brake_rate.size else 0.0

    return metrics
