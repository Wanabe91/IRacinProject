"""Учётка OAuth2: email+client_id в settings.json, client_secret+refresh в keyring."""

from __future__ import annotations

import pytest

from iracing_coach import settings as app_settings
from iracing_coach.webdata import credentials


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", path)
    return path


def test_no_credentials_initially(isolated):
    assert credentials.has_credentials() is False
    assert credentials.load() is None


def test_set_login_roundtrip(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    assert credentials.has_credentials() is True
    c = credentials.load()
    assert (c.email, c.client_id, c.client_secret, c.refresh_token) == \
        ("me@example.com", "cid", "sec", "RT")
    # Email и client_id — в настройках; секрет и refresh в них не попали.
    s = app_settings.load()
    assert s.iracing_email == "me@example.com"
    assert s.iracing_client_id == "cid"


def test_password_is_never_stored(isolated):
    # У модели вовсе нет ручки для пароля — фиксируем это как контракт.
    assert not hasattr(credentials, "set_password")


def test_rotate_refresh_token(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT1")
    credentials.set_refresh_token("RT2")
    assert credentials.load().refresh_token == "RT2"
    # Остальное не тронуто.
    assert credentials.load().client_secret == "sec"


def test_missing_any_field_means_no_credentials(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    credentials.clear_tokens()
    assert credentials.has_credentials() is False   # нет refresh
    assert credentials.load() is None
    # client_id/secret/email при этом сохранены (для быстрого повторного входа).
    assert app_settings.load().iracing_client_id == "cid"


def test_clear_removes_everything(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    credentials.clear()
    assert credentials.has_credentials() is False
    assert credentials.load() is None
    s = app_settings.load()
    assert s.iracing_email == "" and s.iracing_client_id == ""


def test_set_refresh_expiry_roundtrip(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    credentials.set_refresh_expiry("2026-08-01T00:00:00+00:00")
    assert app_settings.load().iracing_refresh_expires_at == "2026-08-01T00:00:00+00:00"


def test_clear_tokens_also_clears_expiry(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    credentials.set_refresh_expiry("2026-08-01T00:00:00+00:00")
    credentials.clear_tokens()
    # Refresh стёрт -> прежний срок жизни больше не актуален.
    assert app_settings.load().iracing_refresh_expires_at == ""


def test_clear_also_clears_expiry(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    credentials.set_refresh_expiry("2026-08-01T00:00:00+00:00")
    credentials.clear()
    assert app_settings.load().iracing_refresh_expires_at == ""
