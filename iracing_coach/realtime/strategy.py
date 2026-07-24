"""Чистые функции чисел стинта — единственная дорога к цифрам стратегии.

Realtime-аналог `metrics/` + `facts.py`: LLM здесь ничего не считает, он только
озвучивает то, что вернули эти функции. Каждая честно отдаёт `None`, когда данных
ещё мало (нет ни одного завершённого чистого круга) — озвучивать нечего, а не
показывать ноль.
"""

from __future__ import annotations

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


def laps_remaining(state: StintState) -> float | None:
    """Кругов до конца: из счётчика кругов, иначе из остатка времени / средний темп."""
    if state.session_laps_remain is not None and state.session_laps_remain >= 0:
        return float(state.session_laps_remain)
    mean = _mean_lap_time(state)
    if mean is None or mean <= 0 or state.session_time_remain < 0:
        return None
    return state.session_time_remain / mean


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
