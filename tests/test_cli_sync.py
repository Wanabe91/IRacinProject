"""CLI iracing-coach sync: коды выхода и наполнение кэша."""

from __future__ import annotations

import pytest

from iracing_coach import cli, db, settings as app_settings
from iracing_coach.webdata import client, credentials
from fakes import FakeIrClient


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    db_path = tmp_path / "iracing.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    return db_path


def _run(monkeypatch, db_path):
    return cli.main(["--db", str(db_path), "sync"])


def test_sync_without_credentials_errors(isolated, monkeypatch):
    assert _run(monkeypatch, isolated) == 2


def test_sync_with_credentials_succeeds(isolated, monkeypatch):
    credentials.set_credentials("me@example.com", "pw")
    monkeypatch.setattr(cli, "_webdata_authenticate", lambda e, p: FakeIrClient())
    assert _run(monkeypatch, isolated) == 0
    conn = db.connect(isolated, ensure_schema=False)
    assert conn.execute("SELECT COUNT(*) FROM catalog_cars").fetchone()[0] == 2
    conn.close()


def test_sync_network_failure_is_nonzero(isolated, monkeypatch):
    credentials.set_credentials("me@example.com", "pw")

    def boom(e, p):
        raise client.WebDataError("no network")

    monkeypatch.setattr(cli, "_webdata_authenticate", boom)
    assert _run(monkeypatch, isolated) == 1
