"""fetch_setups: скачивание community-сетапов, идемпотентность, мягкая деградация."""

from __future__ import annotations

import json

import pytest
import requests

from iracing_coach import db, settings as app_settings
from iracing_coach.garage61 import setups
from fakes import FakeG61Client


def _laps_with_setup() -> list[dict]:
    """Три круга с сетапом в разных формах: list, dict-by-path, dict-with-value-only."""
    return [
        {
            "id": "lap-1", "lapTime": 90.0,
            "driver": {"name": "Alice Fast"},
            "conditions": {"trackTemp": 24.0, "trackWetness": 0, "airTemp": 18.0},
            "setup": [
                {"path": "Chassis.LeftFront.Camber", "raw": "-3.5 deg", "value": -3.5, "unit": "deg"},
                {"path": "Tires.LF.Pressure", "raw": "137 kPa", "value": 137.0, "unit": "kPa"},
            ],
        },
        {
            "id": "lap-2", "lapTime": 85.5,
            "driver": {"name": "Bob Faster"},
            "conditions": {"trackTemp": 30.0},
            "setup": {
                "Chassis.LeftFront.Camber": {"raw": "-4.0 deg", "value": -4.0, "unit": "deg"},
            },
        },
        {
            "id": "lap-3", "lapTime": 83.2,
            "driver": {"name": "Carol Fastest"},
            "conditions": {},
            "setup": {"Front.ArbSize": "Medium"},
        },
    ]


@pytest.fixture
def db_with_link(tmp_path, monkeypatch):
    db_path = tmp_path / "setups.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    conn = db.connect(db_path)
    # 509/170 — присутствуют в бандле ids.json (как в test_garage61_references).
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
    return db_path


def _client() -> FakeG61Client:
    return FakeG61Client(laps_data=_laps_with_setup())


# -- успех ------------------------------------------------------------------


def test_fetch_setups_stores_each_lap_with_setup(db_with_link):
    conn = db.connect(db_with_link)
    count = setups.fetch_setups(_client(), conn, track_id=1, car_id=1)
    assert count == 3

    rows = conn.execute(
        "SELECT g61_lap_id, driver_name, lap_time, setup_json, conditions"
        " FROM community_setups ORDER BY lap_time"
    ).fetchall()
    assert [r["g61_lap_id"] for r in rows] == ["lap-3", "lap-2", "lap-1"]
    assert rows[2]["driver_name"] == "Alice Fast"
    assert rows[2]["lap_time"] == pytest.approx(90.0)

    # Форма list → приведён к плоскому dict по path.
    alice_setup = json.loads(rows[2]["setup_json"])
    assert "Chassis.LeftFront.Camber" in alice_setup
    assert alice_setup["Chassis.LeftFront.Camber"]["raw"] == "-3.5 deg"

    # Форма dict-by-path — сохранена как есть (с raw/value/unit).
    bob_setup = json.loads(rows[1]["setup_json"])
    assert bob_setup["Chassis.LeftFront.Camber"]["value"] == -4.0

    # Форма dict-with-value-only — value без метаданных, raw совпадает со значением.
    carol_setup = json.loads(rows[0]["setup_json"])
    assert carol_setup["Front.ArbSize"]["raw"] == "Medium"
    assert carol_setup["Front.ArbSize"]["value"] is None  # «Medium» не парсится как float

    # conditions — JSON температуры/влаги; у lap-2 нет airTemp (его и не пишем).
    bob_conds = json.loads(rows[1]["conditions"])
    assert bob_conds["track_temp"] == 30.0
    assert "air_temp" not in bob_conds
    conn.close()


def test_fetch_setups_calls_with_setup_required(db_with_link):
    """SDK-имя параметра — setup_required (маппится в HTTP seeSetup)."""
    conn = db.connect(db_with_link)
    client = _client()
    setups.fetch_setups(client, conn, track_id=1, car_id=1)
    conn.close()
    laps_call = [c for c in client.calls if c == "laps"]
    assert len(laps_call) == 1


# -- идемпотентность --------------------------------------------------------


def test_fetch_setups_is_idempotent(db_with_link):
    conn = db.connect(db_with_link)
    setups.fetch_setups(_client(), conn, track_id=1, car_id=1)
    setups.fetch_setups(_client(), conn, track_id=1, car_id=1)
    count = conn.execute("SELECT COUNT(*) FROM community_setups").fetchone()[0]
    conn.close()
    assert count == 3  # UNIQUE (track_id, car_id, g61_lap_id) + INSERT OR REPLACE


# -- мягкая деградация ------------------------------------------------------


def test_fetch_setups_http_error_returns_zero(db_with_link):
    db_path = db_with_link
    conn = db.connect(db_path)
    client = FakeG61Client(raise_on_laps=requests.HTTPError("403 Forbidden"))
    assert setups.fetch_setups(client, conn, track_id=1, car_id=1) == 0
    assert conn.execute("SELECT COUNT(*) FROM community_setups").fetchone()[0] == 0
    conn.close()


def test_fetch_setups_empty_laps_returns_zero(db_with_link):
    conn = db.connect(db_with_link)
    client = FakeG61Client(laps_data=[])
    assert setups.fetch_setups(client, conn, track_id=1, car_id=1) == 0
    conn.close()


def test_fetch_setups_no_id_bridge_returns_zero(db_with_link):
    conn = db.connect(db_with_link)
    conn.execute("UPDATE cars SET ir_car_id = 0 WHERE id = 1")
    conn.execute("UPDATE tracks SET ir_track_id = 0 WHERE id = 1")
    conn.commit()
    client = FakeG61Client(cars_data=[], tracks_data=[])
    assert setups.fetch_setups(client, conn, track_id=1, car_id=1) == 0
    assert conn.execute("SELECT COUNT(*) FROM community_setups").fetchone()[0] == 0
    conn.close()


def test_fetch_setups_following_disabled_returns_zero(db_with_link):
    app_settings.save(app_settings.AppSettings(garage61_following=False))
    conn = db.connect(db_with_link)
    assert setups.fetch_setups(_client(), conn, track_id=1, car_id=1) == 0
    conn.close()


def test_fetch_setups_skips_lap_without_id(db_with_link):
    """Круг без id не роняет sync: игнорируем, остальные пишем."""
    conn = db.connect(db_with_link)
    data = _laps_with_setup()
    data[1] = {"lapTime": 85.0, "setup": {}}  # нет id
    client = FakeG61Client(laps_data=data)
    count = setups.fetch_setups(client, conn, track_id=1, car_id=1)
    rows = conn.execute("SELECT g61_lap_id FROM community_setups").fetchall()
    conn.close()
    assert count == 2
    assert {r["g61_lap_id"] for r in rows} == {"lap-1", "lap-3"}
