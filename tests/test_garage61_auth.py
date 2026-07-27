"""Состояние входа процесса Garage61: OAuth exchange, refresh, PKCE-танец.

Зеркало ``tests/test_webdata_auth.py``, но без password_grant (его нет) и с
доп. блоком PKCE: ``begin_authorize``/``complete_authorize`` со state-сверкой и
TTL, плюс ``login_with_code`` (CLI out-of-band).
"""

from __future__ import annotations

import datetime as dt

import pytest

from iracing_coach import settings as app_settings
from iracing_coach.garage61 import auth, credentials, oauth
from fakes import FakeG61Client


def _raise(exc):
    """Вспомогательная функция, чтобы поднимать исключение из mock-лямбды."""
    raise exc


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    # Управляемое «время»: стартуем с 1000, тесты двигают вручную.
    clock = {"t": 1000.0}
    monkeypatch.setattr(auth, "_monotonic", lambda: clock["t"])
    monkeypatch.setattr(auth._client_mod, "build_client",
                        lambda at: FakeG61Client(token=at))
    auth.reset()
    auth._pkce.clear()
    yield clock
    auth.reset()
    auth._pkce.clear()


# -- login() — прямая установка токенов ---------------------------------------


def test_login_installs_tokens_and_caches(isolated):
    auth.login("AT", "RT", 3600, "cid", "sec")
    assert credentials.load().refresh_token == "RT"
    assert auth.has_credentials() is True
    assert auth.online() is True


def test_login_without_refresh_raises(isolated):
    with pytest.raises(oauth.Garage61Error):
        auth.login("AT", "", 3600, "cid", "sec")
    assert auth.has_credentials() is False
    assert auth.online() is False


def test_login_stores_refresh_expiry(isolated, monkeypatch):
    fixed = dt.datetime(2026, 7, 24, 12, 0, 0, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(auth, "_utcnow", lambda: fixed)
    auth.login("AT", "RT", 3600, "cid", "sec", refresh_expires_in=604800)
    expected = (fixed + dt.timedelta(seconds=604800)).isoformat()
    assert app_settings.load().garage61_refresh_expires_at == expected


def test_login_without_refresh_expires_leaves_empty(isolated):
    auth.login("AT", "RT", 3600, "cid", "sec")
    assert app_settings.load().garage61_refresh_expires_at == ""


# -- client() — кэш, refresh, ротация, деградация -----------------------------


def test_client_from_cache_no_refresh(isolated, monkeypatch):
    auth.login("AT", "RT", 3600, "cid", "sec")
    monkeypatch.setattr(auth._oauth, "refresh_grant",
                        lambda *a: pytest.fail("не должен обновлять свежий токен"))
    assert auth.client() is not None


def test_client_none_without_credentials(isolated):
    assert auth.client() is None


def test_client_refreshes_after_expiry_and_rotates(isolated, monkeypatch):
    credentials.set_login("cid", "https://cb", "sec", "RT1")
    calls = {"n": 0}

    def refresh(rt, ci, cs, ru):
        calls["n"] += 1
        assert rt == f"RT{calls['n']}"          # шлём текущий refresh
        assert ru == "https://cb"               # redirect_uri дошёл из учётки
        return oauth.TokenResponse("AT", 3600, f"RT{calls['n'] + 1}", 604800)

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)

    assert auth.client() is not None            # первый вызов — refresh #1
    assert credentials.load().refresh_token == "RT2"   # ротация сохранена
    isolated["t"] += 3600                       # токен истёк
    assert auth.client() is not None            # refresh #2, шлёт RT2
    assert calls["n"] == 2
    assert credentials.load().refresh_token == "RT3"


def test_client_clears_tokens_on_invalid_grant(isolated, monkeypatch):
    credentials.set_login("cid", "https://cb", "sec", "RT1")

    def refresh(*a):
        raise oauth.InvalidGrantError("dead refresh")

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)
    assert auth.client() is None
    # Refresh стёрт -> шлюз уведёт на вход; client_id сохранён.
    assert credentials.has_credentials() is False
    assert app_settings.load().garage61_client_id == "cid"


