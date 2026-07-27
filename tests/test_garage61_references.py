"""fetch_top_n: скачивание community-кругов, хранение и мягкая деградация."""

from __future__ import annotations

import json

import pytest
import requests

from iracing_coach import db, settings as app_settings
from iracing_coach.garage61 import references
from iracing_coach.traces import read_trace
from fakes import FakeG61Client


# Реалистичный валидный CSV одного круга (LapDist + SessionTime + Speed).
_VALID_CSV = (
    "LapDist,SessionTime,Speed\n"
    + "\n".join(
        f"{i / 199 * 4000:.2f},{i / 199 * 90:.3f},{80 + 60 * i / 199:.2f}"
        for i in range(200)
    )
    + "\n"
)


def _laps_response() -> list[dict]:
    """Три круга: lap-3 самый быстрый (его ждём в refs kind='community')."""
    return [
        {
            "id": "lap-1",
            "lapTime": 90.0,
            "driver": {"name": "Alice Fast"},
            "conditions": {"trackTemp": 24.0, "trackWetness": 0, "fuelLevel": 45.0},
        },
        {
            "id": "lap-2",
            "lapTime": 85.5,
            "driver": {"name": "Bob Faster"},
            "conditions": {"trackTemp": 25.0},
        },
        {
            "id": "lap-3",
            "lapTime": 83.2,
            "driver": {"name": "Carol Fastest"},
            "conditions": {},
        },
    ]


@pytest.fixture
def db_with_link(tmp_path, monkeypatch):
    """База со связкой трасса+машина, у которой есть ir_*_id (мост по бандлу)."""
    db_path = tmp_path / "refs.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    traces_root = tmp_path / "traces"
    conn = db.connect(db_path)
    # 509/170 — присутствуют в бандле ids.json.
    conn.execute(
        "INSERT INTO tracks (id, ir_name, display_name, length_m, ir_track_id)"
        " VALUES (1, 'summitspeedway', 'Summit Point', 4000.0, 509)"
    )
    conn.execute(
        "INSERT INTO cars (id, ir_path, screen_name, ir_car_id)"
        " VALUES (1, 'fordgt2017', 'Ford GT 2017', 170)"
    )
    conn.commit()
    conn.close()
    return db_path, traces_root


def _client() -> FakeG61Client:
    return FakeG61Client(
        laps_data=_laps_response(),
        csv_by_id={f"lap-{i}": _VALID_CSV for i in (1, 2, 3)},
    )


# -- успех ------------------------------------------------------------------


def test_fetch_top_n_stores_community_laps_and_ref(db_with_link):
    db_path, traces_root = db_with_link
    conn = db.connect(db_path)
    count = references.fetch_top_n(
        _client(), conn, track_id=1, car_id=1, trace_root=traces_root
    )
    assert count == 3

    rows = conn.execute(
        "SELECT g61_lap_id, driver_name, lap_time, duration_s, conditions"
        " FROM community_laps ORDER BY lap_time"
    ).fetchall()
    assert [r["g61_lap_id"] for r in rows] == ["lap-3", "lap-2", "lap-1"]
    assert rows[0]["driver_name"] == "Carol Fastest"
    assert rows[0]["lap_time"] == pytest.approx(83.2)
    # conditions — JSON; у lap-2 нет fuelLevel (его и не пишем).
    assert json.loads(rows[1]["conditions"])["track_temp"] == 25.0
    assert "fuel_level" not in json.loads(rows[1]["conditions"])

    # refs kind='community' указывает на самый быстрый (lap-3).
    ref = conn.execute(
        "SELECT kind, lap_id, trace_path, lap_time, duration_s FROM refs"
        " WHERE track_id = 1 AND car_id = 1 AND kind = 'community'"
    ).fetchone()
    assert ref is not None
    assert ref["lap_id"] is None
    assert ref["lap_time"] == pytest.approx(83.2)
    conn.close()


def test_trace_file_is_readable(db_with_link):
    """Сохранённый trace читается read_trace и содержит dist_pct + t + каналы."""
    db_path, traces_root = db_with_link
    conn = db.connect(db_path)
    references.fetch_top_n(_client(), conn, track_id=1, car_id=1, trace_root=traces_root)
    conn.close()

    trace_files = list(traces_root.glob("*.parquet"))
    assert len(trace_files) == 3
    trace = read_trace(traces_root / "lap-3.parquet")
    assert "dist_pct" in trace and "t" in trace and "Speed" in trace
    assert len(trace["dist_pct"]) == 1000


