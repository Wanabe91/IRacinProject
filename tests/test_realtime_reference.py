"""Провайдер эталона: из refs+Parquet в две колонки для интерполяции."""

from __future__ import annotations

import numpy as np

from iracing_coach import db, traces
from iracing_coach.realtime.reference import (
    NullReferences,
    SqliteReferences,
    build_reference,
)
from iracing_coach.realtime.source import Identity


def _db_with_reference(tmp_path, *, duration_s: float = 60.0):
    """База с одним эталонным кругом и его трассировкой на диске."""
    conn = db.connect(tmp_path / "t.db")
    conn.execute("INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'testtrack short', 'T')")
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (1, 'testcar', 'C')")
    conn.execute(
        "INSERT INTO sessions (id, ibt_path, file_hash, track_id, car_id)"
        " VALUES (1, 'x.ibt', 'h', 1, 1)"
    )
    grid = np.linspace(0.0, 1.0, 1000, endpoint=False).astype(np.float32)
    path = tmp_path / "ref.parquet"
    traces.write_trace(path, {"dist_pct": grid, "t": (grid * duration_s).astype(np.float32)})
    conn.execute(
        "INSERT INTO laps (id, session_id, lap_no, lap_time, duration_s, trace_path)"
        " VALUES (1, 1, 3, ?, ?, ?)",
        (duration_s, duration_s, str(path)),
    )
    conn.execute(
        "INSERT INTO refs (track_id, car_id, kind, lap_id, trace_path)"
        " VALUES (1, 1, 'best', 1, ?)",
        (str(path),),
    )
    conn.commit()
    return conn


def test_loads_reference_for_track_and_car(tmp_path):
    conn = _db_with_reference(tmp_path)
    ref = SqliteReferences(conn).load(Identity("testtrack short", "testcar"))
    assert ref is not None
    assert ref.lap_time_s == 60.0
    assert len(ref.dist_pct) == len(ref.t)
    conn.close()


def test_curve_is_closed_with_full_lap_point(tmp_path):
    """Сетка resample_lap кончается на 0.999. Без замыкания np.interp зажала бы
    последний 0.1% круга к константе — прямо перед линией, где на дельту и
    смотрят."""
    conn = _db_with_reference(tmp_path)
    ref = SqliteReferences(conn).load(Identity("testtrack short", "testcar"))
    assert ref.dist_pct[-1] == 1.0
    assert ref.t[-1] == 60.0
    assert float(np.interp(0.9995, ref.dist_pct, ref.t)) > float(ref.t[-2])
    conn.close()


def test_unknown_pairing_gives_none(tmp_path):
    """Чужая машина на той же трассе — это другой эталон, а не тот же самый."""
    conn = _db_with_reference(tmp_path)
    provider = SqliteReferences(conn)
    assert provider.load(Identity("testtrack short", "othercar")) is None
    assert provider.load(Identity("othertrack", "testcar")) is None
    conn.close()


def test_missing_parquet_gives_none_not_exception(tmp_path):
    """Трассировку удалили руками — фоновый поток движка не должен об этом
    падать, слот просто скажет «нет эталона»."""
    conn = _db_with_reference(tmp_path)
    (tmp_path / "ref.parquet").unlink()
    assert SqliteReferences(conn).load(Identity("testtrack short", "testcar")) is None
    conn.close()


def test_null_provider_always_none():
    assert NullReferences().load(Identity("t", "c")) is None


def test_build_reference_appends_closing_point():
    ref = build_reference(np.array([0.0, 0.5]), np.array([0.0, 30.0]), 60.0)
    assert list(ref.dist_pct) == [0.0, 0.5, 1.0]
    assert list(ref.t) == [0.0, 30.0, 60.0]
    assert ref.lap_time_s == 60.0
