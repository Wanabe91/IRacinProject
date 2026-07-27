"""Этап 3 Garage61: ingest.analyse пишет оба вида refs и остаётся идемпотентным.

После Этапа 2 `references.fetch_top_n` кладёт круги в ``community_laps`` и пишет
``refs kind='community'``. Этап 3 делает ``analyse`` ответственным за поддержку
обоих refs в консистентном состоянии: best получает ``lap_time``/``duration_s``
(новые колонки v7), а community — переписывается из самого быстрого
``community_laps`` на каждом проходе (sync мог прибавить/обновить круги).
Повороты НЕ переобнаруживаются.
"""

from __future__ import annotations

import pytest

from iracing_coach import db, ingest
from conftest import build_ibt, synth_session


@pytest.fixture
def db_with_link(tmp_path):
    """База из одной сессии synth_session: импорт + analyse.

    Связка (track_id, car_id) и trace_path первого локального круга нужны, чтобы
    вставить community_laps с валидным parquet (переиспользуем локальный файл —
    synth_session даёт одинаковые круги).
    """
    db_path = tmp_path / "ingest_refs.db"
    laps_root = tmp_path / "laps"
    conn = db.connect(db_path)
    ibt = build_ibt(tmp_path / "synth.ibt", synth_session())
    ingest.import_file(conn, ibt, laps_root)
    ingest.analyse(conn)
    link = conn.execute(
        "SELECT s.track_id, s.car_id, l.trace_path"
        " FROM sessions s JOIN laps l ON l.session_id = s.id"
        " WHERE l.is_clean = 1 ORDER BY l.id LIMIT 1"
    ).fetchone()
    conn.close()
    return db_path, int(link["track_id"]), int(link["car_id"]), link["trace_path"]


def _insert_community_lap(db_path, track_id, car_id, trace_path, *, duration=55.0):
    conn = db.connect(db_path, ensure_schema=False)
    conn.execute(
        "INSERT INTO community_laps"
        " (track_id, car_id, g61_lap_id, driver_name, lap_time, duration_s, trace_path)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (track_id, car_id, "g61-fast", "Community Racer", duration, duration, trace_path),
    )
    conn.commit()
    conn.close()


def test_analyse_writes_best_ref_with_lap_time_and_duration(db_with_link):
    """analyse заполняет lap_time/duration_s у refs kind='best' (R6)."""
    db_path, track_id, car_id, _ = db_with_link
    conn = db.connect(db_path, ensure_schema=False)
    ref = conn.execute(
        "SELECT lap_id, trace_path, lap_time, duration_s FROM refs"
        " WHERE track_id = ? AND car_id = ? AND kind = 'best'",
        (track_id, car_id),
    ).fetchone()
    conn.close()
    assert ref is not None
    assert ref["lap_id"] is not None
    assert ref["lap_time"] is not None, "lap_time у best должен быть заполнен"
    assert ref["duration_s"] is not None, "duration_s у best должен быть заполнен"
    assert ref["lap_time"] == pytest.approx(60.0, abs=0.1)  # synth_session lap_seconds


def test_analyse_writes_community_ref_from_fastest_community_lap(db_with_link):
    """После появления community_laps analyse дописывает refs kind='community'."""
    db_path, track_id, car_id, trace_path = db_with_link
    _insert_community_lap(db_path, track_id, car_id, trace_path, duration=55.0)

    conn = db.connect(db_path, ensure_schema=False)
    ingest.analyse(conn)
    ref = conn.execute(
        "SELECT lap_id, trace_path, lap_time, duration_s FROM refs"
        " WHERE track_id = ? AND car_id = ? AND kind = 'community'",
        (track_id, car_id),
    ).fetchone()
    conn.close()
    assert ref is not None
    assert ref["lap_id"] is None  # чужой круг не лежит в laps
    assert ref["lap_time"] == pytest.approx(55.0)
    assert ref["duration_s"] == pytest.approx(55.0)
    assert ref["trace_path"] == trace_path


def test_analyse_community_ref_picks_fastest_when_multiple(db_with_link):
    """Нескольких community-кругов → refs kind='community' указывает на самый быстрый."""
    db_path, track_id, car_id, trace_path = db_with_link
    conn = db.connect(db_path, ensure_schema=False)
    # Три разных g61_lap_id с разными lap_time.
    for i, dur in enumerate((57.0, 53.0, 59.0)):
        conn.execute(
            "INSERT INTO community_laps"
            " (track_id, car_id, g61_lap_id, driver_name, lap_time, duration_s, trace_path)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (track_id, car_id, f"g61-{i}", f"D{i}", dur, dur, trace_path),
        )
    conn.commit()
    ingest.analyse(conn)
    ref = conn.execute(
        "SELECT lap_time, duration_s, trace_path FROM refs"
        " WHERE track_id = ? AND car_id = ? AND kind = 'community'",
        (track_id, car_id),
    ).fetchone()
    conn.close()
    # Самый быстрый — g61-1 (53.0).
    assert ref["lap_time"] == pytest.approx(53.0)
    assert ref["duration_s"] == pytest.approx(53.0)


def test_analyse_is_idempotent_for_both_refs(db_with_link):
    """Повторный analyse перезаписывает refs, не дублирует (UNIQUE per kind)."""
    db_path, track_id, car_id, trace_path = db_with_link
    _insert_community_lap(db_path, track_id, car_id, trace_path, duration=55.0)

    conn = db.connect(db_path, ensure_schema=False)
    ingest.analyse(conn)
    ingest.analyse(conn)
    counts = conn.execute(
        "SELECT kind, COUNT(*) AS n FROM refs WHERE track_id = ? AND car_id = ?"
        " GROUP BY kind",
        (track_id, car_id),
    ).fetchall()
    conn.close()
    by_kind = {row["kind"]: row["n"] for row in counts}
    assert by_kind.get("best") == 1
    assert by_kind.get("community") == 1


def test_analyse_does_not_touch_turns_when_writing_community_ref(db_with_link):
    """Авторазметка поворотов не переобнаруживается — turns едины для связки."""
    db_path, track_id, car_id, trace_path = db_with_link
    conn = db.connect(db_path, ensure_schema=False)
    turns_before = conn.execute(
        "SELECT turn_no, start_pct, apex_pct, end_pct FROM turns"
        " WHERE track_id = ? AND car_id = ? ORDER BY turn_no",
        (track_id, car_id),
    ).fetchall()
    conn.close()

    _insert_community_lap(db_path, track_id, car_id, trace_path, duration=55.0)
    conn = db.connect(db_path, ensure_schema=False)
    ingest.analyse(conn)
    turns_after = conn.execute(
        "SELECT turn_no, start_pct, apex_pct, end_pct FROM turns"
        " WHERE track_id = ? AND car_id = ? ORDER BY turn_no",
        (track_id, car_id),
    ).fetchall()
    conn.close()
    assert turns_before == turns_after


def test_analyse_without_community_laps_does_not_write_community_ref(db_with_link):
    """Нет community_laps → community-refs не появляется (как и до Этапа 3)."""
    db_path, track_id, car_id, _ = db_with_link
    conn = db.connect(db_path, ensure_schema=False)
    ingest.analyse(conn)
    n = conn.execute(
        "SELECT COUNT(*) AS n FROM refs"
        " WHERE track_id = ? AND car_id = ? AND kind = 'community'",
        (track_id, car_id),
    ).fetchone()["n"]
    conn.close()
    assert n == 0
