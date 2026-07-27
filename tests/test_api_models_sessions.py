"""Валидация Row-моделей подэтапа 1B против типичных dict-ответов ручек.

Для каждой модели строим дикт той же формы, что отдаёт SQL-запрос в
``api.py`` (см. ``_rows`` → ``dict(row)``), и проверяем, что pydantic v2
принимает его без ошибок и сохраняет значения. Отдельно проверяем допустимость
``None`` там, где SQL реально может его вернуть (``SessionRow.best``), и что
``extra='ignore'`` не ругается на лишние ключи — на случай, если в ``SELECT *``
появится новая колонка до обновления модели.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from iracing_coach.api_models.sessions import (
    CatalogCarRow,
    CatalogTrackRow,
    LapRow,
    SessionRow,
    TurnRow,
)


def test_session_row_typical():
    d = {
        "id": 42,
        "session_type": "Race",
        "started_at": "2026-07-27T12:00:00Z",
        "track": "Spa-Francorchamps",
        "track_id": 7,
        "car": "Ferrari 488 GT3",
        "car_id": 3,
        "laps": 12,
        "best": 142.371,
    }
    m = SessionRow.model_validate(d)
    assert m.id == 42
    assert m.best == 142.371
    assert m.track == "Spa-Francorchamps"
    assert m.laps == 12


def test_session_row_best_none_when_no_clean_laps():
    """MIN(...) над пустым множеством чистых кругов возвращает NULL → None."""
    d = {
        "id": 1,
        "session_type": "Practice",
        "started_at": "",
        "track": "Imola",
        "track_id": 1,
        "car": "Mazda MX-5",
        "car_id": 1,
        "laps": 3,
        "best": None,
    }
    m = SessionRow.model_validate(d)
    assert m.best is None
    assert m.id == 1


def test_session_row_roundtrip_keeps_json_shape():
    """model_dump() должен давать тот же JSON, что пришёл — форма не меняется."""
    d = {
        "id": 5,
        "session_type": "Qualifying",
        "started_at": "2026-01-01T00:00:00Z",
        "track": "T",
        "track_id": 2,
        "car": "C",
        "car_id": 4,
        "laps": 0,
        "best": None,
    }
    assert SessionRow.model_validate(d).model_dump(by_alias=True) == d


def test_lap_row_typical():
    d = {
        "id": 100,
        "lap_no": 5,
        "lap_time": 91.234,
        "duration_s": 91.5,
        "is_clean": 1,
        "is_valid": 1,
        "is_out_lap": 0,
        "is_in_lap": 0,
        "incidents": 0,
        "fuel_used": 2.75,
    }
    m = LapRow.model_validate(d)
    assert m.id == 100
    assert m.lap_no == 5
    # int, а не bool — иначе JSON ушёл бы в true/false
    assert m.is_clean == 1
    assert m.is_clean is not True
    assert m.fuel_used == pytest.approx(2.75)


def test_lap_row_keeps_int_flags_as_int_in_dump():
    d = {
        "id": 1,
        "lap_no": 1,
        "lap_time": 0.0,
        "duration_s": 0.0,
        "is_clean": 0,
        "is_valid": 0,
        "is_out_lap": 1,
        "is_in_lap": 0,
        "incidents": 2,
        "fuel_used": 0.0,
    }
    dumped = LapRow.model_validate(d).model_dump()
    assert dumped == d
    assert isinstance(dumped["is_out_lap"], int)


def test_catalog_car_row_typical():
    d = {
        "ir_car_id": 123,
        "dirpath": "gtp/lexus",
        "name": "Lexus RC F GT3",
        "category": "GT3",
    }
    m = CatalogCarRow.model_validate(d)
    assert m.ir_car_id == 123
    assert m.name == "Lexus RC F GT3"


def test_catalog_car_row_ignores_extra_keys():
    """catalog_cars.raw в SELECT не входит, но появиться может — pydantic v2
    по умолчанию extra='ignore'."""
    d = {
        "ir_car_id": 1,
        "dirpath": "",
        "name": "Car",
        "category": "",
        "raw": '{"foo": 1}',  # лишнее
    }
    m = CatalogCarRow.model_validate(d)
    assert m.name == "Car"
    assert not hasattr(m, "raw")


def test_catalog_track_row_typical():
    d = {
        "ir_track_id": 218,
        "dirpath": "silverstone",
        "name": "Silverstone Circuit",
        "config": "Grand Prix",
        "category": "Road",
        "length_km": 5.891,
        "corners": 18,
        "map_base": "silverstone_gp",
    }
    m = CatalogTrackRow.model_validate(d)
    assert m.ir_track_id == 218
    assert m.length_km == pytest.approx(5.891)
    assert m.corners == 18
    assert m.config == "Grand Prix"


def test_catalog_track_row_roundtrip():
    d = {
        "ir_track_id": 1,
        "dirpath": "",
        "name": "N",
        "config": "",
        "category": "",
        "length_km": 0.0,
        "corners": 0,
        "map_base": "",
    }
    assert CatalogTrackRow.model_validate(d).model_dump() == d


def test_turn_row_typical_manual_source():
    d = {
        "id": 9,
        "track_id": 7,
        "car_id": 3,
        "turn_no": 1,
        "start_pct": 0.12,
        "apex_pct": 0.18,
        "end_pct": 0.25,
        "direction": "right",
        "radius_m": 45.0,
        "source": "manual",
    }
    m = TurnRow.model_validate(d)
    assert m.turn_no == 1
    assert m.apex_pct == pytest.approx(0.18)
    assert m.source == "manual"
    assert m.track_id == 7 and m.car_id == 3


def test_turn_row_auto_source_and_zero_radius():
    d = {
        "id": 1,
        "track_id": 1,
        "car_id": 1,
        "turn_no": 3,
        "start_pct": 0.5,
        "apex_pct": 0.55,
        "end_pct": 0.6,
        "direction": "left",
        "radius_m": 0.0,
        "source": "auto",
    }
    m = TurnRow.model_validate(d)
    assert m.source == "auto"
    assert m.radius_m == 0.0


def test_turn_row_roundtrip():
    d = {
        "id": 5,
        "track_id": 2,
        "car_id": 2,
        "turn_no": 4,
        "start_pct": 0.7,
        "apex_pct": 0.72,
        "end_pct": 0.74,
        "direction": "",
        "radius_m": 12.5,
        "source": "auto",
    }
    assert TurnRow.model_validate(d).model_dump() == d


def test_turn_row_rejects_bad_type():
    """extra='ignore' не означает вседозволенность типов: start_pct=str — ошибка."""
    d = {
        "id": 1,
        "track_id": 1,
        "car_id": 1,
        "turn_no": 1,
        "start_pct": "not-a-float",
        "apex_pct": 0.2,
        "end_pct": 0.3,
        "direction": "",
        "radius_m": 0.0,
        "source": "auto",
    }
    with pytest.raises(ValidationError):
        TurnRow.model_validate(d)
