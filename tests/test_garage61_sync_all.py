"""garage61.sync.sync_all — фасад профиль + эталоны + сетапы; CLI sync-all."""

from __future__ import annotations

import json

import pytest
import requests

from iracing_coach import cli, db, settings as app_settings
from iracing_coach.garage61 import auth as garage61_auth, sync as g61_sync
from fakes import FakeG61Client


_VALID_CSV = (
    "LapDist,SessionTime,Speed\n"
    + "\n".join(
        f"{i / 199 * 4000:.2f},{i / 199 * 90:.3f},{80 + 60 * i / 199:.2f}"
        for i in range(200)
    )
    + "\n"
)


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    db_path = tmp_path / "iracing.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    conn = db.connect(db_path)
    conn.execute(
        "INSERT INTO tracks (id, ir_name, display_name, length_m, ir_track_id)"
        " VALUES (1, 'summitspeedway', 'Summit Point', 4000.0, 509)"
    )
    conn.execute(
        "INSERT INTO cars (id, ir_path, screen_name, ir_car_id)"
        " VALUES (1, 'fordgt2017', 'Ford GT 2017', 170)"
    )
    conn.execute(
        "INSERT INTO sessions (id, ibt_path, file_hash, track_id, car_id)"
        " VALUES (1, 'fake.ibt', 'hash-1', 1, 1)"
    )
    conn.commit()
    conn.close()
    garage61_auth.reset()
    yield db_path
    garage61_auth.reset()


def _client() -> FakeG61Client:
    return FakeG61Client(
        stats_data=[{"platform": "iracing", "cars": 1, "laps": 7}],
        laps_data=[
            {
                "id": "lap-1", "lapTime": 83.2, "driver": {"name": "Carol"},
                "conditions": {"trackTemp": 24.0},
                "setup": [{"path": "Chassis.LeftFront.Camber",
                           "raw": "-3.5 deg", "value": -3.5, "unit": "deg"}],
            },
        ],
        csv_by_id={"lap-1": _VALID_CSV},
    )


# -- sync_all фасад ---------------------------------------------------------


def test_sync_all_writes_profile_refs_and_setups(isolated):
    db_path = isolated
    conn = db.connect(db_path)
    result = g61_sync.sync_all(_client(), conn)
    conn.commit()
    conn.close()

    assert result.profile is True
    assert result.references == 1  # один community-круг
    assert result.setups == 1      # один community-сетап
    assert result.pairs == 1

    conn = db.connect(db_path, ensure_schema=False)
    # Профиль — синглтон id=1, JSON снимок.
    prof = conn.execute("SELECT snapshot FROM garage61_profile WHERE id = 1").fetchone()
    assert prof is not None
    payload = json.loads(prof["snapshot"])
    assert payload["drivingStatistics"][0]["laps"] == 7

    # community_laps и refs.
    assert conn.execute("SELECT COUNT(*) FROM community_laps").fetchone()[0] == 1
    assert conn.execute(
        "SELECT COUNT(*) FROM refs WHERE kind = 'community'"
    ).fetchone()[0] == 1

    # community_setups.
    rows = conn.execute("SELECT g61_lap_id FROM community_setups").fetchall()
    assert [r["g61_lap_id"] for r in rows] == ["lap-1"]
    conn.close()


def test_sync_all_soft_degradation_on_profile_failure(isolated):
    """Если me_statistics падает, sync продолжается: профиль False, круги/сетапы есть."""
    db_path = isolated
    client = _client()
    client.raise_on_stats = requests.HTTPError("500")
    conn = db.connect(db_path)
    result = g61_sync.sync_all(client, conn)
    conn.close()

    assert result.profile is False
    assert result.references == 1
    assert result.setups == 1


def test_sync_all_single_pair_filter(isolated):
    """only_track_id + only_car_id ограничивают перебор одной связкой."""
    db_path = isolated
    conn = db.connect(db_path)
    result = g61_sync.sync_all(_client(), conn, only_track_id=1, only_car_id=1)
    conn.close()
    assert result.pairs == 1


def test_sync_all_one_filter_only_warns_and_uses_all(isolated):
    """Один из only_ без другого — считается ошибкой, перебираем все связки."""
    db_path = isolated
    conn = db.connect(db_path)
    result = g61_sync.sync_all(_client(), conn, only_track_id=1)
    conn.close()
    assert result.pairs == 1  # в БД всё равно одна связка


# -- CLI sync-all -----------------------------------------------------------


def _run(db_path, *extra):
    return cli.main(["--db", str(db_path), "garage61", "sync-all", *extra])


def test_cli_sync_all_without_credentials_errors(isolated):
    assert _run(isolated) == 2


def test_cli_sync_all_offline_is_nonzero(isolated, monkeypatch):
    monkeypatch.setattr(garage61_auth, "has_credentials", lambda: True)
    monkeypatch.setattr(garage61_auth, "client", lambda: None)
    assert _run(isolated) == 1


def test_cli_sync_all_succeeds(isolated, monkeypatch):
    monkeypatch.setattr(garage61_auth, "has_credentials", lambda: True)
    monkeypatch.setattr(garage61_auth, "client", lambda: _client())
    assert _run(isolated) == 0
    conn = db.connect(isolated, ensure_schema=False)
    assert conn.execute("SELECT COUNT(*) FROM community_laps").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM community_setups").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM garage61_profile").fetchone()[0] == 1
    conn.close()


def test_cli_sync_all_single_pair(isolated, monkeypatch):
    monkeypatch.setattr(garage61_auth, "has_credentials", lambda: True)
    monkeypatch.setattr(garage61_auth, "client", lambda: _client())
    assert _run(isolated, "--track", "1", "--car", "1") == 0
