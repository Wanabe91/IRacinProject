"""Валидация Response-моделей из `iracing_coach.api_models.settings` против
типичных dict-ответов ручек `/api/settings/*` и `/api/profile`.

Каждый тест строит dict по форме, которую реально возвращает ручка (см.
`iracing_coach/api.py` L948-L1091 и `iracing_coach/profile.py`), и проверяет,
что `model_validate` проходит без исключений и поля разбираются правильно.
"""

from __future__ import annotations

from iracing_coach.api_models.settings import (
    AppSettingsSaveResponse,
    AppSettingsView,
    DriverIdentity,
    FavoriteCar,
    FavoriteTrack,
    PathValidationResponse,
    ProfileBestLap,
    ProfileFavorites,
    ProfileResponse,
    ProfileSkill,
    ProviderKeyDeleteResponse,
    ProviderSaveResponse,
    ProviderTestResponse,
    ProviderView,
    SettingsResponse,
)


# -- PathValidationResponse (validate_dir форма) ------------------------------


def test_path_validation_response_populated():
    m = PathValidationResponse.model_validate({"exists": True, "ibt_count": 42})
    assert m.exists is True
    assert m.ibt_count == 42


def test_path_validation_response_missing_dir():
    m = PathValidationResponse.model_validate({"exists": False, "ibt_count": 0})
    assert m.exists is False
    assert m.ibt_count == 0


# -- ProviderView (_provider_view хелпер) -------------------------------------


def test_provider_view_configured_ok():
    d = {
        "configured": True,
        "kind": "anthropic",
        "model": "claude-sonnet-4",
        "base_url": "https://api.anthropic.com",
        "max_tool_rounds": 8,
        "key_present": True,
    }
    m = ProviderView.model_validate(d)
    assert m.configured is True
    assert m.kind == "anthropic"
    assert m.max_tool_rounds == 8
    assert m.key_present is True
    assert m.error is None


def test_provider_view_cfg_is_none():
    d = {
        "configured": False,
        "kind": "anthropic",
        "model": "",
        "base_url": "",
        "max_tool_rounds": 8,
        "key_present": False,
    }
    m = ProviderView.model_validate(d)
    assert m.configured is False
    assert m.error is None


def test_provider_view_bad_toml_has_error():
    d = {
        "configured": False,
        "error": "bad ai.toml: missing section",
        "kind": "anthropic",
        "model": "",
        "base_url": "",
        "max_tool_rounds": 8,
        "key_present": False,
    }
    m = ProviderView.model_validate(d)
    assert m.configured is False
    assert m.error == "bad ai.toml: missing section"


# -- ProviderSaveResponse (PUT /api/settings/provider) ------------------------


def test_provider_save_response_key_kept():
    m = ProviderSaveResponse.model_validate({"saved": True, "key_present": True})
    assert m.saved is True
    assert m.key_present is True


def test_provider_save_response_no_key_in_form():
    m = ProviderSaveResponse.model_validate({"saved": True, "key_present": False})
    assert m.saved is True
    assert m.key_present is False


# -- ProviderKeyDeleteResponse (DELETE /api/settings/provider/key) ------------


def test_provider_key_delete_response():
    m = ProviderKeyDeleteResponse.model_validate({"deleted": True})
    assert m.deleted is True


# -- ProviderTestResponse (POST /api/settings/provider/test) ------------------


def test_provider_test_response_ok():
    m = ProviderTestResponse.model_validate({"ok": True})
    assert m.ok is True
    assert m.error is None


def test_provider_test_response_failure():
    m = ProviderTestResponse.model_validate({"ok": False, "error": "401 Unauthorized"})
    assert m.ok is False
    assert m.error == "401 Unauthorized"


# -- AppSettingsView (блок app в get_settings) --------------------------------


def test_app_settings_view():
    d = {
        "telemetry_dir": "C:/Users/me/Documents/iRacing/telemetry",
        "setups_dir": "",
        "iracing_install": "",
        "default_ideal_scope": "all",
        "auto_analyse": True,
    }
    m = AppSettingsView.model_validate(d)
    assert m.telemetry_dir.endswith("telemetry")
    assert m.default_ideal_scope == "all"
    assert m.auto_analyse is True


# -- AppSettingsSaveResponse (PUT /api/settings/app) --------------------------


def test_app_settings_save_response():
    d = {"saved": True, "telemetry_valid": {"exists": False, "ibt_count": 0}}
    m = AppSettingsSaveResponse.model_validate(d)
    assert m.saved is True
    assert m.telemetry_valid.exists is False
    assert m.telemetry_valid.ibt_count == 0


# -- SettingsResponse (GET /api/settings) -------------------------------------


