"""Метрики шасси по углам: амортизаторы, клиренс, работа хода подвески.

Признаки, по которым инженер судит о демпферах, пружинах и клиренсе:
распределение скоростей амортизаторов (низко- и высокоскоростная зоны отдельно),
асимметрия сжатия и отбоя, близость к полному ходу подвески и минимальный
клиренс. Диапазонов регулировок в телеметрии нет, поэтому метрики описательные:
их сравнивают угол к углу и сессия к сессии, а не с абсолютной нормой.

Доли времени взвешены по `sample_intervals`, как и везде в проекте: сетка
равномерна по дистанции, поэтому точка на прямой «стоит» меньше времени, чем в
повороте, и простой счёт точек систематически врёт.
"""

from __future__ import annotations

import numpy as np

from ..grid import sample_intervals
from ..ibt import CORNERS

#: Граница низко-/высокоскоростной работы амортизатора, м/с. Классический раздел
#: демпферных зон в мотоспорте — порядка 25–50 мм/с; берём середину.
_SHOCK_HF_MS = 0.05


def _fraction(dt: np.ndarray, mask: np.ndarray, total: float) -> float:
    return float(dt[mask].sum() / total)


def chassis_metrics(trace: dict[str, np.ndarray], lap_time: float) -> dict[str, float]:
    """Метрики шасси по всем углам, ключами `damper.<угол>.*` и `chassis.<угол>.*`."""
    dt = sample_intervals(trace["t"].astype(np.float64), lap_time)
    total = float(dt.sum()) or 1.0

    out: dict[str, float] = {}
    for corner in CORNERS:
        vel = trace.get(f"{corner}shockVel")
        if vel is not None:
            vel = vel.astype(np.float64)
            # Знак скорости амортизатора: положительная — сжатие (ход вверх).
            # Допущение по данным iRacing; на самосравнение угол-к-углу знак не
            # влияет, но подпись «сжатие/отбой» от него зависит — проверяемо на
            # реальной телеметрии.
            compressing = vel > 0
            rebounding = vel < 0
            fast = np.abs(vel) > _SHOCK_HF_MS
            out[f"damper.{corner}.hf_compression"] = _fraction(dt, compressing & fast, total)
            out[f"damper.{corner}.lf_compression"] = _fraction(dt, compressing & ~fast, total)
            out[f"damper.{corner}.hf_rebound"] = _fraction(dt, rebounding & fast, total)
            out[f"damper.{corner}.lf_rebound"] = _fraction(dt, rebounding & ~fast, total)
            # Асимметрия: средняя скорость сжатия против средней скорости отбоя.
            out[f"damper.{corner}.mean_compression_vel"] = (
                float(np.mean(vel[compressing])) if compressing.any() else 0.0
            )
            out[f"damper.{corner}.mean_rebound_vel"] = (
                float(np.mean(-vel[rebounding])) if rebounding.any() else 0.0
            )

        defl = trace.get(f"{corner}shockDefl")
        if defl is not None:
            defl = defl.astype(np.float64)
            span = float(defl.max() - defl.min())
            # Близость к полному ходу подвески как доля времени в верхних 5%
            # наблюдённого хода. Абсолютного предела в файле нет, поэтому это
            # прокси «почти уперлись», а не факт удара в бампстоп.
            if span > 1e-9:
                near = defl >= defl.max() - 0.05 * span
                out[f"damper.{corner}.near_full_travel_pct"] = _fraction(dt, near, total)

        ride = trace.get(f"{corner}rideHeight")
        if ride is not None:
            ride = ride.astype(np.float64)
            out[f"chassis.{corner}.ride_height_min"] = float(ride.min())
            out[f"chassis.{corner}.ride_height_mean"] = float(ride.mean())

    return out
