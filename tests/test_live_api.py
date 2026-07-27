"""Ручки /api/live/*: SSE-поток телеметрии и статус, на ReplaySource без сима."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from iracing_coach import api
from iracing_coach.realtime import source
from iracing_coach.realtime.engine import Engine


def _install_replay(race_ibt):
    """Подменить живой движок на реплей: тест идёт без сима."""
    api.reset_live_engine()
    api._live = Engine(source.ReplaySource(race_ibt, interval_s=0.0), telemetry_hz=10.0)
    return api._live


def _sse_frames(text: str) -> list[dict]:
    return [
        json.loads(line[5:].strip())
        for line in text.splitlines()
        if line.startswith("data:")
    ]


def test_live_stream_delivers_telemetry_and_finishes(race_ibt):
    _install_replay(race_ibt)
    client = TestClient(api.app)
    with client.stream("GET", "/api/live/stream") as r:
        assert r.status_code == 200
        body = "".join(chunk for chunk in r.iter_text())
    frames = _sse_frames(body)
    assert any(f["type"] == "telemetry" for f in frames)
    assert frames[-1]["type"] == "status" and frames[-1]["phase"] == "finished"
    api.reset_live_engine()


def test_live_status_reports_connection(race_ibt):
    _install_replay(race_ibt)
    client = TestClient(api.app)
    r = client.get("/api/live/status")
    assert r.status_code == 200
    body = r.json()
    assert body["connected"] is True
    assert "phase" in body and "active" in body
    api.reset_live_engine()


def test_live_page_served():
    client = TestClient(api.app)
    r = client.get("/live")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]


def test_live_engine_gets_reference_provider(tmp_path, monkeypatch):
    """Живой движок обязан уметь грузить эталон — иначе слот дельты навсегда
    останется пустым, и это будет выглядеть как баг фронта."""
    from iracing_coach import db
    from iracing_coach.realtime.reference import SqliteReferences

    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "live.db")
    db.connect(tmp_path / "live.db").close()          # свежая база актуальной версии
    api.reset_live_engine()
    eng = api._get_live_engine()
    assert isinstance(eng.references, SqliteReferences)
    api.reset_live_engine()


def test_live_engine_survives_unusable_schema(tmp_path, monkeypatch):
    """Непригодная схема — это «нет эталона», а не мёртвая живая страница:
    поток телеметрии от базы не зависит."""
    from iracing_coach import db
    from iracing_coach.realtime.reference import NullReferences

    stale = tmp_path / "stale.db"
    conn = db.connect(stale)
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION - 1}")
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", stale)
    api.reset_live_engine()
    eng = api._get_live_engine()
    assert isinstance(eng.references, NullReferences)
    api.reset_live_engine()