def test_settings_response_full():
    d = {
        "provider_kinds": ["anthropic", "openai"],
        "provider": {
            "configured": True,
            "kind": "anthropic",
            "model": "claude-sonnet-4",
            "base_url": "",
            "max_tool_rounds": 8,
            "key_present": True,
        },
        "app": {
            "telemetry_dir": "",
            "setups_dir": "",
            "iracing_install": "",
            "default_ideal_scope": "session",
            "auto_analyse": False,
        },
        "telemetry_default": str("C:/Users/me/Documents/iRacing/telemetry"),
        "telemetry_valid": {"exists": True, "ibt_count": 5},
    }
    m = SettingsResponse.model_validate(d)
    assert m.provider_kinds == ["anthropic", "openai"]
    assert isinstance(m.provider, ProviderView)
    assert m.provider.model == "claude-sonnet-4"
    assert isinstance(m.app, AppSettingsView)
    assert m.app.default_ideal_scope == "session"
    assert m.app.auto_analyse is False
    assert isinstance(m.telemetry_valid, PathValidationResponse)
    assert m.telemetry_valid.ibt_count == 5
    assert m.telemetry_default.endswith("telemetry")


def test_settings_response_roundtrip_keys_preserved():
    """Сериализация возвращает ровно тот набор ключей, что пришёл от ручки,
    без переименований (инвариант «не менять JSON-форму»)."""
    d = {
        "provider_kinds": ["anthropic"],
        "provider": {
            "configured": False,
            "kind": "anthropic",
            "model": "",
            "base_url": "",
            "max_tool_rounds": 8,
            "key_present": False,
        },
        "app": {
            "telemetry_dir": "",
            "setups_dir": "",
            "iracing_install": "",
            "default_ideal_scope": "all",
            "auto_analyse": True,
        },
        "telemetry_default": "C:/telemetry",
        "telemetry_valid": {"exists": False, "ibt_count": 0},
    }
    dumped = SettingsResponse.model_validate(d).model_dump()
    assert set(dumped.keys()) == {
        "provider_kinds", "provider", "app", "telemetry_default", "telemetry_valid"
    }
    assert set(dumped["app"].keys()) == {
        "telemetry_dir", "setups_dir", "iracing_install",
        "default_ideal_scope", "auto_analyse",
    }


# -- ProfileResponse (GET /api/profile) ---------------------------------------


def test_profile_response_empty_database():
    """Все агрегаты пустые/None, идентичность — дефолт-пустышка."""
    d = {
        "driver": {"name": "", "custid": 0, "irating": 0, "license": ""},
        "favorites": {"track": None, "car": None},
        "skills": [],
        "best_laps": [],
        "career": None,
    }
    m = ProfileResponse.model_validate(d)
    assert isinstance(m.driver, DriverIdentity)
    assert m.driver.name == ""
    assert m.driver.custid == 0
    assert isinstance(m.favorites, ProfileFavorites)
    assert m.favorites.track is None
    assert m.favorites.car is None
    assert m.skills == []
    assert m.best_laps == []
    assert m.career is None


def test_profile_response_full():
    d = {
        "driver": {"name": "Jane Roe", "custid": 123456, "irating": 3125, "license": "A 4.99"},
        "favorites": {
            "track": {"name": "Spa-Francorchamps", "laps": 184, "races": 7},
            "car": {"name": "Ferrari 488 GT3 Evo", "laps": 150, "stint_pct": 81},
        },
        "skills": [
            {"name": "Consistency", "value": 85},
            {"name": "Braking", "value": 70},
            {"name": "Cornering", "value": 92},
        ],
        "best_laps": [
            {
                "rank": 1,
                "track": "Spa-Francorchamps",
                "car": "Ferrari 488 GT3 Evo",
                "time_s": 130.123,
                "time": "2:10.123",
                "date": "12 Jun 26",
                "session_id": 42,
                "lap_id": 1042,
            }
        ],
        "career": {"starts": 100, "wins": 10, "poles": 5},
    }
    m = ProfileResponse.model_validate(d)
    assert m.driver.name == "Jane Roe"
    assert m.driver.irating == 3125
    assert isinstance(m.favorites.track, FavoriteTrack)
    assert m.favorites.track.races == 7
    assert isinstance(m.favorites.car, FavoriteCar)
    assert m.favorites.car.stint_pct == 81
    assert all(isinstance(s, ProfileSkill) for s in m.skills)
    assert m.skills[2].value == 92
    assert len(m.best_laps) == 1
    assert isinstance(m.best_laps[0], ProfileBestLap)
    assert m.best_laps[0].time_s == 130.123
    assert m.career == {"starts": 100, "wins": 10, "poles": 5}


def test_profile_response_career_partial_favorite():
    """Только любимая трасса есть, машины/карьеры нет."""
    d = {
        "driver": {"name": "X", "custid": 1, "irating": 0, "license": "R"},
        "favorites": {
            "track": {"name": "Silverstone", "laps": 10, "races": 0},
            "car": None,
        },
        "skills": [],
        "best_laps": [],
        "career": None,
    }
    m = ProfileResponse.model_validate(d)
    assert m.favorites.track.name == "Silverstone"
    assert m.favorites.car is None
