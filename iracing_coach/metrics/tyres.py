"""Метрики шин по углам машины.

Работают на тех каналах, что до подпроекта A проект не читал: температуры
каркаса и поверхности по ширине протектора, горячее и холодное давление, износ.
Это данные машины, а не пилота, — по ним инженер судит о camber и давлениях.

Функция принимает трассировку круга и молча пропускает углы, чьих каналов в ней
нет: старые сессии до `reparse` их не содержат, и это не ошибка, а «пока нет
данных». Температуры и давления — медленные величины, поэтому усредняются по
кругу простым средним, без взвешивания по времени (взвешивание нужно долям
времени, а не непрерывным величинам).
"""

from __future__ import annotations

import numpy as np

from ..ibt import CORNERS

#: Внутренняя и внешняя кромки протектора в терминах зон канала L/M/R. Зависит от
#: борта: у левых колёс зона L — внешняя кромка, R — внутренняя; у правых наоборот.
#: corner -> (зона внутренней кромки, зона внешней кромки).
_INNER_OUTER: dict[str, tuple[str, str]] = {
    "LF": ("R", "L"),
    "LR": ("R", "L"),
    "RF": ("L", "R"),
    "RR": ("L", "R"),
}


def _zones(trace: dict[str, np.ndarray], corner: str, prefix: str) -> dict[str, np.ndarray] | None:
    """Три зоны канала (L/M/R) для угла, либо None если хоть одной нет."""
    zones = {z: trace.get(f"{corner}{prefix}{z}") for z in ("L", "M", "R")}
    if any(v is None for v in zones.values()):
        return None
    return zones


def tyre_metrics(trace: dict[str, np.ndarray]) -> dict[str, float]:
    """Метрики шин по всем углам, плоскими ключами `tyre.<угол>.<метрика>`.

    `temp_spread` и `wear_spread` знаковые: внутренняя кромка минус внешняя.
    Положительный перекос температуры — внутренняя кромка горячее, признак
    избыточного отрицательного развала или недокачанной шины.
    """
    out: dict[str, float] = {}
    for corner in CORNERS:
        inner_z, outer_z = _INNER_OUTER[corner]

        carcass = _zones(trace, corner, "temp")
        if carcass is not None:
            inner = float(np.mean(carcass[inner_z]))
            mid = float(np.mean(carcass["M"]))
            outer = float(np.mean(carcass[outer_z]))
            out[f"tyre.{corner}.carcass_temp"] = (inner + mid + outer) / 3.0
            out[f"tyre.{corner}.temp_inner"] = inner
            out[f"tyre.{corner}.temp_mid"] = mid
            out[f"tyre.{corner}.temp_outer"] = outer
            out[f"tyre.{corner}.temp_spread"] = inner - outer

        surface = _zones(trace, corner, "tempC")
        if surface is not None:
            out[f"tyre.{corner}.surface_temp"] = float(
                np.mean([np.mean(surface[z]) for z in ("L", "M", "R")])
            )

        hot = trace.get(f"{corner}pressure")
        if hot is not None:
            out[f"tyre.{corner}.pressure_hot"] = float(np.mean(hot))
        cold = trace.get(f"{corner}coldPressure")
        if cold is not None:
            out[f"tyre.{corner}.pressure_cold"] = float(np.mean(cold))

        wear = _zones(trace, corner, "wear")
        if wear is not None:
            inner = float(np.mean(wear[inner_z]))
            outer = float(np.mean(wear[outer_z]))
            out[f"tyre.{corner}.wear"] = float(
                np.mean([np.mean(wear[z]) for z in ("L", "M", "R")])
            )
            out[f"tyre.{corner}.wear_spread"] = inner - outer

    return out
