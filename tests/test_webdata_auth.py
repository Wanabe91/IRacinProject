"""Состояние входа процесса: OAuth login, refresh по истечении, сброс на invalid_grant."""

from __future__ import annotations

import pytest

from iracing_coach import settings as app_settings
from iracing_coach.webdata import auth, credentials, oauth
from fakes import FakeIrClient


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    # Управляемое «время»: стартуем с 1000, тесты двигают вручную.
    clock = {"t": 1000.0}
    monkeypatch.setattr(auth, "_monotonic", lambda: clock["t"])
    monkeypatch.setattr(auth._client_mod, "build_client", lambda at: FakeIrClient(cust_id=7))
    auth.reset()
    yield clock
    auth.reset()


def test_login_persists_refresh_and_caches(isolated, monkeypatch):
    monkeypatch.setattr(auth._oauth, "password_grant",
                        lambda e, p, ci, cs: oauth.TokenResponse("AT", 600, "RT", 604800))
    auth.login("me@example.com", "pw", "cid", "sec")
    assert credentials.load().refresh_token == "RT"
    assert auth.has_credentials() is True
    assert auth.member_custid() == 7
    # Второй client() — из памяти, без нового grant.
    monkeypatch.setattr(auth._oauth, "refresh_grant",
                        lambda *a: pytest.fail("не должен обновлять свежий токен"))
    assert auth.client() is not None


def test_failed_login_stores_nothing(isolated, monkeypatch):
    def boom(e, p, ci, cs):
        raise oauth.WebDataError("bad login")

    monkeypatch.setattr(auth._oauth, "password_grant", boom)
    with pytest.raises(oauth.WebDataError):
        auth.login("me@example.com", "wrong", "cid", "sec")
    assert credentials.has_credentials() is False


def test_client_refreshes_after_expiry_and_rotates(isolated, monkeypatch):
    credentials.set_login("me@example.com", "cid", "sec", "RT1")
    calls = {"n": 0}

    def refresh(rt, ci, cs):
        calls["n"] += 1
        assert rt == f"RT{calls['n']}"          # шлём текущий refresh
        return oauth.TokenResponse("AT", 600, f"RT{calls['n'] + 1}", 604800)

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)

    assert auth.client() is not None            # первый вызов — refresh #1
    assert credentials.load().refresh_token == "RT2"   # ротация сохранена
    isolated["t"] += 600                        # токен истёк
    assert auth.client() is not None            # refresh #2, шлёт RT2
    assert calls["n"] == 2
    assert credentials.load().refresh_token == "RT3"


def test_client_clears_tokens_on_invalid_grant(isolated, monkeypatch):
    credentials.set_login("me@example.com", "cid", "sec", "RT1")

    def refresh(rt, ci, cs):
        raise oauth.InvalidGrantError("dead refresh")

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)
    assert auth.client() is None
    # Refresh стёрт -> шлюз уведёт на вход; client_id/secret сохранены.
    assert credentials.has_credentials() is False
    assert app_settings.load().iracing_client_id == "cid"


def test_client_degrades_to_none_on_network_error(isolated, monkeypatch):
    credentials.set_login("me@example.com", "cid", "sec", "RT1")

    def refresh(rt, ci, cs):
        raise oauth.WebDataError("network down")

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)
    assert auth.client() is None
    # Сеть — не повод стирать учётку.
    assert credentials.has_credentials() is True


def test_client_none_without_credentials(isolated):
    assert auth.client() is None


def test_logout_clears_everything(isolated, monkeypatch):
    monkeypatch.setattr(auth._oauth, "password_grant",
                        lambda e, p, ci, cs: oauth.TokenResponse("AT", 600, "RT", 604800))
    auth.login("me@example.com", "pw", "cid", "sec")
    auth.logout()
    assert auth.has_credentials() is False
    assert auth.online() is False
