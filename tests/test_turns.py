import numpy as np

from iracing_coach.turns import curvature, detect_turns


def _profile(shapes, points=1000):
    grid = np.linspace(0.0, 1.0, points, endpoint=False)
    shape = np.zeros(points)
    for centre, width, height in shapes:
        shape += height * np.exp(-0.5 * ((grid - centre) / width) ** 2)
    speed = (60.0 - 35.0 * shape).astype(np.float32)
    yaw = (shape * 0.35).astype(np.float32)
    lat = (shape * 12.0).astype(np.float32)
    return speed, yaw, lat


def test_curvature_is_inverse_radius():
    speed = np.array([20.0, 20.0])
    yaw = np.array([0.4, 0.2])
    assert np.allclose(curvature(speed, yaw), [0.02, 0.01])


def test_finds_each_corner():
    speed, yaw, lat = _profile([(0.2, 0.02, 1.0), (0.5, 0.03, 0.7), (0.8, 0.015, 0.9)])
    turns = detect_turns(speed, yaw, lat, expected_count=3, track_length_m=2000)
    assert len(turns) == 3
    assert [round(t.apex_pct, 1) for t in turns] == [0.2, 0.5, 0.8]


def test_plateau_is_one_corner_not_two():
    """Два бугра на вершине длинного поворота — всё ещё один поворот.

    Именно на этом ломался отбор по абсолютному порогу: он разрезал плато надвое
    и вытеснял настоящий, но пологий поворот.
    """
    speed, yaw, lat = _profile(
        [(0.30, 0.03, 1.00), (0.33, 0.03, 0.97), (0.70, 0.02, 0.35)]
    )
    turns = detect_turns(speed, yaw, lat, expected_count=2, track_length_m=2000)
    assert len(turns) == 2
    apexes = sorted(t.apex_pct for t in turns)
    assert apexes[0] < 0.4
    assert apexes[1] > 0.6, "пологий поворот не должен вытесняться бугром плато"


def test_separation_scales_with_track_length():
    """Порог разделения задан в метрах: на коротком кольце он даёт больше точек."""
    shapes = [(0.20, 0.010, 1.0), (0.24, 0.010, 0.9), (0.70, 0.015, 0.8)]
    speed, yaw, lat = _profile(shapes)
    short = detect_turns(speed, yaw, lat, expected_count=3, track_length_m=1000)
    assert len(short) == 3


def test_direction_from_lateral_acceleration():
    speed, yaw, lat = _profile([(0.5, 0.03, 1.0)])
    assert detect_turns(speed, yaw, lat, expected_count=1, track_length_m=2000)[0].direction == "L"
    assert detect_turns(speed, yaw, -lat, expected_count=1, track_length_m=2000)[0].direction == "R"


def test_boundaries_wrap_and_do_not_overlap():
    speed, yaw, lat = _profile([(0.02, 0.02, 1.0), (0.5, 0.03, 0.8)])
    turns = detect_turns(speed, yaw, lat, expected_count=2, track_length_m=2000)
    assert len(turns) == 2
    assert all(0.0 <= t.start_pct < 1.0 and 0.0 <= t.end_pct < 1.0 for t in turns)


def test_straight_track_has_no_turns():
    speed = np.full(1000, 60.0, dtype=np.float32)
    yaw = np.zeros(1000, dtype=np.float32)
    assert detect_turns(speed, yaw, yaw, track_length_m=2000) == []
