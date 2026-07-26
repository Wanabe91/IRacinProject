import numpy as np
import pytest

from iracing_coach.grid import sample_intervals, segment_duration, segment_indices
from iracing_coach.metrics import (
    delta_curve,
    ideal_lap_time,
    lap_metrics,
    per_turn_delta,
    per_turn_durations,
)
from iracing_coach.metrics.lap import count_steering_reversals
from iracing_coach.turns import Turn

POINTS = 1000


def _trace(lap_time=100.0, **overrides):
    grid = np.linspace(0.0, 1.0, POINTS, endpoint=False).astype(np.float32)
    trace = {
        "dist_pct": grid,
        "t": (grid * lap_time).astype(np.float32),
        "Speed": np.full(POINTS, 40.0, dtype=np.float32),
        "Throttle": np.ones(POINTS, dtype=np.float32),
        "Brake": np.zeros(POINTS, dtype=np.float32),
        "SteeringWheelAngle": np.zeros(POINTS, dtype=np.float32),
        "LatAccel": np.zeros(POINTS, dtype=np.float32),
        "BrakeABSactive": np.zeros(POINTS, dtype=np.float32),
    }
    trace.update(overrides)
    return trace


def _turns(count=4):
    return [
        Turn(i + 1, i / count, i / count + 0.05, i / count + 0.1, "L", 50.0)
        for i in range(count)
    ]


def test_segment_indices_wrap_across_the_line():
    idx = segment_indices(0.98, 0.02, POINTS)
    assert idx[0] == 980 and idx[-1] == 20
    assert len(idx) == 41


def test_segment_duration_wraps_across_the_line():
    t = np.linspace(0.0, 99.9, POINTS)
    assert segment_duration(t, 100.0, 980, 20) == pytest.approx(100.0 - t[980] + t[20])


def test_sample_intervals_close_the_lap():
    t = np.linspace(0.0, 99.9, POINTS)
    assert sample_intervals(t, 100.0).sum() == pytest.approx(100.0)


def test_per_turn_durations_sums_to_lap_duration():
    trace = _trace(lap_time=100.0)
    durations = per_turn_durations(trace, _turns(), 100.0)
    assert sum(durations.values()) == pytest.approx(100.0, abs=1e-3)


def test_per_turn_delta_sums_to_the_lap_delta():
    """Ключевой инвариант: участки покрывают круг целиком.

    Если он нарушится, сумма потерь по подсказкам разойдётся с реальным
    отставанием круга, и приоритеты перестанут что-либо значить.
    """
    reference = _trace(lap_time=100.0)
    slower = _trace(lap_time=101.5)
    deltas = per_turn_delta(slower, reference, _turns(), 101.5, 100.0)
    assert sum(deltas.values()) == pytest.approx(1.5, abs=1e-3)


def test_per_turn_delta_sums_to_zero_against_itself():
    reference = _trace(lap_time=100.0)
    deltas = per_turn_delta(reference, reference, _turns(), 100.0, 100.0)
    assert sum(deltas.values()) == pytest.approx(0.0, abs=1e-6)


def test_per_turn_delta_holds_with_turn_crossing_the_line():
    turns = [Turn(1, 0.9, 0.95, 0.02, "L", 50.0), Turn(2, 0.4, 0.45, 0.5, "R", 60.0)]
    deltas = per_turn_delta(_trace(lap_time=102.0), _trace(lap_time=100.0), turns, 102.0, 100.0)
    assert sum(deltas.values()) == pytest.approx(2.0, abs=1e-3)


def test_delta_curve_is_pointwise_difference():
    assert np.allclose(delta_curve(_trace(101.0), _trace(100.0))[-1], 0.999, atol=0.01)


def _timed_trace(marks: dict[int, float], lap_time: float) -> dict[str, np.ndarray]:
    """Трассировка с заданным временем на входах в повороты.

    `marks` — {индекс сетки: накопленное время}; между ними время линейно.
    `ideal_lap_time` читает время только на этих индексах, поэтому такой
    трассировки достаточно, чтобы задать длительность каждого участка.
    """
    grid = np.linspace(0.0, 1.0, POINTS, endpoint=False)
    knots = sorted(marks)
    t = np.interp(
        np.arange(POINTS), knots + [POINTS], [marks[i] for i in knots] + [lap_time]
    )
    return {"dist_pct": grid.astype(np.float32), "t": t.astype(np.float32)}


def test_ideal_lap_stitches_best_segments_across_laps():
    """Идеал берёт лучший участок из любого круга — он не медленнее лучшего реального."""
    # Участки: [0,250) [250,500) [500,750) [750,0). Круг A силён в 1-м и 3-м,
    # круг B — во 2-м и 4-м; оба реально проезжают за 100 с.
    lap_a = _timed_trace({0: 0.0, 250: 20.0, 500: 50.0, 750: 75.0}, 100.0)
    lap_b = _timed_trace({0: 0.0, 250: 25.0, 500: 50.0, 750: 80.0}, 100.0)

    ideal, segments = ideal_lap_time([(lap_a, 100.0), (lap_b, 100.0)], _turns())

    assert ideal == pytest.approx(90.0, abs=1e-3)  # 20 + 25 + 25 + 20
    assert [seg.turn_no for seg in segments] == [1, 2, 3, 4]
    assert [seg.source for seg in segments] == [0, 1, 0, 1]
    assert sum(seg.duration_s for seg in segments) == pytest.approx(ideal)


def test_ideal_lap_of_empty_sample_is_zero():
    assert ideal_lap_time([], _turns()) == (0.0, [])


def test_coasting_counted_when_both_pedals_released():
    trace = _trace(
        Throttle=np.zeros(POINTS, dtype=np.float32),
        Brake=np.zeros(POINTS, dtype=np.float32),
    )
    assert lap_metrics(trace, 100.0)["coasting_pct"] == pytest.approx(1.0)


def test_full_throttle_measured_in_time_not_grid_points():
    """Сетка равномерна по дистанции: на прямой точка «стоит» меньше времени."""
    grid = np.linspace(0.0, 1.0, POINTS, endpoint=False)
    # Первая половина круга проезжается за 10 с, вторая — за 90 с.
    t = np.where(grid < 0.5, grid * 20.0, 10.0 + (grid - 0.5) * 180.0)
    throttle = np.where(grid < 0.5, 1.0, 0.0).astype(np.float32)
    trace = _trace(t=t.astype(np.float32), Throttle=throttle)
    share = lap_metrics(trace, 100.0)["full_throttle_pct"]
    assert share == pytest.approx(0.1, abs=0.01), "доля должна быть по времени, а не по точкам"


def test_steering_reversals_ignore_noise():
    noise = np.tile([0.0, 0.001, 0.0, -0.001], 100)
    assert count_steering_reversals(noise) == 0


def test_steering_reversals_count_real_direction_changes():
    signal = np.concatenate([np.linspace(0, 1, 50), np.linspace(1, -1, 50), np.linspace(-1, 0, 50)])
    assert count_steering_reversals(signal) == 2
