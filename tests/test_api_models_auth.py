"""Валидация Response-моделей подэтапа 1F против типичных dict-ответов ручек.

Формы dict-ответов собраны вручную по литералам `return {...}` в
`iracing_coach/api.py` и типам источников (`ingest.analyse`, `SyncResult`,
`Engine._status_frame`, `app_settings`). Инвариант: модель валидирует типичный
ответ без ошибок и сериализуется в ту же JSON-форму (round-trip).
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from iracing_coach.api_models.auth import (
    AnalyseStats,
    AuthLoginResponse,
    AuthStatusResponse,
    ImportResponse,
    LiveStatusResponse,
    OkResponse,
    SyncResponse,
)


# -- ImportResponse (POST /api/import) ---------------------------------------


def test_import_response_with_stats():
    d = {
        "ok": True,
        "imported_files": 3,
        "skipped_files": 1,
        "laps_imported": 47,
        "stats": {"tracks": 2, "laps": 41, "findings": 18},
    }
    m = ImportResponse.model_validate(d)
    assert m.ok is True
    assert m.imported_files == 3
    assert m.skipped_files == 1
    assert m.laps_imported == 47
    assert isinstance(m.stats, AnalyseStats)
    assert m.stats.tracks == 2
    assert m.stats.laps == 41
    assert m.stats.findings == 18


def test_import_response_without_stats():
    """`stats is None`, когда анализ не запускался."""
    d = {
        "ok": True,
        "imported_files": 0,
        "skipped_files": 2,
        "laps_imported": 0,
        "stats": None,
    }
    m = ImportResponse.model_validate(d)
    assert m.stats is None
    assert m.ok is True


def test_import_response_round_trip():
    """JSON-форма не меняется после валидации — ключевой инвариант для
    постановки `response_model=` оркестратором."""
    d = {
        "ok": True,
        "imported_files": 1,
        "skipped_files": 0,
        "laps_imported": 5,
        "stats": {"tracks": 1, "laps": 5, "findings": 2},
    }
    dumped = ImportResponse.model_validate(d).model_dump(mode="json")
    assert dumped == d


# -- LiveStatusResponse (GET /api/live/status) -------------------------------


def test_live_status_response_typical():
    d = {"type": "status", "connected": True, "phase": "green", "active": True}
    m = LiveStatusResponse.model_validate(d)
    assert m.type == "status"
    assert m.connected is True
    assert m.phase == "green"
    assert m.active is True


def test_live_status_response_unknown_phase():
    """`phase_of` фолбэчит на "unknown" — валидируется как обычная строка."""
    d = {"type": "status", "connected": False, "phase": "unknown", "active": False}
    m = LiveStatusResponse.model_validate(d)
    assert m.phase == "unknown"
    assert m.active is False


def test_live_status_response_rejects_wrong_type():
    """`type` защитан Literal["status"] — чужой тип падает, SSE-кадры сюда
    случайно не зайдут."""
    d = {"type": "telemetry", "connected": True, "phase": "green", "active": True}
    with pytest.raises(Exception):
        LiveStatusResponse.model_validate(d)


def test_live_status_response_round_trip():
    d = {"type": "status", "connected": True, "phase": "checkered", "active": False}
    assert LiveStatusResponse.model_validate(d).model_dump(mode="json") == d


# -- AuthLoginResponse (POST /api/auth/login) --------------------------------


def test_auth_login_response():
    d = {"ok": True}
    m = AuthLoginResponse.model_validate(d)
    assert m.ok is True
    assert AuthLoginResponse.model_validate(d).model_dump(mode="json") == d


# -- SyncResponse (POST /api/auth/sync) --------------------------------------


def test_sync_response():
    d = {"ok": True, "cars": 412, "tracks": 380, "profile": True}
    m = SyncResponse.model_validate(d)
    assert m.ok is True
    assert m.cars == 412
    assert m.tracks == 380
    assert m.profile is True
    assert SyncResponse.model_validate(d).model_dump(mode="json") == d


# -- OkResponse (POST /api/auth/logout) --------------------------------------


def test_ok_response():
    d = {"ok": True}
    m = OkResponse.model_validate(d)
    assert m.ok is True
    assert OkResponse.model_validate(d).model_dump(mode="json") == d


# -- AuthStatusResponse (GET /api/auth/status) -------------------------------


def test_auth_status_response_authenticated():
    d = {
        "authenticated": True,
        "email": "driver@example.com",
        "client_id": "abc-123",
        "online": True,
        "last_sync": "2026-07-27T10:00:00+00:00",
    }
    m = AuthStatusResponse.model_validate(d)
    assert m.authenticated is True
    assert m.email == "driver@example.com"
    assert m.client_id == "abc-123"
    assert m.online is True
    assert m.last_sync == "2026-07-27T10:00:00+00:00"


def test_auth_status_response_empty_defaults():
    """Без учётки `settings` отдаёт пустые строки, а флаги — False."""
    d = {
        "authenticated": False,
        "email": "",
        "client_id": "",
        "online": False,
        "last_sync": "",
    }
    m = AuthStatusResponse.model_validate(d)
    assert m.authenticated is False
    assert m.email == ""
    assert m.last_sync == ""
    assert AuthStatusResponse.model_validate(d).model_dump(mode="json") == d


# -- Общий инвариант: все модели — pydantic v2 BaseModel ---------------------


@pytest.mark.parametrize(
    "model",
    [
        ImportResponse,
        AnalyseStats,
        LiveStatusResponse,
        AuthLoginResponse,
        SyncResponse,
        OkResponse,
        AuthStatusResponse,
    ],
)
def test_models_are_pydantic_v2_basemodel(model):
    assert issubclass(model, BaseModel)
    # pydantic v2 API
    assert hasattr(model, "model_validate")
    assert hasattr(model, "model_dump")
