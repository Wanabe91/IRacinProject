"""OAuth2 grants iRacing: маскировка секретов, форма запроса, разбор ответа."""

from __future__ import annotations

import pytest

from iracing_coach.webdata import oauth


def test_mask_matches_documented_algorithm():
    # base64(sha256(secret + identifier.strip().lower())) — вектор посчитан вручную.
    assert oauth.mask("s3cret", "Me@Example.COM ") == "8oVnuyrcZNqC1R1/Gu7jU9/oiCPicKd04sJEwLEfwAE="
    assert oauth.mask("shh", "ABC-123") == "Z07bYwQ8sCSbz6fIJvqoavQqkyhCLDAPVMb6o0MQZuI="


def test_mask_normalizes_identifier_case_and_whitespace():
    assert oauth.mask("x", "ABC") == oauth.mask("x", "  abc ")


def test_invalid_grant_is_a_webdataerror_subtype():
    assert issubclass(oauth.InvalidGrantError, oauth.WebDataError)


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _capture(monkeypatch, response):
    """Подменяет requests.post, возвращая (holder) с пойманными url/data."""
    holder = {}

    def fake_post(url, data=None, timeout=None):
        holder["url"] = url
        holder["data"] = data
        holder["timeout"] = timeout
        return response

    monkeypatch.setattr(oauth.requests, "post", fake_post)
    return holder


def test_password_grant_request_shape(monkeypatch):
    resp = FakeResponse(200, {
        "access_token": "AT", "token_type": "Bearer", "expires_in": 600,
        "refresh_token": "RT", "refresh_token_expires_in": 604800,
    })
    holder = _capture(monkeypatch, resp)

    token = oauth.password_grant("me@example.com", "pw", "cid", "sec")

    assert holder["url"] == oauth.TOKEN_URL
    d = holder["data"]
    assert d["grant_type"] == "password_limited"
    assert d["client_id"] == "cid"
    assert d["username"] == "me@example.com"
    # Пароль и секрет — только в маскированном виде, открытых значений нет.
    assert d["password"] == oauth.mask("pw", "me@example.com")
    assert d["client_secret"] == oauth.mask("sec", "cid")
    assert "pw" not in d.values()
    assert "sec" not in d.values()
    assert token == oauth.TokenResponse("AT", 600, "RT", 604800)


def test_refresh_grant_request_shape(monkeypatch):
    resp = FakeResponse(200, {"access_token": "AT2", "expires_in": 600, "refresh_token": "RT2"})
    holder = _capture(monkeypatch, resp)

    token = oauth.refresh_grant("RT1", "cid", "sec")

    d = holder["data"]
    assert d["grant_type"] == "refresh_token"
    assert d["refresh_token"] == "RT1"
    assert d["client_secret"] == oauth.mask("sec", "cid")
    assert token.access_token == "AT2"
    assert token.refresh_token == "RT2"


def test_invalid_grant_raises_invalidgranterror(monkeypatch):
    _capture(monkeypatch, FakeResponse(400, {"error": "invalid_grant",
                                             "error_description": "bad refresh"}))
    with pytest.raises(oauth.InvalidGrantError):
        oauth.refresh_grant("dead", "cid", "sec")


def test_other_http_error_raises_webdataerror_without_leaking_secrets(monkeypatch):
    _capture(monkeypatch, FakeResponse(500, {"error": "server_error"}))
    with pytest.raises(oauth.WebDataError) as exc:
        oauth.password_grant("me@example.com", "pw", "cid", "topsecret")
    msg = str(exc.value)
    assert "topsecret" not in msg
    assert oauth.mask("topsecret", "cid") not in msg
    assert oauth.mask("pw", "me@example.com") not in msg
    assert "pw" not in msg


def test_network_error_raises_webdataerror(monkeypatch):
    def boom(url, data=None, timeout=None):
        raise oauth.requests.ConnectionError("down")

    monkeypatch.setattr(oauth.requests, "post", boom)
    with pytest.raises(oauth.WebDataError):
        oauth.refresh_grant("RT", "cid", "sec")


def test_missing_access_token_is_webdataerror(monkeypatch):
    _capture(monkeypatch, FakeResponse(200, {"expires_in": 600}))
    with pytest.raises(oauth.WebDataError):
        oauth.password_grant("me@example.com", "pw", "cid", "sec")


def test_malformed_200_body_raises_webdataerror(monkeypatch):
    class BadJson(FakeResponse):
        def json(self):
            raise ValueError("not json")
    _capture(monkeypatch, BadJson(200, None))
    with pytest.raises(oauth.WebDataError):
        oauth.refresh_grant("RT", "cid", "sec")


def test_non_numeric_expires_in_raises_webdataerror(monkeypatch):
    _capture(monkeypatch, FakeResponse(200, {"access_token": "AT", "expires_in": "soon"}))
    with pytest.raises(oauth.WebDataError):
        oauth.password_grant("me@example.com", "pw", "cid", "sec")
