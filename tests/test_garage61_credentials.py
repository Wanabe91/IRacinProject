"""Учётка OAuth2 Garage61: client_id+redirect_uri в settings.json,
client_secret+refresh в keyring.

Зеркало ``tests/test_webdata_credentials.py``, но полей четыре (вместо email —
``redirect_uri``), и есть ``set_app_credentials`` для первичной настройки без
refresh-токена.
"""

from __future__ import annotations

import pytest

from iracing_coach import settings as app_settings
from iracing_coach.garage61 import credentials


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", path)
    return path


def test_no_credentials_initially(isolated):
    assert credentials.has_credentials() is False
    assert credentials.load() is None


def test_set_login_roundtrip(isolated):
    credentials.set_login("cid", "https://cb", "sec", "RT")
    assert credentials.has_credentials() is True
    c = credentials.load()
    assert (c.client_id, c.redirect_uri, c.client_secret, c.refresh_token) == \
        ("cid", "https://cb", "sec", "RT")
    # client_id и redirect_uri — в настройках; секрет и refresh в них не попали.
    s = app_settings.load()
    assert s.garage61_client_id == "cid"
    assert s.garage61_redirect_uri == "https://cb"


def test_set_app_credentials_without_refresh(isolated):
    """Первичная настройка: только параметры приложения, refresh появится позже."""
    credentials.set_app_credentials("cid", "https://cb", "sec")
    # client_secret уже в keyring, но refresh ещё нет -> полной учётки нет.
    assert credentials.get_client_secret() == "sec"
    assert credentials.has_credentials() is False
    assert credentials.load() is None
    # После добавления refresh -> полная учётка.
    credentials.set_refresh_token("RT")
    assert credentials.has_credentials() is True


def test_rotate_refresh_token(isolated):
    credentials.set_login("cid", "https://cb", "sec", "RT1")
    credentials.set_refresh_token("RT2")
    assert credentials.load().refresh_token == "RT2"
    # Остальное не тронуто.
    assert credentials.load().client_secret == "sec"


def test_missing_any_field_means_no_credentials(isolated):
    credentials.set_login("cid", "https://cb", "sec", "RT")
    credentials.clear_tokens()
    assert credentials.has_credentials() is False   # нет refresh
    assert credentials.load() is None
    # client_id/secret при этом сохранены (для быстрого повторного входа).
    assert app_settings.load().garage61_client_id == "cid"
    assert credentials.get_client_secret() == "sec"


def test_clear_removes_secrets_and_client_id(isolated):
    credentials.set_login("cid", "https://cb", "sec", "RT")
    credentials.clear()
    assert credentials.has_credentials() is False
    assert credentials.load() is None
    assert credentials.get_client_secret() is None
    s = app_settings.load()
    assert s.garage61_client_id == ""
    # redirect_uri НЕ трогаем — это конфиг приложения, не часть учётки пилота.
    assert s.garage61_redirect_uri == "https://cb"


def test_clear_keeps_redirect_uri(isolated):
    """Регрессия: clear не должен терять redirect_uri (нужен для повторного входа)."""
    credentials.set_login("cid", "https://cb", "sec", "RT")
    credentials.clear()
    assert app_settings.load().garage61_redirect_uri == "https://cb"


def test_set_refresh_expiry_roundtrip(isolated):
    credentials.set_login("cid", "https://cb", "sec", "RT")
    credentials.set_refresh_expiry("2026-08-01T00:00:00+00:00")
    assert app_settings.load().garage61_refresh_expires_at == "2026-08-01T00:00:00+00:00"


def test_clear_tokens_also_clears_expiry(isolated):
    credentials.set_login("cid", "https://cb", "sec", "RT")
    credentials.set_refresh_expiry("2026-08-01T00:00:00+00:00")
    credentials.clear_tokens()
    # Refresh стёрт -> прежний срок жизни больше не актуален.
    assert app_settings.load().garage61_refresh_expires_at == ""


def test_clear_also_clears_expiry(isolated):
    credentials.set_login("cid", "https://cb", "sec", "RT")
    credentials.set_refresh_expiry("2026-08-01T00:00:00+00:00")
    credentials.clear()
    assert app_settings.load().garage61_refresh_expires_at == ""


def test_get_client_secret_none_when_missing(isolated):
    assert credentials.get_client_secret() is None
