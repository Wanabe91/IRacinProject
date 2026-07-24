"""Учётка iRacing: email в settings.json, пароль в OS credential store."""

from __future__ import annotations

import pytest

from iracing_coach import settings as app_settings
from iracing_coach.webdata import credentials


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    """settings.json во временной папке + подставной keyring."""
    path = tmp_path / "settings.json"
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", path)
    return path


def test_no_credentials_initially(isolated):
    assert credentials.has_credentials() is False
    assert credentials.get_credentials() is None


def test_set_then_get_roundtrip(isolated):
    credentials.set_credentials("me@example.com", "s3cret")
    assert credentials.has_credentials() is True
    assert credentials.get_credentials() == ("me@example.com", "s3cret")
    # Email виден в настройках, пароль в них не попал.
    assert app_settings.load().iracing_email == "me@example.com"


def test_clear_removes_both(isolated):
    credentials.set_credentials("me@example.com", "s3cret")
    credentials.clear_credentials()
    assert credentials.has_credentials() is False
    assert credentials.get_credentials() is None
    assert app_settings.load().iracing_email == ""


def test_has_credentials_needs_both(isolated, fake_keyring):
    # Только email, без пароля — не считается входом.
    settings = app_settings.load()
    settings.iracing_email = "me@example.com"
    app_settings.save(settings)
    assert credentials.has_credentials() is False
