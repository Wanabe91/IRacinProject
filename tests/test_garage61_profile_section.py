"""profile.garage61_section + build + /api/profile: секция garage61 в ответе."""

from __future__ import annotations

import json

from conftest import build_ibt, synth_session
from iracing_coach import api, db, ingest, profile


def _imported(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    ibt = build_ibt(tmp_path / "synth.ibt", synth_session())
    ingest.import_file(conn, ibt, tmp_path / "laps")
    ingest.analyse(conn)
    return conn


def test_garage61_section_none_when_no_snapshot(tmp_path):
    conn = db.connect(tmp_path / "p.db")
    assert profile.garage61_section(conn) is None
    conn.close()


def test_garage61_section_returns_snapshot(tmp_path):
    conn = db.connect(tmp_path / "p.db")
    payload = {"drivingStatistics": [{"laps": 42}], "fetched_at": "2026-07-27T00:00:00+00:00"}
    conn.execute(
        "INSERT INTO garage61_profile (id, snapshot, fetched_at) VALUES (1, ?, '2026-07-27')",
        (json.dumps(payload),),
    )
    conn.commit()
    section = profile.garage61_section(conn)
    assert section == payload
    conn.close()


def test_garage61_section_broken_json_is_none(tmp_path):
    conn = db.connect(tmp_path / "p.db")
    conn.execute(
        "INSERT INTO garage61_profile (id, snapshot) VALUES (1, 'not-json')"
    )
    conn.commit()
    assert profile.garage61_section(conn) is None
    conn.close()


def test_build_includes_garage61_key(tmp_path):
    conn = _imported(tmp_path)
    result = profile.build(conn)
    assert "garage61" in result
    assert result["garage61"] is None  # sync не запускали


def test_build_includes_garage61_when_present(tmp_path):
    conn = _imported(tmp_path)
    payload = {"drivingStatistics": [{"laps": 10}]}
    conn.execute(
        "INSERT INTO garage61_profile (id, snapshot) VALUES (1, ?)",
        (json.dumps(payload),),
    )
    conn.commit()
    result = profile.build(conn)
    assert result["garage61"] == payload


def test_profile_endpoint_has_garage61_section(tmp_path, monkeypatch):
    conn = _imported(tmp_path)
    conn.execute(
        "INSERT INTO garage61_profile (id, snapshot) VALUES (1, ?)",
        (json.dumps({"drivingStatistics": [{"laps": 5}]}),),
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "test.db")
    data = api.get_profile()
    assert data["garage61"] is not None
    assert data["garage61"]["drivingStatistics"][0]["laps"] == 5


def test_profile_endpoint_garage61_none_when_absent(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    conn = _imported(tmp_path)
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    data = api.get_profile()
    assert data["garage61"] is None
