"""sync наполняет catalog_* и member_profile, проставляет связки, ставит last_sync."""

from __future__ import annotations

import json

import pytest

from iracing_coach import db, settings as app_settings
from iracing_coach.webdata import sync
from fakes import FakeIrClient


@pytest.fixture
def paths(tmp_path, monkeypatch):
    db_path = tmp_path / "iracing.db"
    settings_path = tmp_path / "settings.json"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", settings_path)
    # Локальная машина/трасса, чтобы было что сопоставлять.
    conn = db.connect(db_path)
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (1, 'rt2000', 'RT2000')")
    conn.execute("INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'okayama full', 'Okayama')")
    conn.commit()
    conn.close()
    return db_path, settings_path


def test_sync_fills_catalogs_and_matches(paths):
    db_path, _ = paths
    result = sync.sync(FakeIrClient(cust_id=99), db_path=db_path)
    assert result.cars == 2 and result.tracks == 1
    assert result.matched_cars == 1 and result.matched_tracks == 1
    assert result.profile is True

    conn = db.connect(db_path, ensure_schema=False)
    assert conn.execute("SELECT COUNT(*) FROM catalog_cars").fetchone()[0] == 2
    assert conn.execute("SELECT ir_track_id FROM tracks WHERE id = 1").fetchone()[0] == 18
    row = conn.execute("SELECT map_base, map_layers FROM catalog_tracks WHERE ir_track_id = 18").fetchone()
    assert row["map_base"].endswith("/18/")
    assert json.loads(row["map_layers"])["turns"] == "turns.svg"
    snap = conn.execute("SELECT snapshot FROM member_profile WHERE custid = 99").fetchone()["snapshot"]
    conn.close()
    payload = json.loads(snap)
    assert "career" in payload and "irating_trend" in payload


def test_sync_replaces_previous_catalog(paths):
    db_path, _ = paths
    sync.sync(FakeIrClient(), db_path=db_path)
    sync.sync(FakeIrClient(), db_path=db_path)  # второй прогон не удваивает
    conn = db.connect(db_path, ensure_schema=False)
    assert conn.execute("SELECT COUNT(*) FROM catalog_cars").fetchone()[0] == 2
    conn.close()


def test_sync_stamps_last_sync(paths):
    db_path, settings_path = paths
    sync.sync(FakeIrClient(), db_path=db_path, settings_path=settings_path)
    assert app_settings.load(settings_path).last_sync != ""
