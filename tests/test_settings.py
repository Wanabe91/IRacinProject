"""Настройки: хранилище путей/предпочтений, запись ai.toml, ручки API."""

from __future__ import annotations

import pytest

from iracing_coach import api, settings
from iracing_coach.ai import config as ai_config
from iracing_coach.ai.provider import FakeProvider, ProviderError, TextChunk


# -- хранилище настроек ------------------------------------------------------


def test_absent_settings_are_defaults(tmp_path):
    s = settings.load(tmp_path / "nope.json")
    assert s.telemetry_dir == ""
    assert s.default_ideal_scope == "all"
    assert s.auto_analyse is True


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "settings.json"
    settings.save(settings.AppSettings(telemetry_dir="X", auto_analyse=False), path)
    s = settings.load(path)
    assert s.telemetry_dir == "X"
    assert s.auto_analyse is False


def test_broken_settings_fall_back_to_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{ not json", encoding="utf-8")
    assert settings.load(path).default_ideal_scope == "all"


def test_validate_dir_counts_ibt(tmp_path):
    (tmp_path / "a.ibt").write_bytes(b"x")
    (tmp_path / "b.ibt").write_bytes(b"y")
    (tmp_path / "c.txt").write_bytes(b"z")
    assert settings.validate_dir(str(tmp_path)) == {"exists": True, "ibt_count": 2}
    assert settings.validate_dir(str(tmp_path / "missing")) == {"exists": False, "ibt_count": 0}
    assert settings.validate_dir("") == {"exists": False, "ibt_count": 0}


# -- запись ai.toml: ключ не сохраняется -------------------------------------


def test_write_config_has_no_key_fields(tmp_path):
    path = tmp_path / "ai.toml"
    ai_config.write(ai_config.AiConfig(kind="anthropic", model="claude-sonnet-5"), path)
    text = path.read_text(encoding="utf-8")
    assert "api_key" not in text
    assert "sk-" not in text  # самого ключа в файле быть не должно
    back = ai_config.load(path)
    assert back.model == "claude-sonnet-5"
    assert back.kind == "anthropic"


def test_write_config_includes_base_url_only_when_set(tmp_path):
    path = tmp_path / "ai.toml"
    ai_config.write(ai_config.AiConfig(kind="openai_compat", model="m", base_url="http://x/v1"), path)
    assert "base_url" in path.read_text(encoding="utf-8")
    ai_config.write(ai_config.AiConfig(kind="anthropic", model="m"), path)
    assert "base_url" not in path.read_text(encoding="utf-8")


# -- ручки API ---------------------------------------------------------------


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_config, "DEFAULT_CONFIG_PATH", tmp_path / "ai.toml")
    monkeypatch.setattr(settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    return tmp_path


def test_get_settings_defaults(isolated):
    data = api.get_settings()
    assert data["provider"]["configured"] is False
    assert data["provider_kinds"] == ["anthropic", "openai_compat"]
    assert data["app"]["default_ideal_scope"] == "all"


def test_save_provider_writes_ai_toml(isolated, fake_keyring):
    result = api.save_provider(api.ProviderSettings(kind="anthropic", model="claude-sonnet-5"))
    assert result["saved"] is True
    assert (isolated / "ai.toml").exists()
    data = api.get_settings()
    assert data["provider"]["configured"] is True
    assert data["provider"]["model"] == "claude-sonnet-5"
    assert data["provider"]["key_present"] is False


def test_save_provider_stores_key(isolated, fake_keyring):
    api.save_provider(api.ProviderSettings(kind="anthropic", model="m", api_key="sk-abc"))
    assert api.get_settings()["provider"]["key_present"] is True
    assert ai_config.get_api_key("anthropic") == "sk-abc"


def test_save_provider_without_key_keeps_existing(isolated, fake_keyring):
    api.save_provider(api.ProviderSettings(kind="anthropic", model="m", api_key="sk-abc"))
    api.save_provider(api.ProviderSettings(kind="anthropic", model="m2"))
    assert ai_config.get_api_key("anthropic") == "sk-abc"
    assert api.get_settings()["provider"]["model"] == "m2"


def test_delete_provider_key(isolated, fake_keyring):
    ai_config.set_api_key("anthropic", "sk-abc")
    result = api.delete_provider_key("anthropic")
    assert result == {"deleted": True}
    assert ai_config.get_api_key("anthropic") is None


def test_delete_provider_key_rejects_bad_kind(isolated, fake_keyring):
    with pytest.raises(api.HTTPException):
        api.delete_provider_key("grok")


def test_provider_test_endpoint_ok(isolated, monkeypatch):
    monkeypatch.setattr(
        api.ai_config, "build_provider",
        lambda cfg, api_key=None, timeout=None: FakeProvider(script=[[TextChunk("pong")]]),
    )
    result = api.test_provider(api.ProviderTestBody(kind="anthropic", model="m", api_key="sk-typed"))
    assert result == {"ok": True}


def test_provider_test_endpoint_reports_error(isolated, monkeypatch):
    def boom(cfg, api_key=None, timeout=None):
        raise ProviderError("ключ не найден")
    monkeypatch.setattr(api.ai_config, "build_provider", boom)
    result = api.test_provider(api.ProviderTestBody(kind="anthropic", model="m"))
    assert result["ok"] is False
    assert "ключ не найден" in result["error"]


def test_provider_test_rejects_bad_kind(isolated):
    with pytest.raises(api.HTTPException):
        api.test_provider(api.ProviderTestBody(kind="grok", model="m"))


def test_provider_test_rejects_empty_model(isolated):
    with pytest.raises(api.HTTPException):
        api.test_provider(api.ProviderTestBody(kind="anthropic", model="  "))


def test_save_provider_rejects_bad_kind(isolated):
    with pytest.raises(api.HTTPException) as exc:
        api.save_provider(api.ProviderSettings(kind="grok", model="x"))
    assert exc.value.status_code == 422


def test_save_provider_rejects_empty_model(isolated):
    with pytest.raises(api.HTTPException):
        api.save_provider(api.ProviderSettings(kind="anthropic", model="  "))


def test_save_app_settings_roundtrip(isolated):
    api.save_app_settings(api.AppSettingsBody(
        telemetry_dir=str(isolated), default_ideal_scope="session", auto_analyse=False))
    data = api.get_settings()
    assert data["app"]["telemetry_dir"] == str(isolated)
    assert data["app"]["default_ideal_scope"] == "session"
    assert data["app"]["auto_analyse"] is False


def test_save_app_settings_rejects_bad_scope(isolated):
    with pytest.raises(api.HTTPException):
        api.save_app_settings(api.AppSettingsBody(default_ideal_scope="bogus"))


def test_validate_path_endpoint(isolated):
    (isolated / "x.ibt").write_bytes(b"x")
    assert api.validate_path(str(isolated))["ibt_count"] == 1


def test_client_id_roundtrips(tmp_path):
    path = tmp_path / "settings.json"
    s = settings.load(path)
    s.iracing_email = "me@example.com"
    s.iracing_client_id = "cid-123"
    settings.save(s, path)
    assert settings.load(path).iracing_client_id == "cid-123"


def test_live_strategy_defaults():
    from iracing_coach.settings import AppSettings

    s = AppSettings()
    assert s.live_fuel_avg_laps == 3
    assert s.live_fuel_margin_laps == 1.0


def test_live_strategy_fields_round_trip(tmp_path):
    from iracing_coach import settings as app_settings

    path = tmp_path / "settings.json"
    app_settings.save(app_settings.AppSettings(live_fuel_avg_laps=5,
                                               live_fuel_margin_laps=2.0), path)
    loaded = app_settings.load(path)
    assert loaded.live_fuel_avg_laps == 5
    assert loaded.live_fuel_margin_laps == 2.0