def test_client_degrades_to_none_on_network_error(isolated, monkeypatch):
    credentials.set_login("cid", "https://cb", "sec", "RT1")

    def refresh(*a):
        raise oauth.Garage61Error("network down")

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)
    assert auth.client() is None
    # Сеть — не повод стирать учётку.
    assert credentials.has_credentials() is True


def test_network_error_never_calls_clear_tokens(isolated, monkeypatch):
    """Регрессия: сетевой сбой не должен трогать хранилище учётки вовсе."""
    credentials.set_login("cid", "https://cb", "sec", "RT1")
    calls = {"n": 0}
    monkeypatch.setattr(credentials, "clear_tokens",
                        lambda: calls.__setitem__("n", calls["n"] + 1))

    def refresh(*a):
        raise oauth.Garage61Error("network down")

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)
    assert auth.client() is None
    assert calls["n"] == 0


def test_invalid_grant_calls_clear_tokens_exactly_once(isolated, monkeypatch):
    """Регрессия: invalid_grant обязан стереть refresh ровно через clear_tokens()."""
    credentials.set_login("cid", "https://cb", "sec", "RT1")
    calls = {"n": 0}
    monkeypatch.setattr(credentials, "clear_tokens",
                        lambda: calls.__setitem__("n", calls["n"] + 1))

    def refresh(*a):
        raise oauth.InvalidGrantError("dead refresh")

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)
    assert auth.client() is None
    assert calls["n"] == 1


