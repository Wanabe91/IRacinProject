"""CLI iracing-coach sync: коды выхода и наполнение кэша."""

from __future__ import annotations

import pytest

from iracing_coach import cli, db, settings as app_settings
from iracing_coach.webdata import auth as webdata_auth
from fakes import FakeIrClient


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    db_path = tmp_path / "iracing.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    webdata_auth.reset()
    yield db_path
    webdata_auth.reset()


def _run(db_path):
    return cli.main(["--db", str(db_path), "sync"])


def test_sync_without_credentials_errors(isolated):
    # Нет учётки: client() отдаёт None, has_credentials False → код 2.
    assert _run(isolated) == 2


def test_sync_with_credentials_succeeds(isolated, monkeypatch):
    monkeypatch.setattr(webdata_auth, "client", lambda: FakeIrClient())
    monkeypatch.setattr(webdata_auth, "has_credentials", lambda: True)
    assert _run(isolated) == 0
    conn = db.connect(isolated, ensure_schema=False)
    assert conn.execute("SELECT COUNT(*) FROM catalog_cars").fetchone()[0] == 2
    conn.close()


def test_sync_offline_is_nonzero(isolated, monkeypatch):
    # Учётка есть, но iRacing недоступен: client() None → код 1, кэш не тронут.
    monkeypatch.setattr(webdata_auth, "has_credentials", lambda: True)
    monkeypatch.setattr(webdata_auth, "client", lambda: None)
    assert _run(isolated) == 1
