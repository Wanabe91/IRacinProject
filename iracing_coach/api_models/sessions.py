"""Pydantic Response-модели для list-ручек: сессии, круги, каталоги, повороты.

Это модели-элементы (суффикс ``Row``): оркестратор ставит
``response_model=list[Row]``, обёртки ``{items: [...]}`` здесь нет.

Инвариант: модель валидирует типичный dict-элемент списка и не меняет
JSON-форму. Поэтому никаких ``alias``/``serialization_alias``/``alias_generator``
— FastAPI + pydantic v2 по умолчанию отдают поля ровно под их именами. Логические
флаги круга (``is_clean`` и т.п.) описаны как ``int``, а не ``bool``: в SQLite
они хранятся 0/1, и приведение к ``bool`` переписало бы JSON в ``true/false``.
``extra='ignore'`` (default pydantic v2) оставлен, чтобы не падать на полях,
которые здесь не описаны.
"""

from __future__ import annotations

from pydantic import BaseModel


class SessionRow(BaseModel):
    """Элемент ``GET /api/sessions`` — сводка одной сессии.

    ``best`` — лучшее время чистого круга; ``None``, если чистых кругов в сессии
    нет (``MIN(CASE WHEN is_clean THEN lap_time END)`` над пустым множеством).
    """

    id: int
    session_type: str
    started_at: str
    track: str
    track_id: int
    car: str
    car_id: int
    laps: int
    best: float | None = None


class LapRow(BaseModel):
    """Элемент ``GET /api/sessions/{session_id}/laps`` — одна строка ``laps``.

    Булевы флаги (``is_clean`` … ``is_in_lap``) — ``int``, см. комментарий модуля.
    """

    id: int
    lap_no: int
    lap_time: float
    duration_s: float
    is_clean: int
    is_valid: int
    is_out_lap: int
    is_in_lap: int
    incidents: int
    fuel_used: float


class CatalogCarRow(BaseModel):
    """Элемент ``GET /api/catalog/cars`` — машина из кэша ``catalog_cars``."""

    ir_car_id: int
    dirpath: str
    name: str
    category: str


class CatalogTrackRow(BaseModel):
    """Элемент ``GET /api/catalog/tracks`` — трасса из кэша ``catalog_tracks``."""

    ir_track_id: int
    dirpath: str
    name: str
    config: str
    category: str
    length_km: float
    corners: int
    map_base: str


class TurnRow(BaseModel):
    """Элемент ``GET /api/tracks/{track_id}/cars/{car_id}/turns`` — ``SELECT *``
    из ``turns`` для связки трасса+машина. ``source`` — ``'auto'``/``'manual'``."""

    id: int
    track_id: int
    car_id: int
    turn_no: int
    start_pct: float
    apex_pct: float
    end_pct: float
    direction: str
    radius_m: float
    source: str
