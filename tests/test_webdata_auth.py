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


def test_network_error_never_calls_clear_tokens(isolated, monkeypatch):
    """Регрессия: сетевой сбой не должен трогать хранилище учётки вовсе.

    Refresh-токен — дефицитный ресурс (новую OAuth-пару не получить), поэтому
    контракт закрепляем не только по состоянию (`has_credentials`), но и прямой
    проверкой, что `clear_tokens()` не вызывается на `WebDataError`.
    """
    credentials.set_login("me@example.com", "cid", "sec", "RT1")
    calls = {"n": 0}
    monkeypatch.setattr(credentials, "clear_tokens",
                        lambda: calls.__setitem__("n", calls["n"] + 1))

    def refresh(rt, ci, cs):
        raise oauth.WebDataError("network down")

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)
    assert auth.client() is None
    assert calls["n"] == 0


def test_invalid_grant_calls_clear_tokens_exactly_once(isolated, monkeypatch):
    """Регрессия: `invalid_grant` обязан стереть refresh ровно через `clear_tokens()`."""
    credentials.set_login("me@example.com", "cid", "sec", "RT1")
    calls = {"n": 0}
    monkeypatch.setattr(credentials, "clear_tokens",
                        lambda: calls.__setitem__("n", calls["n"] + 1))

    def refresh(rt, ci, cs):
        raise oauth.InvalidGrantError("dead refresh")

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)
    assert auth.client() is None
    assert calls["n"] == 1


def test_client_stores_refresh_expiry_on_rotation(isolated, monkeypatch):
    import datetime as dt

    credentials.set_login("me@example.com", "cid", "sec", "RT1")
    fixed_now = dt.datetime(2026, 7, 24, 12, 0, 0, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(auth, "_utcnow", lambda: fixed_now)
    monkeypatch.setattr(auth._oauth, "refresh_grant",
                        lambda rt, ci, cs: oauth.TokenResponse("AT", 600, "RT2", 604800))

    assert auth.client() is not None
    expected = (fixed_now + dt.timedelta(seconds=604800)).isoformat()
    assert app_settings.load().iracing_refresh_expires_at == expected


def test_client_leaves_expiry_untouched_when_absent(isolated, monkeypatch):
    credentials.set_login("me@example.com", "cid", "sec", "RT1")
    monkeypatch.setattr(auth._oauth, "refresh_grant",
                        lambda rt, ci, cs: oauth.TokenResponse("AT", 600, "RT2", None))

    assert auth.client() is not None
    assert app_settings.load().iracing_refresh_expires_at == ""


def test_client_no_refresh_token_does_not_store_expiry(isolated, monkeypatch):
    """Регрессия: без нового refresh-токена срок жизни писать нельзя.

    Если `refresh_token` в ответе отсутствует (`None`), старый refresh-токен
    остаётся в силе — но `refresh_token_expires_in` из ЭТОГО ответа относится
    к токену, которого мы не сохранили. Запись такого срока перетёрла бы
    (или создала задним числом) дедлайн для чужого/несуществующего токена.
    """
    credentials.set_login("me@example.com", "cid", "sec", "RT1")
    monkeypatch.setattr(auth._oauth, "refresh_grant",
                        lambda rt, ci, cs: oauth.TokenResponse("AT", 600, None, 604800))

    assert auth.client() is not None
    assert credentials.load().refresh_token == "RT1"  # старый токен не тронут
    assert app_settings.load().iracing_refresh_expires_at == ""


def test_login_stores_refresh_expiry(isolated, monkeypatch):
    import datetime as dt

    fixed_now = dt.datetime(2026, 7, 24, 12, 0, 0, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(auth, "_utcnow", lambda: fixed_now)
    monkeypatch.setattr(auth._oauth, "password_grant",
                        lambda e, p, ci, cs: oauth.TokenResponse("AT", 600, "RT", 604800))

    auth.login("me@example.com", "pw", "cid", "sec")
    expected = (fixed_now + dt.timedelta(seconds=604800)).isoformat()
    assert app_settings.load().iracing_refresh_expires_at == expected


def test_client_none_without_credentials(isolated):
    assert auth.client() is None


def test_logout_clears_everything(isolated, monkeypatch):
    monkeypatch.setattr(auth._oauth, "password_grant",
                        lambda e, p, ci, cs: oauth.TokenResponse("AT", 600, "RT", 604800))
    auth.login("me@example.com", "pw", "cid", "sec")
    auth.logout()
    assert auth.has_credentials() is False
    assert auth.online() is False
