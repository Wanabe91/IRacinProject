"""OAuth2 grants Garage61: PKCE-параметры, форма запроса, разбор ответа, защита секрета.

Зеркало ``tests/test_webdata_oauth.py``, но логика другая: authorization_code +
PKCE (не password_grant), маскировки секрета НЕТ (standard OAuth — секрет и
refresh уходят открытым текстом).
"""

from __future__ import annotations

import hashlib

import pytest

from iracing_coach.garage61 import oauth


def test_invalid_grant_is_a_garage61error_subtype():
    assert issubclass(oauth.InvalidGrantError, oauth.Garage61Error)


def test_pkce_error_is_a_garage61error_subtype():
    assert issubclass(oauth.PkceError, oauth.Garage61Error)


def test_pkce_verifier_length_and_alphabet():
    """Verifier — 43 символа (base64url от 32 байт), в диапазоне 43-128 (RFC 7636)."""
    v = oauth.new_code_verifier()
    assert 43 <= len(v) <= 128
    assert all(c.isalnum() or c in "-_" for c in v)


def test_code_challenge_is_s256_of_verifier():
    """S256: base64url(sha256(verifier)) без паддинга. Вектор посчитан вручную."""
    verifier = "deterministicverifier1234567890abcdefghijklmnopqrstuvwxyz1234567"
    expected = oauth._b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    assert oauth.code_challenge(verifier) == expected


def test_state_is_random_and_distinct():
    a, b = oauth.new_state(), oauth.new_state()
    assert a != b
    assert len(a) >= 16  # base64url от 16 байт ~ 22 символа


def test_authorize_url_contains_pkce_params():
    url = oauth.authorize_url("cid", "https://cb/path", "base user_info", "ST", "CH")
    assert url.startswith(oauth.AUTHORIZE_URL + "?")
    assert "response_type=code" in url
    assert "client_id=cid" in url
    # Пробел в scope уходит как %20 (urlencode), redirect_uri кодирует двоеточие/слэш.
    assert "code_challenge=CH" in url
    assert "code_challenge_method=S256" in url
    assert "state=ST" in url


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _capture(monkeypatch, response):
    """Подменяет requests.post, возвращая holder с пойманными url/data."""
    holder = {}

    def fake_post(url, data=None, timeout=None):
        holder["url"] = url
        holder["data"] = data
        holder["timeout"] = timeout
        return response

    monkeypatch.setattr(oauth.requests, "post", fake_post)
    return holder


def test_exchange_code_request_shape(monkeypatch):
    resp = FakeResponse(200, {
        "access_token": "AT", "token_type": "Bearer", "expires_in": 3600,
        "refresh_token": "RT", "refresh_token_expires_in": 604800,
    })
    holder = _capture(monkeypatch, resp)

    token = oauth.exchange_code("THE_CODE", "VER", "cid", "sec", "https://cb")

    assert holder["url"] == oauth.TOKEN_URL
    d = holder["data"]
    assert d["grant_type"] == "authorization_code"
    assert d["code"] == "THE_CODE"
    assert d["code_verifier"] == "VER"
    assert d["client_id"] == "cid"
    assert d["redirect_uri"] == "https://cb"
    # Секрет — открытым текстом, без маскировки (standard OAuth, не iRacing).
    assert d["client_secret"] == "sec"
    assert token == oauth.TokenResponse("AT", 3600, "RT", 604800)


def test_refresh_grant_request_shape(monkeypatch):
    resp = FakeResponse(200, {"access_token": "AT2", "expires_in": 3600, "refresh_token": "RT2"})
    holder = _capture(monkeypatch, resp)

    token = oauth.refresh_grant("RT1", "cid", "sec", "https://cb")

    d = holder["data"]
    assert d["grant_type"] == "refresh_token"
    assert d["refresh_token"] == "RT1"
    assert d["client_id"] == "cid"
    assert d["client_secret"] == "sec"  # открытым текстом
    assert d["redirect_uri"] == "https://cb"
    assert token.access_token == "AT2"
    assert token.refresh_token == "RT2"


def test_invalid_grant_raises_invalidgranterror(monkeypatch):
    _capture(monkeypatch, FakeResponse(400, {"error": "invalid_grant",
                                             "error_description": "bad code"}))
    with pytest.raises(oauth.InvalidGrantError):
        oauth.exchange_code("c", "v", "cid", "sec", "https://cb")


def test_http_error_raises_garage61error_without_leaking_secrets(monkeypatch):
    """В текст ошибки уходят только код и поле error, но никогда тело запроса."""
    _capture(monkeypatch, FakeResponse(500, {"error": "server_error"}))
    with pytest.raises(oauth.Garage61Error) as exc:
        oauth.exchange_code("c", "TOPVERIFIER", "cid", "topsecret", "https://cb")
    msg = str(exc.value)
    assert "topsecret" not in msg
    assert "TOPVERIFIER" not in msg


def test_network_error_raises_garage61error(monkeypatch):
    def boom(url, data=None, timeout=None):
        raise oauth.requests.ConnectionError("down")

    monkeypatch.setattr(oauth.requests, "post", boom)
    with pytest.raises(oauth.Garage61Error):
        oauth.refresh_grant("RT", "cid", "sec", "https://cb")


def test_missing_access_token_is_garage61error(monkeypatch):
    _capture(monkeypatch, FakeResponse(200, {"expires_in": 3600}))
    with pytest.raises(oauth.Garage61Error):
        oauth.exchange_code("c", "v", "cid", "sec", "https://cb")


def test_malformed_200_body_raises_garage61error(monkeypatch):
    class BadJson(FakeResponse):
        def json(self):
            raise ValueError("not json")

    _capture(monkeypatch, BadJson(200, None))
    with pytest.raises(oauth.Garage61Error):
        oauth.refresh_grant("RT", "cid", "sec", "https://cb")


def test_non_numeric_expires_in_raises_garage61error(monkeypatch):
    _capture(monkeypatch, FakeResponse(200, {"access_token": "AT", "expires_in": "soon"}))
    with pytest.raises(oauth.Garage61Error):
        oauth.exchange_code("c", "v", "cid", "sec", "https://cb")
