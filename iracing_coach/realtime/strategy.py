"""Чистые функции чисел стинта — единственная дорога к цифрам стратегии.

Realtime-аналог `metrics/` + `facts.py`: LLM здесь ничего не считает, он только
озвучивает то, что вернули эти функции. Каждая честно отдаёт `None`, когда данных
ещё мало (нет ни одного завершённого чистого круга) — озвучивать нечего, а не
показывать ноль.
"""

from __future__ import annotations

from .source import UNLIMITED_LAPS, UNLIMITED_TIME_S
from .state import StintState


def fuel_per_lap(state: StintState) -> float | None:
    """Катящееся среднее расхода за круг по последним N чистым кругам."""
    samples = state.fuel_used_samples
    if not samples:
        return None
    return sum(samples) / len(samples)


def _mean_lap_time(state: StintState) -> float | None:
    samples = state.lap_time_samples
    if not samples:
        return None
    return sum(samples) / len(samples)


def laps_of_fuel(state: StintState) -> float | None:
    """Сколько кругов проедем на текущем остатке: уровень / расход."""
    per_lap = fuel_per_lap(state)
    if per_lap is None or per_lap <= 0:
        return None
    return state.fuel_level / per_lap


def time_remaining(state: StintState) -> float | None:
    """Секунд до конца сессии, либо None, если лимита времени нет или он неизвестен."""
    remain_s = state.session_time_remain
    if remain_s is None or not 0 <= remain_s < UNLIMITED_TIME_S:
        return None
    return float(remain_s)


def laps_remaining(state: StintState) -> float | None:
    """Кругов до конца: из счётчика кругов, иначе из остатка времени / средний темп.

    `UNLIMITED_LAPS` — не число, а признак «лимита кругов нет» (практика, гонка по
    времени). Принять его за настоящее значение хуже, чем не знать ответа: «до
    конца 32767 кругов» уезжает и в плитку, и в `fuel_to_finish`, а детектор
    топлива становится вечно-истинным и после первого же ложного срабатывания
    защёлкивается на всю сессию.
    """
    laps = state.session_laps_remain
    if laps is not None and 0 <= laps < UNLIMITED_LAPS:
        return float(laps)
    mean = _mean_lap_time(state)
    remain_s = state.session_time_remain
    if mean is None or mean <= 0 or not 0 <= remain_s < UNLIMITED_TIME_S:
        return None
    return remain_s / mean


def fuel_to_finish(state: StintState, margin_laps: float = 1.0) -> float | None:
    """Сколько долить, чтобы дойти до конца с запасом `margin_laps` кругов.

    Согласуется с логикой Auto Fuel — это совет, не команда. Хватает — 0.
    """
    per_lap = fuel_per_lap(state)
    remaining = laps_remaining(state)
    if per_lap is None or remaining is None:
        return None
    need = (remaining + margin_laps) * per_lap
    return max(0.0, need - state.fuel_level)


def pace_delta(state: StintState) -> float | None:
    """Дельта последнего круга к лучшему (с). Плюс — медленнее."""
    if state.last_lap_time <= 0 or state.best_lap_time <= 0:
        return None
    return state.last_lap_time - state.best_lap_time
