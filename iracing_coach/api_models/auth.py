"""Response-модели для ручек импорта, live-статуса и auth-группы.

Подэтап 1F плана `AGENTS_Plan/web-typesafety-no-nextjs.md`.

Каждая модель повторяет фактическую dict-форму своей ручки 1:1 — без алиасов и
`alias_generator`, чтобы постановка `response_model=` оркестратором не поменяла
JSON на проводе. Поля взяты из литералов `return {...}` в `iracing_coach/api.py`
и типов исходных значений (`ingest.analyse`, `SyncResult`, `Engine._status_frame`,
`app_settings`).

`extra='ignore'` (default pydantic v2) оставлен: ручки могут добавить в dict
служебное поле, и модель не должна из-за этого падать — но в ответ оно не
вернётся, потому что `response_model` сериализует только описанные поля.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class AnalyseStats(BaseModel):
    """Срез `ingest.analyse(conn)` — `stats = {"tracks", "laps", "findings"}`."""

    tracks: int
    laps: int
    findings: int


class ImportResponse(BaseModel):
    """`POST /api/import` → `import_telemetry`. `stats is None`, если анализ
    не запускался (ничего не импортировано, `force_analyse` выключен,
    `auto_analyse`=False)."""

    ok: bool
    imported_files: int
    skipped_files: int
    laps_imported: int
    stats: AnalyseStats | None = None


class LiveStatusResponse(BaseModel):
    """`GET /api/live/status` → `live_status`. `Engine._status_frame()` всегда
    кладёт `type="status"` и строковую фазу (`phase_of` фолбэчит на "unknown");
    `active` дописывает сама ручка. SSE-кадры `live_stream` здесь не моделируются
    — это отдельный случай для codegen.py на Этапе 2."""

    type: Literal["status"]
    connected: bool
    phase: str
    active: bool


class AuthLoginResponse(BaseModel):
    """`POST /api/auth/login` → `auth_login`. Успех — голое `{ok: true}`;
    срок действия refresh-токена лежит в `settings`, а не в теле ответа.
    Сетевой провал до сюда не доходит — ручка кидает 401."""

    ok: bool


class SyncResponse(BaseModel):
    """`POST /api/auth/sync` → `auth_sync`. Числа машин/трасс и факт обновления
    профиля из `SyncResult`; `matched_*` в ответ не входят."""

    ok: bool
    cars: int
    tracks: int
    profile: bool


class OkResponse(BaseModel):
    """`POST /api/auth/logout` → `auth_logout`. Голое `{ok: true}`."""

    ok: bool


class AuthStatusResponse(BaseModel):
    """`GET /api/auth/status` → `auth_status`. `email`, `client_id`, `last_sync`
    — строки (`settings`default "" / ISO-время); `authenticated` и `online` —
    булевы срезы `webdata_auth`."""

    authenticated: bool
    email: str
    client_id: str
    online: bool
    last_sync: str


class Garage61AuthorizeResponse(BaseModel):
    """`GET /api/garage61/authorize` — URL и state начала OAuth-танца (PKCE).

    `state` возвращается отдельно, чтобы фронт мог показать его при callback
    (дополнительно к серверной сверке в `complete_authorize`). `expires_in`
    PKCE-сессии в ответ не идёт: это внутренняя деталь, фронт просто ждёт
    callback."""

    authorize_url: str
    state: str


class Garage61StatusResponse(BaseModel):
    """`GET /api/garage61/status` — состояние входа для фронта.

    `authenticated` и `online` — булевы срезы `garage61_auth` (как у iRacing);
    `client_id`/`redirect_uri` — строки из настроек (показывают, что приложение
    сконфигурировано)."""

    authenticated: bool
    client_id: str
    redirect_uri: str
    online: bool


class Garage61CredentialsResponse(BaseModel):
    """`PUT /api/garage61/credentials` — первичная настройка OAuth-приложения.

    Сохраняет `client_id`/`redirect_uri` в settings (не секреты) и
    `client_secret` в keyring. Это precondition для `/api/garage61/authorize`:
    без `client_id` он падает с 422. `secret_present` — флаг для UI, что
    приложение сконфигурировано (зеркало `key_present` у провайдера)."""

    saved: bool
    secret_present: bool
