"""Pydantic Response-модели для ручек настроек и профиля (`/api/settings/*`,
`/api/profile`).

Формы повторяют dict'ы, которые возвращают ручки в `iracing_coach/api.py`
(L948-L1091), буква-в-букту: никакие `alias`/`alias_generator` не используются,
чтобы FastAPI с `response_model=` не менял JSON-форму ответа.

`extra='ignore'` (дефолт pydantic v2) оставлен: если ручка со временем
начнёт возвращать лишние ключи, валидация не упадёт; при сериализации
ответа (через `response_model`) лишние ключи в ответ не попадут — но
моделирование идёт ровно по текущим ключам ручек, так что потерь нет.

Замечание про `error: str | None = None` в `ProviderView` и
`ProviderTestResponse`: эти ручки возвращают `error` только в failure-ветке.
С `response_model=` и дефолтным `model_dump()` в ok-ветке в JSON появится
`"error": null`. Это не ломает фронт (Vue читает поле через optional
chaining), но для строго 1:1 оркестратору рекомендуется вешать
`response_model_exclude_none=True` на `GET /api/settings` и
`POST /api/settings/provider/test`.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


# -- общая малая форма: результат validate_dir -------------------------------
# `app_settings.validate_dir` используется тремя ручками: как самостоятельный
# ответ `GET /api/settings/validate`, как `telemetry_valid` в `get_settings`
# и как `telemetry_valid` в `save_app_settings`. Форма одна — модель одна.


class PathValidationResponse(BaseModel):
    exists: bool
    ibt_count: int


# -- провайдер AI -------------------------------------------------------------


class ProviderView(BaseModel):
    """Под-объект `provider` в `get_settings`; строится `_provider_view()`.

    `error` появляется только в ветке кривого `ai.toml` (см. `_provider_view`,
    api.py:L948); в ok-ветке и None-ветке его нет — поэтому поле опциональное.
    """

    configured: bool
    kind: str
    model: str
    base_url: str
    max_tool_rounds: int
    key_present: bool
    error: str | None = None


class ProviderSaveResponse(BaseModel):
    """`PUT /api/settings/provider`."""

    saved: bool
    key_present: bool


class ProviderKeyDeleteResponse(BaseModel):
    """`DELETE /api/settings/provider/key` — малая форма `{deleted: True}`."""

    deleted: bool


class ProviderTestResponse(BaseModel):
    """`POST /api/settings/provider/test`.

    `error` — только в failure-ветке (`{"ok": False, "error": str(exc)}`),
    в ok-ветке возвращается ровно `{"ok": True}`.
    """

    ok: bool
    error: str | None = None


# -- настройки приложения -----------------------------------------------------


class AppSettingsView(BaseModel):
    """Блок `app` в `get_settings` — поля из `app_settings.AppSettings`.

    Не путать с `AppSettingsSaveResponse`: та форма `{saved, telemetry_valid}`,
    которая возвращается из `PUT /api/settings/app`, — другая.
    """

    telemetry_dir: str
    setups_dir: str
    iracing_install: str
    default_ideal_scope: str
    auto_analyse: bool


class AppSettingsSaveResponse(BaseModel):
    """`PUT /api/settings/app` — подтверждение сохранения + валидность путей."""

    saved: bool
    telemetry_valid: PathValidationResponse


class SettingsResponse(BaseModel):
    """`GET /api/settings` — всё для страницы настроек."""

    provider_kinds: list[str]
    provider: ProviderView
    app: AppSettingsView
    telemetry_default: str
    telemetry_valid: PathValidationResponse


# -- профиль пилота -----------------------------------------------------------


class DriverIdentity(BaseModel):
    """`profile.driver_identity`: всегда есть, дефолт-пустышка если сессий нет."""

    name: str
    custid: int
    irating: int
    license: str


class FavoriteTrack(BaseModel):
    name: str
    laps: int
    races: int


class FavoriteCar(BaseModel):
    name: str
    laps: int
    stint_pct: int


class ProfileFavorites(BaseModel):
    """`profile.favorites`: обе связи могут отсутствовать (`None`)."""

    track: FavoriteTrack | None = None
    car: FavoriteCar | None = None


class ProfileSkill(BaseModel):
    name: str
    value: int


class ProfileBestLap(BaseModel):
    rank: int
    track: str
    car: str
    time_s: float
    time: str
    date: str
    session_id: int
    lap_id: int


class ProfileResponse(BaseModel):
    """`GET /api/profile` — сводка из `profile.build()`.

    `career` — онлайн-снимок из `member_profile.snapshot` (произвольный JSON),
    `None` если онлайн-данных нет. Форма снимка не моделируется жёстко: это
    сторонний объект iRacing, который может меняться без миграций на нашей
    стороне.

    `garage61` — снимок статистики из `garage61_profile.snapshot` (тоже
    произвольный JSON); `None`, если Garage61-sync не запускали или учётки нет.
    """

    driver: DriverIdentity
    favorites: ProfileFavorites
    skills: list[ProfileSkill]
    best_laps: list[ProfileBestLap]
    career: dict[str, Any] | None
    garage61: dict[str, Any] | None = None