def test_client_stores_refresh_expiry_on_rotation(isolated, monkeypatch):
    credentials.set_login("cid", "https://cb", "sec", "RT1")
    fixed = dt.datetime(2026, 7, 24, 12, 0, 0, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(auth, "_utcnow", lambda: fixed)
    monkeypatch.setattr(auth._oauth, "refresh_grant",
                        lambda *a: oauth.TokenResponse("AT", 3600, "RT2", 604800))

    assert auth.client() is not None
    expected = (fixed + dt.timedelta(seconds=604800)).isoformat()
    assert app_settings.load().garage61_refresh_expires_at == expected


def test_client_leaves_expiry_untouched_when_absent(isolated, monkeypatch):
    credentials.set_login("cid", "https://cb", "sec", "RT1")
    monkeypatch.setattr(auth._oauth, "refresh_grant",
                        lambda *a: oauth.TokenResponse("AT", 3600, "RT2", None))

    assert auth.client() is not None
    assert app_settings.load().garage61_refresh_expires_at == ""


def test_client_no_refresh_token_does_not_store_expiry(isolated, monkeypatch):
    """Регрессия: без нового refresh-токена срок жизни писать нельзя."""
    credentials.set_login("cid", "https://cb", "sec", "RT1")
    monkeypatch.setattr(auth._oauth, "refresh_grant",
                        lambda *a: oauth.TokenResponse("AT", 3600, None, 604800))

    assert auth.client() is not None
    assert credentials.load().refresh_token == "RT1"  # старый токен не тронут
    assert app_settings.load().garage61_refresh_expires_at == ""


# -- logout / reset -----------------------------------------------------------


def test_logout_clears_everything(isolated):
    auth.login("AT", "RT", 3600, "cid", "sec")
    auth.logout()
    assert auth.has_credentials() is False
    assert auth.online() is False


def test_reset_clears_process_cache_only(isolated):
    auth.login("AT", "RT", 3600, "cid", "sec")
    auth.reset()
    assert auth.online() is False
    # Хранилище reset не трогает — учётка по-прежнему на месте.
    assert auth.has_credentials() is True


# -- PKCE-танец: begin_authorize / complete_authorize -------------------------


def test_begin_authorize_returns_url_state_and_caches_verifier(isolated):
    started = auth.begin_authorize("cid", "https://cb")
    assert started["expires_in"] == auth._PKCE_TTL_S
    assert started["state"] in auth._pkce
    # URL несёт PKCE-параметры.
    assert "code_challenge_method=S256" in started["authorize_url"]
    assert "client_id=cid" in started["authorize_url"]
    assert f"state={started['state']}" in started["authorize_url"]


def test_begin_authorize_scope_is_in_url(isolated):
    started = auth.begin_authorize("cid", "https://cb", scope="base user_info driving_data")
    # scope кодируется urlencode (пробел -> %20 или +).
    assert "scope=" in started["authorize_url"]


def test_complete_authorize_success(isolated, monkeypatch):
    started = auth.begin_authorize("cid", "https://cb")
    captured = {}

    def fake_exchange(code, verifier, ci, cs, ru):
        captured["code"] = code
        captured["verifier"] = verifier
        return oauth.TokenResponse("AT", 3600, "RT", None)

    # Захватим verifier ДО complete (он удалится из _pkce внутри pop).
    saved_verifier = auth._pkce[started["state"]][0]
    monkeypatch.setattr(auth._oauth, "exchange_code", fake_exchange)

    auth.complete_authorize("THE_CODE", started["state"], "cid", "sec", "https://cb")

    assert captured["code"] == "THE_CODE"
    assert captured["verifier"] == saved_verifier  # тот, что сгенерил begin_authorize
    assert auth.has_credentials() is True
    assert auth.online() is True
    # state одноразовый — вынут из кэша.
    assert started["state"] not in auth._pkce


def test_complete_authorize_unknown_state_raises(isolated, monkeypatch):
    monkeypatch.setattr(auth._oauth, "exchange_code",
                        lambda *a: pytest.fail("не должен доходить до обмена"))
    with pytest.raises(oauth.PkceError):
        auth.complete_authorize("c", "bogus-state", "cid", "sec", "https://cb")
    assert auth.has_credentials() is False


def test_complete_authorize_expired_state_raises(isolated, monkeypatch):
    started = auth.begin_authorize("cid", "https://cb")
    isolated["t"] += auth._PKCE_TTL_S + 1  # просрочили PKCE-сессию
    monkeypatch.setattr(auth._oauth, "exchange_code",
                        lambda *a: pytest.fail("не должен доходить до обмена"))
    with pytest.raises(oauth.PkceError):
        auth.complete_authorize("c", started["state"], "cid", "sec", "https://cb")
    # state вынут из кэша даже при ошибке срока (pop в начале).
    assert started["state"] not in auth._pkce


def test_complete_authorize_invalid_grant_propagates(isolated, monkeypatch):
    started = auth.begin_authorize("cid", "https://cb")

    def exchange(*a):
        raise oauth.InvalidGrantError("bad code")

    monkeypatch.setattr(auth._oauth, "exchange_code", exchange)
    with pytest.raises(oauth.InvalidGrantError):
        auth.complete_authorize("c", started["state"], "cid", "sec", "https://cb")
    assert auth.has_credentials() is False


# -- login_with_code — CLI out-of-band без state ------------------------------


def test_login_with_code_installs(isolated, monkeypatch):
    monkeypatch.setattr(auth._oauth, "exchange_code",
                        lambda code, v, ci, cs, ru: oauth.TokenResponse("AT", 3600, "RT", None))
    auth.login_with_code("CODE", "VER", "cid", "sec", "https://cb")
    assert auth.has_credentials() is True
    assert auth.online() is True


def test_login_with_code_no_state_check_needed(isolated, monkeypatch):
    """login_with_code работает без begin_authorize — verifier передан явно."""
    assert len(auth._pkce) == 0
    monkeypatch.setattr(auth._oauth, "exchange_code",
                        lambda code, v, ci, cs, ru: oauth.TokenResponse("AT", 3600, "RT", None))
    auth.login_with_code("CODE", "VER", "cid", "sec", "https://cb")
    assert auth.has_credentials() is True
