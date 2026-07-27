"""Общие хелперы пишущего пути Garage61: фильтры drivers/teams, парсинг условий/имени.

Эти функции нужны и ``references.fetch_top_n`` (community-круги), и
``setups.fetch_setups`` (community-сетапы): фильтр источников (following/teams),
парсинг условий круга из ответа ``/laps`` и имени пилота. Вынесены сюда, чтобы не
дублировать их в двух модулях — иначе два независимых пути к одним данным
неизбежно разъезжаются (тот же принцип, что и Инвариант 2 в ``ai/facts``).
"""

from __future__ import annotations

import json

from .. import settings as app_settings

#: Фильтр условий по умолчанию для community-кругов: сухо. Передаётся в
#: ``client.laps`` как kwargs. Здесь только общее между кругами и сетапами;
#: специфика (например, ``setup_required=True`` у сетапов) — в вызывающем модуле.
DEFAULT_CONDITIONS: dict = {"max_cond_track_wetness": 0}


def drivers_filter() -> list[str]:
    """``['following']`` по умолчанию; если following выключен в настройках — пусто.

    Мои круги на Garage61 дублируют локальный best и не несут ценности (см.
    решение в проектной сессии): если быстрее меня нет среди following/тимейтов,
    фича спит. ``garage61_following=False`` — способ выключить подписку вовсе.
    """
    settings = app_settings.load()
    return ["following"] if settings.garage61_following else []


def teams_filter() -> list[str]:
    """Slug'и команд из настроек (через запятую); пусто — только following."""
    settings = app_settings.load()
    raw = (settings.garage61_teams or "").strip()
    if not raw:
        return []
    return [slug.strip() for slug in raw.split(",") if slug.strip()]


def conditions_filter(conditions: dict | None) -> dict:
    """Слить DEFAULT_CONDITIONS с явно переданным фильтром (явный приоритет)."""
    merged = dict(DEFAULT_CONDITIONS)
    if conditions:
        merged.update(conditions)
    return merged


def conditions_from_lap(lap: dict) -> str:
    """JSON условий круга из ответа ``/laps``: температура/влага/топливо.

    Поля могут отсутствовать — пишем что есть. ``conditions`` хранится как JSON
    (как ``raw`` в каталогах): метаданные меняются, и гонять миграцию под каждое
    поле не хочется.
    """
    cond = lap.get("conditions") or {}
    if not isinstance(cond, dict):
        cond = {}
    payload = {
        "track_temp": cond.get("trackTemp") or cond.get("track_temp"),
        "air_temp": cond.get("airTemp") or cond.get("air_temp"),
        "track_wetness": cond.get("trackWetness") or cond.get("track_wetness"),
        "fuel_level": cond.get("fuelLevel") or cond.get("fuel_level"),
    }
    return json.dumps(
        {k: v for k, v in payload.items() if v is not None}, ensure_ascii=False
    )


def driver_name(lap: dict) -> str:
    """Имя пилота из ответа ``/laps``; поле бывает и в ``driver.name``, и в ``driverName``."""
    driver = lap.get("driver")
    if isinstance(driver, dict) and driver.get("name"):
        return str(driver["name"])
    name = lap.get("driverName") or lap.get("driver_name") or ""
    return str(name)
