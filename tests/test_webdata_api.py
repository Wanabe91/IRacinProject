"""Шлюз и ручки аутентификации на TestClient (сеть не нужна)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import build_ibt, synth_session
from iracing_coach import api, db, ingest, settings as app_settings
from iracing_coach.webdata import auth, client as webdata_client, credentials
from fakes import FakeIrClient


@pytest.fixture
def client(tmp_path, monkeypatch, fake_keyring):
    db_path = tmp_path / "iracing.db"
    conn = db.connect(db_path)
    ibt = build_ibt(tmp_path / "synth.ibt", synth_session())
    ingest.import_file(conn, ibt, tmp_path / "laps")
    ingest.analyse(conn)
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    auth.reset()
    tc = TestClient(api.app, follow_redirects=False)
    yield tc
    auth.reset()


def test_protected_api_401_without_credentials(client):
    assert client.get("/api/sessions").status_code == 401


def test_page_redirects_without_credentials(client):
    resp = client.get("/analysis")
    assert resp.status_code == 302
    assert resp.headers["location"] == "/"


def test_open_routes_stay_open(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/auth/status").status_code == 200


def test_login_success_authorises_and_syncs(client, monkeypatch):
    fake = FakeIrClient()
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: fake)
    synced = {}
    monkeypatch.setattr(api, "_background_sync", lambda: synced.setdefault("ran", True))
    resp = client.post("/api/auth/login", json={"email": "me@example.com", "password": "pw"})
    assert resp.status_code == 200 and resp.json()["ok"] is True
    assert credentials.has_credentials() is True
    assert client.get("/api/sessions").status_code == 200  # теперь пускает
    assert synced.get("ran") is True


def test_login_failure_is_401(client, monkeypatch):
    def boom(e, p):
        raise webdata_client.WebDataError("bad login")

    monkeypatch.setattr(auth._client_mod, "authenticate", boom)
    resp = client.post("/api/auth/login", json={"email": "me@example.com", "password": "x"})
    assert resp.status_code == 401
    assert credentials.has_credentials() is False


def test_status_reports_state(client, monkeypatch):
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: FakeIrClient())
    client.post("/api/auth/login", json={"email": "me@example.com", "password": "pw"})
    body = client.get("/api/auth/status").json()
    assert body["authenticated"] is True
    assert body["email"] == "me@example.com"


def test_logout_clears(client, monkeypatch):
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: FakeIrClient())
    client.post("/api/auth/login", json={"email": "me@example.com", "password": "pw"})
    assert client.post("/api/auth/logout").json()["ok"] is True
    assert credentials.has_credentials() is False


def _authorise(client, monkeypatch):
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: FakeIrClient())
    client.post("/api/auth/login", json={"email": "me@example.com", "password": "pw"})


def test_catalog_cars_empty_when_unsynced(client, monkeypatch):
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: FakeIrClient())
    monkeypatch.setattr(api, "_background_sync", lambda: None)  # Prevent sync on login
    client.post("/api/auth/login", json={"email": "me@example.com", "password": "pw"})
    resp = client.get("/api/catalog/cars")
    assert resp.status_code == 200 and resp.json() == []


def test_catalog_cars_after_sync(client, monkeypatch):
    _authorise(client, monkeypatch)
    from iracing_coach.webdata import sync
    sync.sync(FakeIrClient(), db_path=db.DEFAULT_DB_PATH)
    cars = client.get("/api/catalog/cars").json()
    assert any(c["name"] == "Mazda MX-5" for c in cars)
    tracks = client.get("/api/catalog/tracks").json()
    assert any(t["name"] == "Okayama" for t in tracks)


def test_lap_detail_carries_track_map_after_sync(client, monkeypatch):
    _authorise(client, monkeypatch)
    from iracing_coach.webdata import sync
    # Привяжем локальную трассу синтетической базы к каталожной вручную для теста.
    conn = db.connect(db.DEFAULT_DB_PATH)
    conn.execute("UPDATE tracks SET ir_name = 'okayama full'")
    conn.commit(); conn.close()
    sync.sync(FakeIrClient(), db_path=db.DEFAULT_DB_PATH)

    lap_id = client.get("/api/sessions").json()[0]["id"]
    laps = client.get(f"/api/sessions/{lap_id}/laps").json()
    detail = client.get(f"/api/laps/{laps[0]['id']}").json()
    assert detail["track_map"] is not None
    assert detail["track_map"]["base"].endswith("/18/")
    assert "turns" in detail["track_map"]["layers"]


def test_manual_sync_endpoint(client, monkeypatch):
    _authorise(client, monkeypatch)
    resp = client.post("/api/auth/sync")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
