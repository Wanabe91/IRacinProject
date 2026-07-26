"""DeltaTracker: точка отсчёта круга, гейты и само число дельты.

Эталон везде один и тот же и намеренно тривиальный — круг за 60 с с постоянной
скоростью, `t = pct * 60`. На такой кривой ожидаемую дельту можно посчитать в
уме, и тест проверяет арифметику, а не совпадение с самой собой.
"""

from __future__ import annotations

import numpy as np

from iracing_coach.realtime.delta import DeltaTracker
from iracing_coach.realtime.reference import build_reference
from iracing_coach.realtime.source import Frame

_GRID = np.linspace(0.0, 1.0, 1000, endpoint=False)
REF = build_reference(_GRID, _GRID * 60.0, 60.0)


def _frame(session_time: float, pct: float, *, on_pit_road: bool = False) -> Frame:
    return Frame(
        session_time=session_time,
        lap=1,
        lap_dist_pct=pct,
        lap_completed=1,
        fuel_level=40.0,
        speed=50.0,
        on_pit_road=on_pit_road,
        track_surface=3,
        session_flags=0x0004,
        session_laps_remain=5,
        session_time_remain=300.0,
        lap_last_time=60.0,
        lap_best_time=60.0,
    )


def _tracker(reference=REF) -> DeltaTracker:
    tr = DeltaTracker()
    tr.set_reference(reference)
    return tr


def _cross_line(tr: DeltaTracker, at: float = 100.0) -> None:
    """Провести трекер через линию: кадр до неё и кадр после."""
    tr.update(_frame(at, 0.99))
    tr.update(_frame(at + 1.0 / 60, 0.0))


def test_no_reference_reports_no_ref():
    tr = _tracker(None)
    tr.update(_frame(0.0, 0.5))
    assert tr.snapshot().state == "no_ref"


def test_before_the_line_reports_warmup():
    """Пока линию не пересекли, честного нуля отсчёта нет: показывать нечего."""
    tr = _tracker()
    tr.update(_frame(0.0, 0.4))
    snap = tr.snapshot()
    assert snap.state == "warmup"
    assert snap.delta_s is None
    assert snap.ref_lap_s == 60.0     # подпись «эталон 1:00.0» осмысленна и тут


def test_on_pace_gives_zero_delta():
    tr = _tracker()
    _cross_line(tr, at=100.0)
    # Ровно эталонный темп: половина круга за 30 с.
    tr.update(_frame(130.0, 0.5))
    snap = tr.snapshot()
    assert snap.state == "ok"
    assert abs(snap.delta_s) < 0.02


def test_slower_than_reference_is_positive():
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(131.5, 0.5))     # половина круга за 31.5 с вместо 30
    assert abs(tr.snapshot().delta_s - 1.5) < 0.02


def test_faster_than_reference_is_negative():
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(129.4, 0.5))
    assert abs(tr.snapshot().delta_s + 0.6) < 0.02


def test_predicted_lap_is_reference_plus_delta():
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(131.5, 0.5))
    snap = tr.snapshot()
    assert abs(snap.predicted_lap_s - (60.0 + snap.delta_s)) < 1e-6


def test_line_time_is_interpolated_between_frames():
    """Кадр на 60 Гц — это метры пути, а число показывается до сотых. Линия
    между двумя кадрами обязана попадать не в кадр, а между ними."""
    tr = _tracker()
    # Линия ровно посередине между кадрами: 0.995 -> 0.005, шаг 0.01 круга.
    tr.update(_frame(100.0, 0.995))
    tr.update(_frame(100.6, 0.005))   # 0.6 с на 1% круга
    # t0 = 100.3, значит на 0.5 круга при эталонном темпе ждём 130.3.
    tr.update(_frame(130.3, 0.5))
    assert abs(tr.snapshot().delta_s) < 0.02


def test_rollback_to_pits_is_not_a_new_lap():
    """Откат процента (tow, телепорт в боксы) роняет lap_dist_pct, но кругом не
    является: порог 0.9/0.1 отличает настоящий разворот от отката."""
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(130.0, 0.5))
    before = tr.snapshot().delta_s
    tr.update(_frame(131.0, 0.3))     # процент упал, но не через линию
    tr.update(_frame(161.0, 0.5))     # снова та же точка, спустя 31 с
    assert tr.snapshot().delta_s > before + 25   # отсчёт НЕ перезапускался


def test_pit_road_gates_the_whole_lap():
    """Пит где угодно в круге гасит число до следующего пересечения линии —
    и на круге заезда, и на круге выезда."""
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(120.0, 0.3, on_pit_road=True))
    tr.update(_frame(130.0, 0.5))     # уже не на пит-лейне, но круг испорчен
    assert tr.snapshot().state == "pit"


def test_pit_gate_clears_on_next_line():
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(120.0, 0.3, on_pit_road=True))
    _cross_line(tr, at=160.0)
    tr.update(_frame(190.0, 0.5))
    assert tr.snapshot().state == "ok"


def test_pit_exit_after_the_line_keeps_gate_raised():
    """Выезд с питов часто заканчивается уже ЗА линией: кадр сразу после неё
    всё ещё на пит-лейне, и круг выезда обязан остаться закрытым."""
    tr = _tracker()
    tr.update(_frame(100.0, 0.99, on_pit_road=True))
    tr.update(_frame(100.02, 0.0, on_pit_road=True))
    tr.update(_frame(130.0, 0.5))
    assert tr.snapshot().state == "pit"


def test_set_reference_forgets_the_lap():
    """Новый заход в источник — за обрывом почти всегда новая сессия: и эталон,
    и точка отсчёта обязаны начаться заново."""
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(130.0, 0.5))
    assert tr.snapshot().state == "ok"
    tr.set_reference(REF)
    tr.update(_frame(200.0, 0.5))
    assert tr.snapshot().state == "warmup"
