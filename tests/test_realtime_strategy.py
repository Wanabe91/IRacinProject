"""strategy.py: чистые функции чисел из StintState. LLM их не считает."""

from __future__ import annotations

import math

from iracing_coach.realtime import strategy
from iracing_coach.realtime.state import StintState


def _state(fuel_used, lap_times, *, fuel_level, laps_remain=-1, time_remain=-1.0,
           last_lap=0.0, best_lap=0.0):
    st = StintState(avg_laps=5)
    for u in fuel_used:
        st.fuel_used_samples.append(u)
    for t in lap_times:
        st.lap_time_samples.append(t)
    st.fuel_level = fuel_level
    st.session_laps_remain = laps_remain
    st.session_time_remain = time_remain
    st.last_lap_time = last_lap
    st.best_lap_time = best_lap
    return st


def test_fuel_per_lap_is_mean_of_samples():
    st = _state([5.0, 4.0, 3.0], [], fuel_level=40.0)
    assert strategy.fuel_per_lap(st) == 4.0


def test_fuel_per_lap_none_without_samples():
    assert strategy.fuel_per_lap(_state([], [], fuel_level=40.0)) is None


def test_laps_of_fuel():
    st = _state([4.0], [], fuel_level=20.0)
    assert strategy.laps_of_fuel(st) == 5.0


def test_laps_remaining_prefers_lap_counter():
    st = _state([4.0], [30.0], fuel_level=20.0, laps_remain=8, time_remain=999.0)
    assert strategy.laps_remaining(st) == 8.0


def test_laps_remaining_falls_back_to_time_over_pace():
    st = _state([4.0], [30.0], fuel_level=20.0, laps_remain=-1, time_remain=150.0)
    assert strategy.laps_remaining(st) == 5.0


def test_fuel_to_finish_with_margin():
    # Осталось 8 кругов, расход 4 л, запас 1 круг ⇒ нужно 9*4=36 л; в баке 20 ⇒ долить 16.
    st = _state([4.0], [30.0], fuel_level=20.0, laps_remain=8)
    assert strategy.fuel_to_finish(st, margin_laps=1.0) == 16.0


def test_fuel_to_finish_zero_when_enough():
    st = _state([4.0], [30.0], fuel_level=60.0, laps_remain=8)
    assert strategy.fuel_to_finish(st, margin_laps=1.0) == 0.0


def test_pace_delta():
    st = _state([], [], fuel_level=40.0, last_lap=31.2, best_lap=30.0)
    assert math.isclose(strategy.pace_delta(st), 1.2, abs_tol=1e-9)


def test_laps_remaining_ignores_unlimited_sentinel():
    """iRacing шлёт SessionLapsRemain=32767 в сессиях без лимита кругов (практика,
    тренировка). Принять сентинел за настоящее число — значит выдать «до конца
    32767 кругов» и сделать топливный детектор вечно-истинным."""
    st = _state([4.0], [], fuel_level=40.0, laps_remain=32767, time_remain=-1.0)
    assert strategy.laps_remaining(st) is None


def test_laps_remaining_uses_time_when_laps_unlimited():
    """Сентинел не должен закрывать дорогу к оценке по остатку времени."""
    st = _state([4.0], [60.0], fuel_level=40.0, laps_remain=32767, time_remain=300.0)
    assert strategy.laps_remaining(st) == 5.0


def test_fuel_to_finish_none_when_session_unlimited():
    st = _state([4.0], [], fuel_level=40.0, laps_remain=32767, time_remain=-1.0)
    assert strategy.fuel_to_finish(st) is None


def test_laps_remaining_ignores_unlimited_time_sentinel():
    """Второй сентинел того же класса: в сессии без лимита времени iRacing шлёт
    SessionTimeRemain=604800 (семь суток). Через него «кругов до конца» снова
    становится числом с потолка — 6720 вместо честного «не знаю»."""
    st = _state([4.0], [90.0], fuel_level=40.0, laps_remain=32767, time_remain=604800.0)
    assert strategy.laps_remaining(st) is None


def test_time_remaining_honest_about_unlimited():
    """`session_time_remain` уезжает в кадр напрямую, поэтому сентинел обязан
    гаснуть здесь же: иначе на экране «до конца 10080:00»."""
    limited = _state([], [], fuel_level=40.0, time_remain=900.0)
    assert strategy.time_remaining(limited) == 900.0
    unlimited = _state([], [], fuel_level=40.0, time_remain=604800.0)
    assert strategy.time_remaining(unlimited) is None
    unknown = _state([], [], fuel_level=40.0, time_remain=-1.0)
    assert strategy.time_remaining(unknown) is None
