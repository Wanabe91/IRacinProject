"""Состояние входа процесса: мягкий шлюз, тихий вход, logout."""

from __future__ import annotations

import pytest

from iracing_coach import settings as app_settings
from iracing_coach.webdata import auth, client, credentials
from fakes import FakeIrClient


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    auth.reset()
    yield
    auth.reset()


def test_login_saves_credentials_and_caches(isolated, monkeypatch):
    fake = FakeIrClient(cust_id=99)
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: fake)
    auth.login("me@example.com", "pw")
    assert credentials.has_credentials() is True
    assert auth.member_custid() == 99
    assert auth.client() is fake  # из памяти, второй раз не логинится


def test_failed_login_does_not_save(isolated, monkeypatch):
    def boom(e, p):
        raise client.WebDataError("bad login")

    monkeypatch.setattr(auth._client_mod, "authenticate", boom)
    with pytest.raises(client.WebDataError):
        auth.login("me@example.com", "wrong")
    assert credentials.has_credentials() is False


def test_client_silently_logs_in_from_saved_credentials(isolated, monkeypatch):
    credentials.set_credentials("me@example.com", "pw")
    fake = FakeIrClient()
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: fake)
    assert auth.client() is fake


def test_client_returns_none_when_offline(isolated, monkeypatch):
    credentials.set_credentials("me@example.com", "pw")

    def boom(e, p):
        raise client.WebDataError("no network")

    monkeypatch.setattr(auth._client_mod, "authenticate", boom)
    assert auth.client() is None  # деградирует, не бросает


def test_client_none_without_credentials(isolated):
    assert auth.client() is None
    assert auth.member_custid() is None


def test_logout_clears_everything(isolated, monkeypatch):
    fake = FakeIrClient()
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: fake)
    auth.login("me@example.com", "pw")
    auth.logout()
    assert credentials.has_credentials() is False
    assert auth.client() is None
    assert auth.member_custid() is None
