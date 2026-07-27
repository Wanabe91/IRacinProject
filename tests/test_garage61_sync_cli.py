"""CLI iracing-coach garage61 sync-refs: коды выхода и наполнение базы."""

from __future__ import annotations

import pytest

from iracing_coach import cli, db, settings as app_settings
from iracing_coach.garage61 import auth as garage61_auth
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
    # Локальная связка с мостом по бандлу (509/170 в ids.json).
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


def _run(db_path, *extra):
    return cli.main(["--db", str(db_path), "garage61", "sync-refs", *extra])


def _fake_client():
    return FakeG61Client(
        laps_data=[
            {"id": "lap-1", "lapTime": 83.2, "driver": {"name": "Carol"},
             "conditions": {}},
        ],
        csv_by_id={"lap-1": _VALID_CSV},
    )


def test_sync_refs_without_credentials_errors(isolated):
    assert _run(isolated, "--all") == 2


def test_sync_refs_offline_is_nonzero(isolated, monkeypatch):
    monkeypatch.setattr(garage61_auth, "has_credentials", lambda: True)
    monkeypatch.setattr(garage61_auth, "client", lambda: None)
    assert _run(isolated, "--all") == 1


def test_sync_refs_with_client_succeeds(isolated, monkeypatch):
    monkeypatch.setattr(garage61_auth, "has_credentials", lambda: True)
    monkeypatch.setattr(garage61_auth, "client", lambda: _fake_client())
    assert _run(isolated, "--all") == 0
    conn = db.connect(isolated, ensure_schema=False)
    assert conn.execute("SELECT COUNT(*) FROM community_laps").fetchone()[0] == 1
    ref = conn.execute(
        "SELECT lap_time FROM refs WHERE kind = 'community'"
    ).fetchone()
    assert ref is not None and ref["lap_time"] == pytest.approx(83.2)
    conn.close()


def test_sync_refs_single_pair(isolated, monkeypatch):
    monkeypatch.setattr(garage61_auth, "has_credentials", lambda: True)
    monkeypatch.setattr(garage61_auth, "client", lambda: _fake_client())
    assert _run(isolated, "--track", "1", "--car", "1") == 0
    conn = db.connect(isolated, ensure_schema=False)
    assert conn.execute("SELECT COUNT(*) FROM community_laps").fetchone()[0] == 1
    conn.close()


def test_sync_refs_needs_pair_or_all(isolated, monkeypatch):
    """Ни --all, ни --track/--car — инструкция и код 2."""
    monkeypatch.setattr(garage61_auth, "has_credentials", lambda: True)
    monkeypatch.setattr(garage61_auth, "client", lambda: _fake_client())
    assert _run(isolated) == 2
