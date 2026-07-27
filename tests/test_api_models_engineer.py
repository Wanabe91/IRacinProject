"""Валидация Response-моделей ручек ИИ-инженера против типичных dict-ответов.

Подэтап 1D: модели НЕ должны менять JSON-форму ручек — каждый тест строит
словарь по форме, которую реально возвращает `iracing_coach/api.py`, и
проверяет, что `model_validate` проходит без исключений и сохраняет значения.
"""

from __future__ import annotations

from iracing_coach.api_models.engineer import (
    AiStatusResponse,
    SetupItem,
    SetupResponse,
    ThreadDetailResponse,
    ThreadMessage,
    ThreadMeta,
    ThreadRow,
)


# -- GET /api/ai/status ------------------------------------------------------


def test_ai_status_configured():
    """Собранный `_provider_view()` + дефолтный вопрос, без `error`."""
    d = {
        "configured": True,
        "kind": "anthropic",
        "model": "claude-sonnet-4-5",
        "base_url": "https://api.anthropic.com",
        "max_tool_rounds": 8,
        "key_present": True,
        "default_question": "Разбери сессию: что в машине не так.",
    }
    m = AiStatusResponse.model_validate(d)
    assert m.configured is True
    assert m.kind == "anthropic"
    assert m.max_tool_rounds == 8
    assert m.error is None
    assert m.default_question.startswith("Разбери сессию")


def test_ai_status_with_error():
    """Кривой `ai.toml` → ветка с `error` и обнулённой моделью."""
    d = {
        "configured": False,
        "error": "bad toml",
        "kind": "anthropic",
        "model": "",
        "base_url": "",
        "max_tool_rounds": 8,
        "key_present": False,
        "default_question": "Разбери сессию.",
    }
    m = AiStatusResponse.model_validate(d)
    assert m.configured is False
    assert m.error == "bad toml"
    assert m.model == ""


def test_ai_status_roundtrip_keys():
    """JSON-форма на проводе не теряется и не переименовывается: каждый ключ
    входа сохраняется в дампе. Опциональное `error` (sanctioned `| None = None`)
    легитимно доопределяется до None — это не потеря и не переименование."""
    d = {
        "configured": True,
        "kind": "openai",
        "model": "gpt-4o",
        "base_url": "",
        "max_tool_rounds": 4,
        "key_present": False,
        "default_question": "q?",
    }
    m = AiStatusResponse.model_validate(d)
    dumped = m.model_dump()
    assert set(d).issubset(set(dumped))
    assert dumped["max_tool_rounds"] == 4
    assert dumped["model"] == "gpt-4o"
    assert m.error is None


# -- GET /api/sessions/{session_id}/setup ------------------------------------


def test_setup_response():
    """`facts.setup()` — список параметров; `value` (REAL) может быть NULL."""
    d = {
        "setup": [
            {"path": "RF.Pressure", "raw": "26.5", "value": 26.5, "unit": "psi"},
            {"path": "ARB.Rear.Size", "raw": "-", "value": None, "unit": ""},
        ]
    }
    m = SetupResponse.model_validate(d)
    assert len(m.setup) == 2
    assert isinstance(m.setup[0], SetupItem)
    assert m.setup[0].value == 26.5
    assert m.setup[1].value is None
    assert m.setup[1].unit == ""


def test_setup_response_empty():
    """Пустой сетап — фронт предложит `reparse`."""
    m = SetupResponse.model_validate({"setup": []})
    assert m.setup == []


# -- GET /api/threads/{thread_id} --------------------------------------------


def test_thread_detail():
    """Метаданные треда + вся история сообщений."""
    d = {
        "thread": {
            "id": 7,
            "session_id": 42,
            "provider": "anthropic",
            "model": "claude-sonnet-4-5",
            "created_at": "2026-07-27 10:00:00",
        },
        "messages": [
            {"role": "user", "content": "разбери", "tool_name": "",
             "created_at": "2026-07-27 10:00:01"},
            {"role": "assistant", "content": "давай", "tool_name": "",
             "created_at": "2026-07-27 10:00:05"},
            {"role": "tool", "content": "result", "tool_name": "lap_list",
             "created_at": "2026-07-27 10:00:03"},
        ],
    }
    m = ThreadDetailResponse.model_validate(d)
    assert isinstance(m.thread, ThreadMeta)
    assert m.thread.id == 7
    assert m.thread.session_id == 42
    assert len(m.messages) == 3
    assert all(isinstance(msg, ThreadMessage) for msg in m.messages)
    assert m.messages[2].tool_name == "lap_list"


def test_thread_detail_empty_history():
    """Тред без сообщений — валидный случай (только что создан)."""
    d = {
        "thread": {"id": 1, "session_id": 1, "provider": "openai",
                   "model": "gpt-4o", "created_at": "2026-07-27 10:00:00"},
        "messages": [],
    }
    m = ThreadDetailResponse.model_validate(d)
    assert m.messages == []
    assert m.thread.provider == "openai"


# -- GET /api/sessions/{session_id}/threads ----------------------------------
# (и GET /api/tracks/{track_id}/cars/{car_id}/threads — обе дают list[ThreadRow])


def test_session_threads_list():
    """Сессионная рука: `started_at`/`session_type` отсутствуют."""
    rows = [
        {
            "id": 7,
            "session_id": 42,
            "provider": "anthropic",
            "model": "claude-sonnet-4-5",
            "created_at": "2026-07-27 10:00:00",
            "message_count": 5,
        },
    ]
    out = [ThreadRow.model_validate(r) for r in rows]
    assert len(out) == 1
    assert out[0].id == 7
    assert out[0].message_count == 5
    assert out[0].started_at is None
    assert out[0].session_type is None


def test_track_car_threads_list():
    """Трек-кар-рука: JOIN с `sessions` добавляет `started_at`/`session_type`."""
    rows = [
        {
            "id": 7,
            "session_id": 42,
            "provider": "anthropic",
            "model": "claude-sonnet-4-5",
            "created_at": "2026-07-27 10:00:00",
            "started_at": "2026-07-27 09:30:00",
            "session_type": "Practice",
            "message_count": 5,
        },
        {
            "id": 3,
            "session_id": 10,
            "provider": "openai",
            "model": "gpt-4o",
            "created_at": "2026-07-26 18:00:00",
            "started_at": "2026-07-26 17:00:00",
            "session_type": "Race",
            "message_count": 12,
        },
    ]
    out = [ThreadRow.model_validate(r) for r in rows]
    assert len(out) == 2
    assert out[0].started_at == "2026-07-27 09:30:00"
    assert out[0].session_type == "Practice"
    assert out[1].message_count == 12
    assert out[1].session_type == "Race"


def test_thread_row_ignores_extra_fields():
    """`extra='ignore'`: неизвестные колонки (напр. будущий `dossier`) тихо
    отбрасываются, не роняя валидацию."""
    r = {
        "id": 1, "session_id": 1, "provider": "", "model": "",
        "created_at": "2026-07-27 10:00:00", "message_count": 0,
        "dossier": "{...}",  # не выбрано ручкой, но модель должна это пережить
    }
    m = ThreadRow.model_validate(r)
    assert m.id == 1
    assert not hasattr(m, "dossier")
