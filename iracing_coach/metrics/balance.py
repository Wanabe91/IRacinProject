"""Метрики баланса машины: недостаточная/избыточная поворачиваемость и сцепление.

Абсолютный баланс из телеметрии не вывести — колёсной базы и распределения масс
в файле нет. Поэтому индекс «руль против рыскания» безразмерный: он сравнивается
сам с собой (поворот к повороту, круг к эталону, сессия к сессии), а не с
физической нормой. Системный промпт инженера обязан это оговаривать, иначе
модель начнёт трактовать индекс как угол увода.

Сцепление читается по скоростям колёс: колесо, вращающееся заметно медленнее
машины под тормозом, — блокировка; быстрее под газом — пробуксовка.
"""

from __future__ import annotations

import numpy as np

from ..grid import sample_intervals
from ..ibt import CORNERS

#: Рыскание, выше которого точка считается «в повороте», рад/с.
_YAW_CORNERING = 0.05

#: Мёртвые зоны, ниже которых руль и рыскание — шум, а не действие.
_STEER_DEADBAND = 0.05
_YAW_DEADBAND = 0.03

#: Проскальзывание колеса относительно машины, с которого считаем событие.
_SLIP_LOCKUP = 0.15
_SLIP_SPIN = 0.15

#: Ниже этой скорости (м/с) проскальзывание — численный шум у нуля, не событие.
_MIN_SPEED_MS = 5.0

#: Педали: нажатие, с которого фаза считается активной.
_PEDAL_ON = 0.1

#: Ведущие колёса для пробуксовки. RWD — самое частое допущение для сим-машин;
#: у полного привода пробуксует и перед, тогда метрика занизит, но не соврёт.
_DRIVEN = ("LR", "RR")


def balance_metrics(trace: dict[str, np.ndarray], lap_time: float) -> dict[str, float]:
    """Метрики баланса круга. Ключи `balance.*` и `grip.*`.

    Считает только то, для чего в трассировке есть каналы: без рыскания нет
    индекса поворачиваемости, без скоростей колёс — блокировок и пробуксовки.
    """
    t = trace["t"].astype(np.float64)
    dt = sample_intervals(t, lap_time)
    total = float(dt.sum()) or 1.0

    steer = np.abs(trace["SteeringWheelAngle"].astype(np.float64))
    steer_signed = trace["SteeringWheelAngle"].astype(np.float64)
    out: dict[str, float] = {}

    yaw = trace.get("YawRate")
    if yaw is not None:
        yaw = yaw.astype(np.float64)
        cornering = np.abs(yaw) > _YAW_CORNERING
        if cornering.any():
            # Индекс: сколько руля на единицу рыскания. Больше — руля крутят
            # много, а машина не доворачивает: недостаточная поворачиваемость.
            ratio = steer[cornering] / (np.abs(yaw[cornering]) + 1e-6)
            weights = dt[cornering]
            out["balance.understeer_index"] = float(
                np.average(ratio, weights=weights) if weights.sum() else np.mean(ratio)
            )
            # Контрруль: руль отвёрнут против направления поворота — ловля заноса.
            active = (steer > _STEER_DEADBAND) & (np.abs(yaw) > _YAW_DEADBAND)
            counter = active & (np.sign(steer_signed) != np.sign(yaw))
            out["balance.countersteer_pct"] = float(dt[counter].sum() / total)

    speed = trace.get("Speed")
    wheels = {c: trace.get(f"{c}speed") for c in CORNERS}
    if speed is not None and all(v is not None for v in wheels.values()):
        speed = speed.astype(np.float64)
        fast_enough = speed > _MIN_SPEED_MS
        safe_speed = np.where(fast_enough, speed, np.nan)
        slip = {c: (safe_speed - wheels[c].astype(np.float64)) / safe_speed for c in CORNERS}

        brake = trace.get("Brake")
        if brake is not None:
            braking = (brake.astype(np.float64) > _PEDAL_ON) & fast_enough
            worst_lock = np.nanmax(np.stack([slip[c] for c in CORNERS]), axis=0)
            locked = braking & (worst_lock > _SLIP_LOCKUP)
            out["grip.lockup_pct"] = float(dt[locked].sum() / total)

        throttle = trace.get("Throttle")
        if throttle is not None:
            driving = (throttle.astype(np.float64) > _PEDAL_ON) & fast_enough
            worst_spin = np.nanmin(np.stack([slip[c] for c in _DRIVEN]), axis=0)
            spinning = driving & (worst_spin < -_SLIP_SPIN)
            out["grip.wheelspin_pct"] = float(dt[spinning].sum() / total)

    return out