# -- идемпотентность --------------------------------------------------------


def test_fetch_top_n_is_idempotent(db_with_link):
    """Повторный sync не дублирует строки (UNIQUE g61_lap_id)."""
    db_path, traces_root = db_with_link
    conn = db.connect(db_path)
    references.fetch_top_n(_client(), conn, track_id=1, car_id=1, trace_root=traces_root)
    references.fetch_top_n(_client(), conn, track_id=1, car_id=1, trace_root=traces_root)
    count = conn.execute("SELECT COUNT(*) FROM community_laps").fetchone()[0]
    ref_count = conn.execute(
        "SELECT COUNT(*) FROM refs WHERE kind = 'community'"
    ).fetchone()[0]
    conn.close()
    assert count == 3
    assert ref_count == 1


# -- мягкая деградация ------------------------------------------------------


def test_fetch_top_n_http_error_returns_zero(db_with_link):
    """requests.HTTPError (нет Pro/сети) → 0, без исключения."""
    db_path, traces_root = db_with_link
    client = FakeG61Client(raise_on_laps=requests.HTTPError("403 Forbidden"))
    conn = db.connect(db_path)
    assert references.fetch_top_n(client, conn, track_id=1, car_id=1,
                                  trace_root=traces_root) == 0
    assert conn.execute("SELECT COUNT(*) FROM community_laps").fetchone()[0] == 0
    conn.close()


def test_fetch_top_n_empty_laps_returns_zero(db_with_link):
    """Нет кругов под условия → 0."""
    db_path, traces_root = db_with_link
    client = FakeG61Client(laps_data=[])
    conn = db.connect(db_path)
    assert references.fetch_top_n(client, conn, track_id=1, car_id=1,
                                  trace_root=traces_root) == 0
    conn.close()


def test_fetch_top_n_no_id_bridge_returns_zero(db_with_link):
    """ir_*_id == 0 и name_match пуст → моста нет, фича спит."""
    db_path, traces_root = db_with_link
    conn = db.connect(db_path)
    conn.execute("UPDATE cars SET ir_car_id = 0 WHERE id = 1")
    conn.execute("UPDATE tracks SET ir_track_id = 0 WHERE id = 1")
    conn.commit()
    client = FakeG61Client(cars_data=[], tracks_data=[])
    assert references.fetch_top_n(client, conn, track_id=1, car_id=1,
                                  trace_root=traces_root) == 0
    assert conn.execute("SELECT COUNT(*) FROM community_laps").fetchone()[0] == 0
    conn.close()


def test_fetch_top_n_skips_broken_lap_keeps_others(db_with_link):
    """Битый CSV одного круга не роняет sync: остальные сохраняются."""
    db_path, traces_root = db_with_link
    client = FakeG61Client(
        laps_data=_laps_response(),
        csv_by_id={
            "lap-1": _VALID_CSV,
            # lap-2: нет SessionTime — resample поднимет ValueError.
            "lap-2": "LapDist,Speed\n0,80\n4000,140\n",
            "lap-3": _VALID_CSV,
        },
    )
    conn = db.connect(db_path)
    count = references.fetch_top_n(client, conn, track_id=1, car_id=1, trace_root=traces_root)
    rows = conn.execute("SELECT g61_lap_id FROM community_laps").fetchall()
    conn.close()
    assert count == 2
    assert {r["g61_lap_id"] for r in rows} == {"lap-1", "lap-3"}


def test_fetch_top_n_following_disabled_returns_zero(db_with_link, monkeypatch):
    """garage61_following=False и teams пусты — источников кругов нет."""
    db_path, traces_root = db_with_link
    # Переподключаемся к settings, которые видят изменённое значение.
    app_settings.save(app_settings.AppSettings(garage61_following=False))
    conn = db.connect(db_path)
    assert references.fetch_top_n(_client(), conn, track_id=1, car_id=1,
                                  trace_root=traces_root) == 0
    conn.close()
