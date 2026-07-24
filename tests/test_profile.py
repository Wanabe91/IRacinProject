"""Профиль пилота: идентичность из .ibt, фавориты, лучшие круги, скилл-оси."""

from __future__ import annotations

import json
import re

import pytest

from conftest import build_ibt, synth_session
from iracing_coach import api, db, ingest, profile
from iracing_coach.session_info import parse as parse_session_info
from conftest import SAMPLE_SESSION_INFO


# -- разбор идентичности -----------------------------------------------------


def test_session_info_extracts_player_identity():
    info = parse_session_info(SAMPLE_SESSION_INFO)
    assert info.driver_name == 'Test: Driver "quoted"'
    assert info.driver_custid == 812934
    assert info.irating == 3420
    assert info.license == "A 3.15"


def test_identity_absent_is_empty():
    info = parse_session_info("---\nDriverInfo:\n DriverCarIdx: 0\n...\n")
    assert info.driver_name == "" and info.irating == 0 and info.driver_custid == 0


# -- профиль на импортированной базе -----------------------------------------


@pytest.fixture
def imported(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    ibt = build_ibt(tmp_path / "synth.ibt", synth_session())
    ingest.import_file(conn, ibt, tmp_path / "laps")
    ingest.analyse(conn)
    return conn


def test_import_stores_identity(imported):
    row = imported.execute(
        "SELECT driver_name, driver_custid, irating, license FROM sessions"
    ).fetchone()
    assert row["driver_name"] == 'Test: Driver "quoted"'
    assert row["irating"] == 3420
    assert row["license"] == "A 3.15"


def test_driver_identity_picks_latest(imported):
    ident = profile.driver_identity(imported)
    assert ident["name"] == 'Test: Driver "quoted"'
    assert ident["custid"] == 812934
    assert ident["irating"] == 3420


def test_favorites_from_laps(imported):
    fav = profile.favorites(imported)
    assert fav["track"]["name"] == "Test Circuit"
    assert fav["car"]["name"] == "Test Car GT3"
    assert fav["track"]["laps"] >= 1
    assert 0 <= fav["car"]["stint_pct"] <= 100


def test_best_laps_are_formatted(imported):
    laps = profile.best_laps(imported)
    assert len(laps) == 1  # одна связка трасса+машина в синтетике
    best = laps[0]
    assert best["rank"] == 1
    assert best["track"] == "Test Circuit"
    assert re.fullmatch(r"\d+:\d\d\.\d{3}", best["time"])  # M:SS.mmm


def test_skills_only_measurable_axes(imported):
    names = {s["name"] for s in profile.skills(imported)}
    # Consistency выводится из времён кругов и должна быть.
    assert "Consistency" in names
    # Racecraft и Qualifying не считаются офлайн — их не должно быть.
    assert "Racecraft" not in names and "Qualifying" not in names
    # В синтетике нет каналов шин, поэтому оси работы с шинами тоже нет.
    assert "Tyre Mgmt" not in names
    for skill in profile.skills(imported):
        assert 0 <= skill["value"] <= 100


def test_profile_endpoint(imported, tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "test.db")
    data = api.get_profile()
    assert data["driver"]["irating"] == 3420
    assert data["favorites"]["track"]["name"] == "Test Circuit"
    assert data["best_laps"][0]["rank"] == 1


def test_profile_empty_database(tmp_path, monkeypatch):
    db.connect(tmp_path / "empty.db").close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "empty.db")
    data = api.get_profile()
    assert data["driver"]["name"] == ""
    assert data["favorites"]["track"] is None
    assert data["best_laps"] == []
    assert data["skills"] == []


def test_build_includes_career_when_snapshot_present(tmp_path):
    from iracing_coach import db, profile
    conn = db.connect(tmp_path / "p.db")
    conn.execute(
        "INSERT INTO member_profile (custid, snapshot) VALUES (99, ?)",
        (json.dumps({"career": {"stats": [{"category": "Road", "starts": 10}]},
                     "irating_trend": {"data": [{"when": "2026-07", "value": 3400}]}}),),
    )
    conn.commit()
    result = profile.build(conn)
    assert result["career"] is not None
    assert result["career"]["irating_trend"]["data"][0]["value"] == 3400
    conn.close()


def test_build_career_is_none_without_snapshot(tmp_path):
    from iracing_coach import db, profile
    conn = db.connect(tmp_path / "p.db")
    assert profile.build(conn)["career"] is None
    conn.close()
