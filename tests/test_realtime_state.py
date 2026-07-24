"""StintState: обновление катящейся истории топлива/темпа по кадрам."""

from __future__ import annotations

from iracing_coach.realtime import source
from iracing_coach.realtime.state import StintState


def _frame(**kw):
    base = dict(
        session_time=0.0, lap=0, lap_dist_pct=0.0, lap_completed=0,
        fuel_level=50.0, speed=55.0, on_pit_road=False, track_surface=3,
        session_flags=0x0004, session_laps_remain=5, session_time_remain=150.0,
        lap_last_time=0.0, lap_best_time=0.0,
    )
    base.update(kw)
    return source.Frame(**base)


def test_records_fuel_used_on_lap_completion():
    st = StintState(avg_laps=3)
    st.update(_frame(lap_completed=0, fuel_level=50.0))
    st.update(_frame(lap_completed=1, fuel_level=45.0, lap_last_time=30.0))
    st.update(_frame(lap_completed=2, fuel_level=41.0, lap_last_time=31.0))
    assert list(st.fuel_used_samples) == [5.0, 4.0]
    assert list(st.lap_time_samples) == [30.0, 31.0]


def test_avg_window_bounds_history():
    st = StintState(avg_laps=2)
    fuels = [50.0, 45.0, 41.0, 38.0]
    for i, fuel in enumerate(fuels):
        st.update(_frame(lap_completed=i, fuel_level=fuel, lap_last_time=30.0 if i else 0.0))
    # Хранится не больше двух последних расходов: 4.0 и 3.0.
    assert list(st.fuel_used_samples) == [4.0, 3.0]


def test_pit_lap_excluded_from_fuel_samples():
    st = StintState()
    st.update(_frame(lap_completed=0, fuel_level=50.0))
    # На круге был пит — расход не репрезентативен, в выборку не идёт.
    st.update(_frame(lap_completed=0, fuel_level=48.0, on_pit_road=True))
    st.update(_frame(lap_completed=1, fuel_level=60.0, lap_last_time=40.0))
    assert list(st.fuel_used_samples) == []


def test_snapshot_exposes_current_fields():
    st = StintState()
    st.update(_frame(fuel_level=42.5, session_laps_remain=7, lap_last_time=29.5,
                     lap_completed=3))
    snap = st.snapshot()
    assert snap["fuel_level"] == 42.5
    assert snap["laps_remain"] == 7
    assert snap["lap_completed"] == 3
