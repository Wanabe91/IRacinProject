"""Pydantic-модели ответов ручек ИИ-инженера (подэтап 1D).

Форма моделей повторяет dict-ответы ручек 1:1, без alias'ов и переименований:
оркестратор ставит `response_model=...`, и JSON на проводе меняться не должен.
SSE-кадры стримов (`engineer_session`, `thread_message`) здесь НЕ описываются —
их опишут вручную в codegen на Этапе 2.
"""

from __future__ import annotations

from pydantic import BaseModel


class AiStatusResponse(BaseModel):
    """`GET /api/ai/status` — `_provider_view() | {"default_question": ...}`.

    `error` есть только при кривом `ai.toml`; в остальных ветках поля
    конфигурации провайдера присутствуют всегда (с дефолтами).
    """

    configured: bool
    kind: str
    model: str
    base_url: str
    max_tool_rounds: int
    key_present: bool
    default_question: str
    error: str | None = None


class SetupItem(BaseModel):
    """Один параметр сетапа из `setups`: REAL `value` может быть NULL."""

    path: str
    raw: str
    value: float | None = None
    unit: str


class SetupResponse(BaseModel):
    """`GET /api/sessions/{session_id}/setup` — плоский сетап сессии."""

    setup: list[SetupItem]


class ThreadMeta(BaseModel):
    """Метаданные треда (колонки `ai_threads` без `dossier`)."""

    id: int
    session_id: int
    provider: str
    model: str
    title: str = ""
    created_at: str


class ThreadMessage(BaseModel):
    """Одна строка истории из `ai_messages` (см. `GET /api/threads/{id}`)."""

    role: str
    content: str
    tool_name: str
    created_at: str


class ThreadDetailResponse(BaseModel):
    """`GET /api/threads/{thread_id}` — метаданные треда + вся история."""

    thread: ThreadMeta
    messages: list[ThreadMessage]


class ThreadRow(BaseModel):
    """Элемент списка тредов для обеих list-ручек.

    `started_at`/`session_type` есть только у трек-кар-руки
    (`/api/tracks/{track_id}/cars/{car_id}/threads`, JOIN с `sessions`);
    у сессионной руки этих колонок нет, поэтому поля опциональны.
    """

    id: int
    session_id: int
    provider: str
    model: str
    title: str = ""
    created_at: str
    message_count: int
    started_at: str | None = None
    session_type: str | None = None
