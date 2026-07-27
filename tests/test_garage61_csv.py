"""Парсинг и ресемплинг CSV телеметрии Garage61: алиасы, сетка, t, duration."""

from __future__ import annotations

import numpy as np
import pytest

from iracing_coach.garage61 import csv as g61csv
from iracing_coach.laps import GRID_POINTS


# -- синтетические CSV ------------------------------------------------------


def _csv_minimal(n: int = 200, lap_seconds: float = 90.0, length_m: float = 4000.0) -> str:
    """Минимальный CSV: LapDist + SessionTime + Speed, монотонные по дистанции.

    `frac` доходит до 1.0 (линия старт-финиш), как в реальном CSV круга.
    """
    lines = ["LapDist,SessionTime,Speed"]
    for i in range(n):
        frac = i / (n - 1)  # [0, 1] — полный круг от линии до линии
        lines.append(f"{frac * length_m:.3f},{frac * lap_seconds:.3f},{80 + 60 * frac:.2f}")
    return "\n".join(lines) + "\n"


def _csv_aliases(n: int = 200, lap_seconds: float = 90.0) -> str:
    """CSV с альтернативными именами колонок и лишним каналом YawRate."""
    lines = ["Distance,Time,Velocity,YawRate"]
    for i in range(n):
        frac = i / (n - 1)
        lines.append(f"{frac * 4000:.3f},{frac * lap_seconds:.3f},{20 + 10 * frac:.3f},{0.05:.4f}")
    return "\n".join(lines) + "\n"


def _csv_with_unknown_columns() -> str:
    """CSV с незнакомыми колонками — они сохраняются как есть под своим именем."""
    return (
        "LapDist,SessionTime,SomeUnknown\n"
        "0,0,1\n"
        "1000,1,2\n"
        "2000,2,3\n"
        "3000,3,4\n"
    )


# -- parse ------------------------------------------------------------------


def test_parse_canonical_names():
    parsed = g61csv.parse(_csv_minimal())
    assert set(parsed) == {"LapDist", "SessionTime", "Speed"}
    assert all(arr.dtype == np.float64 for arr in parsed.values())
    # Длины массивов одинаковые.
    n = len(parsed["LapDist"])
    assert all(len(arr) == n for arr in parsed.values())


def test_parse_resolves_aliases():
    """Distance/Time/Velocity сводятся к LapDist/SessionTime/Speed."""
    parsed = g61csv.parse(_csv_aliases())
    assert "LapDist" in parsed and "SessionTime" in parsed and "Speed" in parsed
    assert "YawRate" in parsed  # знакомый канал пилотажа проходит под каноничным именем


def test_parse_keeps_unknown_columns():
    """Незнакомое имя не теряется и не валит парсинг."""
    parsed = g61csv.parse(_csv_with_unknown_columns())
    assert "SomeUnknown" in parsed
    assert len(parsed["SomeUnknown"]) == 4


def test_parse_tolerates_empty_values():
    """Пропуск значения в ячейке — NaN, не исключение."""
    csv_text = "LapDist,SessionTime\n0,0\n,1\n2,2\n"
    parsed = g61csv.parse(csv_text)
    assert len(parsed["LapDist"]) == 3
    assert np.isnan(parsed["LapDist"][1])


def test_parse_empty_csv_returns_empty_dict():
    assert g61csv.parse("") == {}


# -- resample ---------------------------------------------------------------


def test_resample_produces_grid_of_1000():
    trace, duration = g61csv.resample(g61csv.parse(_csv_minimal()))
    assert len(trace["dist_pct"]) == GRID_POINTS
    assert trace["dist_pct"].dtype == np.float32
    # Сетка по дистанции: [0, 1), строго возрастающая.
    assert trace["dist_pct"][0] == pytest.approx(0.0)
    assert trace["dist_pct"][-1] < 1.0
    assert np.all(np.diff(trace["dist_pct"]) > 0)


def test_resample_t_is_monotonic_nondecreasing():
    trace, _ = g61csv.resample(g61csv.parse(_csv_minimal()))
    t = trace["t"]
    assert np.all(np.diff(t) >= 0)


def test_resample_duration_matches_manual_calc():
    """duration = SessionTime на dist=1 минус SessionTime на dist=0."""
    lap_seconds = 90.0
    _, duration = g61csv.resample(g61csv.parse(_csv_minimal(lap_seconds=lap_seconds)))
    # CSV линейный по дистанции: SessionTime на dist=0 это 0, на dist=1 это lap_seconds.
    assert duration == pytest.approx(lap_seconds, abs=1e-3)


def test_resample_normalizes_by_lapdist_max():
    """Дистанция нормируется на LapDist.max(), а не на track_length_m из БД."""
    trace, _ = g61csv.resample(g61csv.parse(_csv_minimal(length_m=4000.0)),
                               track_length_m=9999.0)
    # Сетка должна быть [0, 1): нормирование по собственному максимуму.
    assert trace["dist_pct"][-1] < 1.0
    assert trace["dist_pct"][0] == pytest.approx(0.0)


def test_resample_includes_extra_channels():
    trace, _ = g61csv.resample(g61csv.parse(_csv_minimal()))
    assert "Speed" in trace
    assert "dist_pct" in trace and "t" in trace
    # LapDist и SessionTime не дублируются как каналы trace.
    assert "LapDist" not in trace and "SessionTime" not in trace


def test_resample_without_speed_does_not_crash():
    """Отсутствие Speed/YawRate — не ошибка, их просто нет в trace."""
    csv_text = "LapDist,SessionTime\n0,0\n1000,1\n2000,2\n3000,3\n"
    trace, _ = g61csv.resample(g61csv.parse(csv_text))
    assert "Speed" not in trace
    assert "dist_pct" in trace


def test_resample_missing_lapdist_raises():
    with pytest.raises(ValueError, match="дистанции"):
        g61csv.resample({"SessionTime": np.array([0.0, 1.0])})


def test_resample_missing_sessiontime_raises():
    with pytest.raises(ValueError, match="времени"):
        g61csv.resample({"LapDist": np.array([0.0, 1.0])})
