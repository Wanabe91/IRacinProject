"""events.py: эджевые детекторы — срабатывают на переходе и ровно один раз."""

from __future__ import annotations

from iracing_coach.realtime.events import Detectors, Event
from iracing_coach.realtime.state import StintState


def _state(**kw):
    st = StintState(avg_laps=5)
    st.fuel_level = kw.get("fuel_level", 40.0)
    st.lap_completed = kw.get("lap_completed", 0)
    st.session_laps_remain = kw.get("laps_remain", 10)
    st.session_flags = kw.get("flags", 0x0004)
    st.track_surface = kw.get("surface", 3)
    for u in kw.get("fuel_used", []):
        st.fuel_used_samples.append(u)
    return st


def test_lap_completed_fires_once_per_lap():
    det = Detectors()
    # Первый poll — только опорная точка: не срабатывает.
    assert not any(e.name == "lap_completed" for e in det.poll(_state(lap_completed=0)))
    # Счётчик вырос — событие ровно один раз.
    assert any(e.name == "lap_completed" for e in det.poll(_state(lap_completed=1)))
    # Тот же счётчик — второй раз молчит.
    assert not any(e.name == "lap_completed" for e in det.poll(_state(lap_completed=1)))


def test_fuel_marginal_fires_on_threshold_crossing_only_once():
    det = Detectors(margin_laps=1.0)
    # Хватает на 3 круга (12 л / 4 л), до конца 10 ⇒ впритык.
    marginal = _state(fuel_used=[4.0], fuel_level=12.0, laps_remain=10)
    fired = [e for e in det.poll(marginal) if e.name == "fuel_marginal"]
    assert len(fired) == 1
    # Ещё хуже, но событие уже сообщено — молчим.
    worse = _state(fuel_used=[4.0], fuel_level=8.0, laps_remain=10)
    assert not any(e.name == "fuel_marginal" for e in det.poll(worse))


def test_fuel_marginal_silent_when_plenty():
    det = Detectors()
    plenty = _state(fuel_used=[4.0], fuel_level=80.0, laps_remain=10)
    assert not any(e.name == "fuel_marginal" for e in det.poll(plenty))


def test_flag_change_fires_on_phase_transition():
    det = Detectors()
    det.poll(_state(flags=0x0004))               # зелёный — засев
    fired = det.poll(_state(flags=0x0008))       # жёлтый
    assert any(e.name == "flag_change" for e in fired)


def test_off_track_fires_when_leaving_surface():
    det = Detectors()
    det.poll(_state(surface=3))
    assert any(e.name == "off_track" for e in det.poll(_state(surface=0)))


def test_event_snapshot_is_dict():
    det = Detectors()
    det.poll(_state(lap_completed=0))                       # опорная точка
    events = det.poll(_state(lap_completed=1))              # срабатывает lap_completed
    lap_events = [e for e in events if e.name == "lap_completed"]
    assert lap_events and isinstance(lap_events[0], Event)
    assert isinstance(lap_events[0].snapshot, dict)


def test_off_track_silent_on_pit_road():
    """PlayerTrackSurface: 1 — в боксе, 2 — подъезд к боксам, 3 — на трассе.
    Заезд в боксы не сход: иначе инженер орёт «вылетел» на каждом пит-стопе и
    защёлкивается, а настоящий вылет потом уже не сообщит."""
    det = Detectors()
    det.poll(_state(surface=3))
    assert not any(e.name == "off_track" for e in det.poll(_state(surface=1)))
    assert not any(e.name == "off_track" for e in det.poll(_state(surface=2)))
    # Вернулись на трассу и реально вылетели — вот теперь событие.
    det.poll(_state(surface=3))
    assert any(e.name == "off_track" for e in det.poll(_state(surface=0)))


def test_fuel_marginal_silent_when_session_unlimited():
    """В сессии без лимита кругов «до конца» неизвестно — сравнивать не с чем."""
    det = Detectors(margin_laps=1.0)
    st = _state(fuel_used=[4.0], fuel_level=12.0, laps_remain=32767)
    assert not any(e.name == "fuel_marginal" for e in det.poll(st))
