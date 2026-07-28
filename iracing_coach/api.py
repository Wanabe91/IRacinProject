"""HTTP-слой: JSON для дашборда и отдача статики.

Бэкенд пишется набело и переживёт замену фронта: на первом этапе к нему
подключён голый HTML для проверки цифр, дальше — свёрстанный дашборд.
"""

from __future__ import annotations

import asyncio
import json
import logging
import queue
import sqlite3
import threading
import html as _html
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, profile as profile_mod, settings as app_settings
from .ai import config as ai_config, dossier as ai_dossier, engineer, store, title as ai_title
from .ai.facts import FactsError, SessionFacts
from .ai.provider import LlmProvider, Message, ProviderError
from .metrics import ideal_lap_time, per_turn_delta, per_turn_durations
from .realtime import source as live_source
from .realtime.engine import Engine
from .traces import read_trace
from .turns import Turn
from .webdata import auth as webdata_auth
from .garage61 import auth as garage61_auth
from .api_models import (
    # 1A — метрики и трассировки
    LapDetailResponse, LapTraceResponse, CompareResponse, IdealLapResponse,
    # 1B — сессии и каталоги
    SessionRow, LapRow, CatalogCarRow, CatalogTrackRow, TurnRow,
    # 1C — повороты и заметки
    TurnResponse, TurnNoteRow, DeletedResponse,
    # 1D — AI-инженер
    AiStatusResponse, SetupResponse, ThreadDetailResponse, ThreadRow,
    # 1E — настройки и профиль
    SettingsResponse, ProviderSaveResponse, ProviderKeyDeleteResponse,
    ProviderTestResponse, AppSettingsSaveResponse, PathValidationResponse,
    ProfileResponse,
    # 1F — auth, live, импорт
    ImportResponse, LiveStatusResponse, AuthLoginResponse, SyncResponse,
    OkResponse, AuthStatusResponse,
    # Этап 1 Garage61 — авторизация
    Garage61AuthorizeResponse, Garage61StatusResponse,
    Garage61CredentialsResponse,
)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

log = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Сказать про расхождение схемы на старте, а не на первом запросе.

    Отказаться подниматься нельзя: базы может ещё не быть — дашборд имеют право
    открыть до первого импорта. Поэтому громко пишем в лог, а сами запросы
    получат 500 с тем же текстом.
    """
    conn = db.connect(db.DEFAULT_DB_PATH, ensure_schema=False)
    try:
        db.check_version(conn)
    except db.SchemaVersionError as exc:
        log.error("схема базы %s непригодна: %s", db.DEFAULT_DB_PATH, exc)
    finally:
        conn.close()
    sync_task = asyncio.create_task(_periodic_sync())
    try:
        yield
    finally:
        sync_task.cancel()
        try:
            await sync_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="iRacing Coach", docs_url="/api/docs", lifespan=_lifespan)

# Сжатие всего, что отдаёт приложение: Vue (162 КБ -> ~58), шрифты woff2 почти
# не жмутся (уже сжаты), а вот HTML и JSON — заметно. GZipMiddleware из Starlette
# сам смотрит `Accept-Encoding` и размер (>minimum_size=500 байт), так что мелкие
# ответы не трогает.
app.add_middleware(GZipMiddleware, minimum_size=500)


# -- кэш статики --------------------------------------------------------------
#
# `/static/*` (Vue, шрифты, будущие base.css/app.js) отдаётся как
# `public, max-age=86400, must-revalidate`: сутки браузер берёт файл из диска,
# затем ОБЯЗАТ переспросить — Starlette's StaticFiles сам отдаёт 304 на
# If-None-Match/If-Modified-Since, так что переспрос копеечный. `immutable` не
# ставим намеренно: у нас нет ни шага сборки, ни версионирования в URL, и
# `immutable` означало бы, что правка base.css/app.js не видна пользователю
# годами без Ctrl+F5. Сутки — компромисс между экономией трафика (Vue 162 КБ
# не летит при каждом заходе на страницу) и скоростью подхвата правок статики.
# HTML-страницы живут под `no-cache` (`_REVALIDATE`), так что навигационные
# изменения видны мгновенно — это стережёт test_pages_are_revalidated_by_browser.
_STATIC_CACHE = {"cache-control": "public, max-age=86400, must-revalidate"}


@app.middleware("http")
async def _cache_static(request: Request, call_next):
    response: Response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers.update(_STATIC_CACHE)
    return response


# -- шлюз аутентификации ------------------------------------------------------
#
# Локальный дашборд (импорт/анализ/сравнение) работает целиком на кэше
# SQLite+Parquet и не требует учётки iRacing — гейт остаётся только на
# действиях, которым нужен живой онлайн-клиент (`/api/auth/sync`). `api.py`
# импортирует только `webdata.auth` — `has_credentials` не тянет
# `iracingdataapi`, поэтому SDK на импорте не подгружается (Инвариант).


def require_auth() -> None:
    """Зависимость для онлайн-ручек: без учётки — 401 с диагностикой."""
    if not webdata_auth.has_credentials():
        raise HTTPException(401, "нужен вход в аккаунт iRacing")


def _background_sync() -> None:
    """Фоновая синхронизация после входа. Ошибки глушим — вход уже состоялся,
    дашборд работает на локальных данных, sync — не блокирующий."""
    from .webdata import sync as webdata_sync
    live = webdata_auth.client()
    if live is None:
        return
    try:
        webdata_sync.sync(live)
    except Exception:  # noqa: BLE001 — фоновый sync не должен ничего ронять
        log.exception("фоновая синхронизация после входа не удалась")


#: Интервал периодической синхронизации кэша iRacing (сек). 60 — по запросу:
#: профиль (недавние гонки, iRating) не должен устаревать без ручных действий.
#: ВНИМАНИЕ: полный sync — ~8 вызовов iRacing за цикл, и каталог машин/трасс
#: (почти статичный) перечитывается и перезаписывается каждый тик. При лимитах
#: API увеличь интервал или сузь таймер до профиля (каталог — на входе/вручную).
_SYNC_INTERVAL_S = 60.0


async def _periodic_sync() -> None:
    """Периодическая синхронизация кэша iRacing по таймеру.

    Запускает полный `_background_sync` каждые `_SYNC_INTERVAL_S` сек. Нет
    учётки или сеть легла — `_background_sync` сам пропустит цикл и ничего не
    роняет. Выполняется в отдельном потоке (`asyncio.to_thread`): sync —
    блокирующий HTTP+sqlite, иначе он стопорил бы event loop на каждом тике.
    """
    while True:
        await asyncio.to_thread(_background_sync)
        await asyncio.sleep(_SYNC_INTERVAL_S)


@contextmanager
def _conn() -> Iterator[sqlite3.Connection]:
    """Соединение на запрос, гарантированно закрытое.

    Штатный контекст-менеджер sqlite3 завершает транзакцию, но соединение не
    закрывает — на каждом запросе утекал бы хэндл, и база оставалась бы
    заблокированной для импорта.

    Схему здесь не создаём и не мигрируем (это блокировка записи на каждый
    запрос), но версию проверяем: иначе устаревшая база отвечает
    `OperationalError` из середины запроса, и наружу это выглядит как отсутствие
    данных, а не как поломка.
    """
    conn = db.connect(db.DEFAULT_DB_PATH, ensure_schema=False)
    try:
        db.check_version(conn)
        yield conn
    except db.SchemaVersionError as exc:
        raise HTTPException(500, str(exc)) from exc
    finally:
        conn.close()


def _rows(query: str, params: tuple = ()) -> list[dict]:
    with _conn() as conn:
        return [dict(row) for row in conn.execute(query, params).fetchall()]


def _turns_of(conn: sqlite3.Connection, track_id: int, car_id: int) -> list[Turn]:
    return [
        Turn(
            row["turn_no"], row["start_pct"], row["apex_pct"], row["end_pct"],
            row["direction"], row["radius_m"],
        )
        for row in conn.execute(
            "SELECT * FROM turns WHERE track_id = ? AND car_id = ? ORDER BY turn_no",
            (track_id, car_id),
        )
    ]


@app.get("/api/sessions", response_model=list[SessionRow])
def sessions() -> list[dict]:
    return _rows(
        "SELECT s.id, s.session_type, s.started_at, t.display_name AS track,"
        " t.id AS track_id, c.screen_name AS car, c.id AS car_id,"
        " COUNT(l.id) AS laps, MIN(CASE WHEN l.is_clean THEN l.lap_time END) AS best"
        " FROM sessions s"
        " JOIN tracks t ON t.id = s.track_id"
        " JOIN cars c ON c.id = s.car_id"
        " LEFT JOIN laps l ON l.session_id = s.id"
        " GROUP BY s.id ORDER BY s.started_at DESC, s.id DESC"
    )


class ImportRequest(BaseModel):
    path: str | None = None
    force_analyse: bool = False


@app.post("/api/import", response_model=ImportResponse)
def import_telemetry(body: ImportRequest | None = None) -> dict:
    """Импорт файлов телеметрии (.ibt) из папки телеметрии в базу данных."""
    from . import ingest

    path_override = body.path if body and body.path else ""
    if path_override:
        source = Path(path_override)
    else:
        source = app_settings.telemetry_dir()

    if not source.exists():
        raise HTTPException(
            400, f"папка телеметрии не найдена: {source}. Проверьте путь в /settings"
        )

    conn = db.connect(db.DEFAULT_DB_PATH)
    try:
        results = (
            [ingest.import_file(conn, source)]
            if source.is_file()
            else ingest.import_directory(conn, source)
        )
        imported = [r for r in results if not r.skipped]
        skipped = [r for r in results if r.skipped]

        # Автоматический пересчёт анализа и reparse при каждом вызове импорта
        stats = ingest.analyse(conn)
        ingest.reparse(conn)
    finally:
        conn.close()

    return {
        "ok": True,
        "imported_files": len(imported),
        "skipped_files": len(skipped),
        "laps_imported": sum(r.laps_imported for r in imported),
        "stats": stats,
    }



@app.get("/api/sessions/{session_id}/laps", response_model=list[LapRow])
def session_laps(session_id: int) -> list[dict]:
    laps = _rows(
        "SELECT id, lap_no, lap_time, duration_s, is_clean, is_valid, is_out_lap,"
        " is_in_lap, incidents, fuel_used FROM laps"
        " WHERE session_id = ? ORDER BY lap_no",
        (session_id,),
    )
    if not laps:
        raise HTTPException(404, "сессия не найдена")
    return laps


@app.get("/api/catalog/cars", response_model=list[CatalogCarRow])
def catalog_cars() -> list[dict]:
    """Каталог машин из кэша. Пусто — ещё не синхронизировано, это не ошибка."""
    return _rows(
        "SELECT ir_car_id, dirpath, name, category FROM catalog_cars ORDER BY name"
    )


@app.get("/api/catalog/tracks", response_model=list[CatalogTrackRow])
def catalog_tracks() -> list[dict]:
    """Каталог трасс из кэша (метаданные + базовый URL карты)."""
    return _rows(
        "SELECT ir_track_id, dirpath, name, config, category, length_km, corners,"
        " map_base FROM catalog_tracks ORDER BY name, config"
    )


@app.get("/api/laps/{lap_id}", response_model=LapDetailResponse)
def lap_detail(lap_id: int) -> dict:
    with _conn() as conn:
        lap = conn.execute(
            "SELECT l.*, s.track_id, s.car_id, t.length_m, t.display_name AS track"
            " FROM laps l JOIN sessions s ON s.id = l.session_id"
            " JOIN tracks t ON t.id = s.track_id WHERE l.id = ?",
            (lap_id,),
        ).fetchone()
        if lap is None:
            raise HTTPException(404, "круг не найден")

        metrics = {
            row["key"]: row["value"]
            for row in conn.execute(
                "SELECT key, value FROM lap_metrics WHERE lap_id = ?", (lap_id,)
            )
        }
        findings = [
            dict(row)
            for row in conn.execute(
                "SELECT f.rule_key, f.severity, f.time_loss_s, f.message, tu.turn_no"
                " FROM findings f LEFT JOIN turns tu ON tu.id = f.turn_id"
                " WHERE f.lap_id = ? ORDER BY f.time_loss_s DESC",
                (lap_id,),
            )
        ]
        # Эталон для сравнения по умолчанию: community приоритетнее best
        # (он быстрее и полезнее для обучения — см. решение проектной сессии).
        # lap_id NULL для community — чужой круг не лежит в laps; фронт различает
        # источник по reference_kind. Если обоих видов нет — None/None, фронт
        # покажет «эталон не выбран».
        ref_row = conn.execute(
            "SELECT kind, lap_id FROM refs WHERE track_id = ? AND car_id = ?"
            " AND kind IN ('community', 'best')"
            " ORDER BY CASE kind WHEN 'community' THEN 0 ELSE 1 END LIMIT 1",
            (lap["track_id"], lap["car_id"]),
        ).fetchone()
        if ref_row is None:
            reference_lap_id = None
            reference_kind = None
        else:
            reference_lap_id = (
                int(ref_row["lap_id"]) if ref_row["lap_id"] is not None else None
            )
            reference_kind = ref_row["kind"]

        track_map = None
        map_row = conn.execute(
            "SELECT ct.map_base, ct.map_layers FROM tracks t"
            " JOIN catalog_tracks ct ON ct.ir_track_id = t.ir_track_id"
            " WHERE t.id = ? AND t.ir_track_id != 0",
            (lap["track_id"],),
        ).fetchone()
        if map_row and map_row["map_base"]:
            track_map = {
                "base": map_row["map_base"],
                "layers": json.loads(map_row["map_layers"] or "{}"),
            }

    return {
        "lap": dict(lap),
        "metrics": metrics,
        "findings": findings,
        "reference_lap_id": reference_lap_id,
        "reference_kind": reference_kind,
        "track_map": track_map,
    }


@app.get("/api/laps/{lap_id}/trace", response_model=LapTraceResponse)
def lap_trace(lap_id: int, channels: str = "Speed,Throttle,Brake,SteeringWheelAngle") -> dict:
    with _conn() as conn:
        row = conn.execute("SELECT trace_path FROM laps WHERE id = ?", (lap_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "круг не найден")

    trace = read_trace(row["trace_path"])
    wanted = [name for name in channels.split(",") if name in trace]
    return {
        "dist_pct": trace["dist_pct"].tolist(),
        "t": trace["t"].tolist(),
        "channels": {name: trace[name].tolist() for name in wanted},
    }


@app.get("/api/tracks/{track_id}/cars/{car_id}/turns", response_model=list[TurnRow])
def track_turns(track_id: int, car_id: int) -> list[dict]:
    """Разметка поворотов связки трасса+машина: у каждой машины она своя."""
    return _rows(
        "SELECT * FROM turns WHERE track_id = ? AND car_id = ? ORDER BY turn_no",
        (track_id, car_id),
    )


class TurnEdit(BaseModel):
    """Что можно поправить в повороте руками. Пустые поля не трогаем."""

    start_pct: float | None = None
    apex_pct: float | None = None
    end_pct: float | None = None
    direction: str | None = None


@app.patch("/api/tracks/{track_id}/cars/{car_id}/turns/{turn_no}", response_model=TurnResponse)
def edit_turn(track_id: int, car_id: int, turn_no: int, edit: TurnEdit) -> dict:
    """Ручная правка границ поворота.

    Ставит `source='manual'` — после этого авторазметка (`ensure_turns`) поворот
    не трогает. Метрики и подсказки правка не пересчитывает: она меняет опорную
    ось, и обновлять findings на месте здесь неправильно — это делает отдельный
    прогон `analyse` (CLI `iracing-coach analyse`).
    """
    fields = edit.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(422, "нет полей для изменения")
    for key in ("start_pct", "apex_pct", "end_pct"):
        if key in fields and not 0.0 <= fields[key] < 1.0:
            raise HTTPException(422, f"{key} должно быть в [0, 1)")
    if "direction" in fields and fields["direction"] not in ("L", "R"):
        raise HTTPException(422, "direction должно быть 'L' или 'R'")

    # Ключи берутся из полей модели, а не из запроса, поэтому подстановка их имён
    # в SQL безопасна; значения по-прежнему параметризованы.
    assignments = ", ".join(f"{key} = ?" for key in fields)
    params = [*fields.values(), track_id, car_id, turn_no]
    with _conn() as conn:
        cursor = conn.execute(
            f"UPDATE turns SET {assignments}, source = 'manual'"
            " WHERE track_id = ? AND car_id = ? AND turn_no = ?",
            params,
        )
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(404, "поворот не найден")
        row = conn.execute(
            "SELECT * FROM turns WHERE track_id = ? AND car_id = ? AND turn_no = ?",
            (track_id, car_id, turn_no),
        ).fetchone()
    return dict(row)


def _turn_id(conn: sqlite3.Connection, track_id: int, car_id: int, turn_no: int) -> int:
    """Внутренний id поворота по адресу трасса+машина+номер, или 404."""
    row = conn.execute(
        "SELECT id FROM turns WHERE track_id = ? AND car_id = ? AND turn_no = ?",
        (track_id, car_id, turn_no),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "поворот не найден")
    return int(row["id"])


class TurnNote(BaseModel):
    """Текст заметки к повороту."""

    note: str


_NOTES = "/api/tracks/{track_id}/cars/{car_id}/turns/{turn_no}/notes"


@app.get(_NOTES, response_model=list[TurnNoteRow])
def list_turn_notes(track_id: int, car_id: int, turn_no: int) -> list[dict]:
    """Заметки пилота по повороту, в порядке добавления."""
    with _conn() as conn:
        turn_id = _turn_id(conn, track_id, car_id, turn_no)
        return [
            dict(row)
            for row in conn.execute(
                "SELECT id, note, created_at FROM turn_notes WHERE turn_id = ?"
                " ORDER BY created_at, id",
                (turn_id,),
            )
        ]


@app.post(_NOTES, response_model=TurnNoteRow)
def add_turn_note(track_id: int, car_id: int, turn_no: int, body: TurnNote) -> dict:
    """Добавить заметку к повороту. На метрики и подсказки не влияет."""
    note = body.note.strip()
    if not note:
        raise HTTPException(422, "заметка пустая")
    with _conn() as conn:
        turn_id = _turn_id(conn, track_id, car_id, turn_no)
        cursor = conn.execute(
            "INSERT INTO turn_notes (turn_id, note) VALUES (?, ?)", (turn_id, note)
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, note, created_at FROM turn_notes WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    return dict(row)


@app.delete(_NOTES + "/{note_id}", response_model=DeletedResponse)
def delete_turn_note(track_id: int, car_id: int, turn_no: int, note_id: int) -> dict:
    """Удалить одну заметку. Привязку к повороту проверяем, чтобы чужую не снести."""
    with _conn() as conn:
        turn_id = _turn_id(conn, track_id, car_id, turn_no)
        cursor = conn.execute(
            "DELETE FROM turn_notes WHERE id = ? AND turn_id = ?", (note_id, turn_id)
        )
        conn.commit()
        if cursor.rowcount == 0:
            raise HTTPException(404, "заметка не найдена")
    return {"deleted": note_id}


@app.get("/api/compare", response_model=CompareResponse)
def compare(lap: int, reference: int | str | None = None) -> dict:
    """Дельта круга к эталону: кривая по дистанции и разложение по поворотам.

    ``reference``:
    * ``int`` — lap_id локального круга (обратная совместимость); эталон
      читается из ``laps``, но ``reference_kind`` всегда ``'best'`` — lap_id
      ссылается на локальный круг;
    * ``'best'`` / ``'community'`` — готовый эталон из ``refs`` (R6: чтение только
      из ``refs``, без laps-join), выбранный по виду;
    * ``None`` — дефолт к ``'best'`` (обратная совместимость: ``compare`` без
      параметра работает против локального best).
    """
    if isinstance(reference, str) and reference not in ("best", "community"):
        raise HTTPException(422, "reference должен быть int, 'best' или 'community'")

    with _conn() as conn:
        target = conn.execute(
            "SELECT l.id, l.duration_s, l.lap_time, l.trace_path, s.track_id, s.car_id"
            " FROM laps l JOIN sessions s ON s.id = l.session_id WHERE l.id = ?",
            (lap,),
        ).fetchone()
        if target is None:
            raise HTTPException(404, "круг не найден")

        if isinstance(reference, int):
            # Явно указанный lap_id — локальный эталон, читаем из laps (как раньше).
            ref = conn.execute(
                "SELECT id, duration_s, lap_time, trace_path FROM laps WHERE id = ?",
                (reference,),
            ).fetchone()
            if ref is None:
                raise HTTPException(404, "эталонный круг не найден")
            reference_kind = "best"
            reference_lap_id: int | None = int(ref["id"])
            ref_trace_path = ref["trace_path"]
            ref_lap_time = float(ref["lap_time"])
            ref_duration = float(ref["duration_s"])
        else:
            # Строка ('best'/'community') или None (→ 'best'): эталон из refs.
            kind = reference or "best"
            row = conn.execute(
                "SELECT lap_id, trace_path, lap_time, duration_s FROM refs"
                " WHERE track_id = ? AND car_id = ? AND kind = ?",
                (target["track_id"], target["car_id"], kind),
            ).fetchone()
            if row is None:
                raise HTTPException(404, f"эталон {kind} ещё не выбран")
            reference_kind = kind
            reference_lap_id = int(row["lap_id"]) if row["lap_id"] is not None else None
            ref_trace_path = row["trace_path"]
            
            ref_lap_time_val = row["lap_time"]
            ref_duration_val = row["duration_s"]
            if (ref_lap_time_val is None or ref_duration_val is None) and reference_lap_id is not None:
                ref_lap = conn.execute(
                    "SELECT lap_time, duration_s FROM laps WHERE id = ?",
                    (reference_lap_id,),
                ).fetchone()
                if ref_lap:
                    if ref_lap_time_val is None and ref_lap["lap_time"] is not None:
                        ref_lap_time_val = ref_lap["lap_time"]
                    if ref_duration_val is None and ref_lap["duration_s"] is not None:
                        ref_duration_val = ref_lap["duration_s"]

            ref_lap_time = float(ref_lap_time_val) if ref_lap_time_val is not None else 0.0
            ref_duration = float(ref_duration_val) if ref_duration_val is not None else 0.0

        turns = _turns_of(conn, target["track_id"], target["car_id"])

    lap_trace_data = read_trace(target["trace_path"])
    ref_trace_data = read_trace(ref_trace_path)
    curve = lap_trace_data["t"] - ref_trace_data["t"]
    durations = per_turn_durations(lap_trace_data, turns, target["duration_s"])
    deltas = per_turn_delta(
        lap_trace_data, ref_trace_data, turns, target["duration_s"], ref_duration
    )

    return {
        "lap_id": target["id"],
        "reference_lap_id": reference_lap_id,
        "reference_kind": reference_kind,
        "lap_time": target["lap_time"],
        "reference_time": ref_lap_time,
        # Дельта считается от линии до линии. На первом круге гонки официальное
        # время включает ещё и старт с решётки, поэтому отдаём обе величины —
        # иначе разница чисел на экране не сойдётся с показанным отставанием.
        "lap_duration": target["duration_s"],
        "reference_duration": ref_duration,
        "total_delta": target["duration_s"] - ref_duration,
        "dist_pct": lap_trace_data["dist_pct"].tolist(),
        "delta": curve.tolist(),
        "per_turn": [
            {
                "turn_no": number,
                "lap_s": durations.get(number),
                "delta_s": value,
            }
            for number, value in sorted(deltas.items())
        ],
    }


@app.get("/api/laps/{lap_id}/ideal", response_model=IdealLapResponse)
def lap_ideal(lap_id: int, scope: str = "all", include_community: bool = True) -> dict:
    """Идеальный круг для трассы+машины этого круга.

    Собирается из лучших участков чистых кругов (см. `ideal_lap_time`). Охват
    задаётся параметром, чтобы UI мог переключать «вся история» / «эта сессия»,
    ничего не пересохраняя:

    * `scope=all`     — все чистые круги связки трасса+машина;
    * `scope=session` — только чистые круги той же сессии.

    При `scope=all` и `include_community=true` (по умолчанию) выборка
    расширяется community-кругами Garage61 связки: идеал собирается из лучшего
    сектора по всей выборке, источник каждого сектора помечается
    `source_kind` ('local'/'community'). `scope=session` community не включает:
    эти круги не привязаны к локальной сессии.

    Грязные круги в выборку не берём: срезка или вылет способны подарить участку
    недостижимое время, и идеал перестанет быть ориентиром.
    """
    if scope not in ("all", "session"):
        raise HTTPException(400, "scope должен быть all или session")

    with _conn() as conn:
        target = conn.execute(
            "SELECT l.session_id, s.track_id, s.car_id FROM laps l"
            " JOIN sessions s ON s.id = l.session_id WHERE l.id = ?",
            (lap_id,),
        ).fetchone()
        if target is None:
            raise HTTPException(404, "круг не найден")

        query = (
            "SELECT l.id, l.lap_time, l.duration_s, l.trace_path FROM laps l"
            " JOIN sessions s ON s.id = l.session_id"
            " WHERE s.track_id = ? AND s.car_id = ? AND l.is_clean = 1"
        )
        params: list[object] = [target["track_id"], target["car_id"]]
        if scope == "session":
            query += " AND l.session_id = ?"
            params.append(target["session_id"])
        local_rows = conn.execute(query + " ORDER BY l.id", params).fetchall()

        # Community-круги — только для scope='all': они не привязаны к локальной
        # сессии, и в scope='session' их включать бессмысленно. include_community=False
        # возвращает прежнее поведение — идеал только по своим кругам.
        community_rows: list = []
        if include_community and scope == "all":
            community_rows = conn.execute(
                "SELECT id, lap_time, duration_s, trace_path, driver_name"
                " FROM community_laps"
                " WHERE track_id = ? AND car_id = ? ORDER BY lap_time ASC",
                (target["track_id"], target["car_id"]),
            ).fetchall()

        turns = _turns_of(conn, target["track_id"], target["car_id"])

    if not local_rows:
        # Своих кругов нет → идеалу не из чего собираться. Community не "мой"
        # реальный круг, поэтому 404 остаётся семантически верным.
        raise HTTPException(404, "нет чистых кругов для идеала")

    all_rows = list(local_rows) + list(community_rows)
    samples = [(read_trace(row["trace_path"]), float(row["duration_s"])) for row in all_rows]
    ideal_time, segments = ideal_lap_time(samples, turns)
    points = samples[0][0]["dist_pct"].size

    # Лучший реальный круг — только по local_rows: community не "мой" круг, и
    # сравнивать достижимый резерв с чужим временем неправильно. Разница
    # «лучший реальный − идеальный» и есть резерв: время, которое пилот уже
    # показывал, но в разных кругах.
    best_position = min(range(len(local_rows)), key=lambda i: local_rows[i]["duration_s"])
    best_duration = float(local_rows[best_position]["duration_s"])

    n_local = len(local_rows)
    out_segments = []
    for seg in segments:
        if seg.source < n_local:
            src_row = local_rows[seg.source]
            source_kind = "local"
            source_driver = ""
        else:
            comm_idx = seg.source - n_local
            src_row = community_rows[comm_idx]
            source_kind = "community"
            source_driver = src_row["driver_name"]
        out_segments.append({
            "turn_no": seg.turn_no,
            "start_pct": seg.start_idx / points,
            "duration_s": seg.duration_s,
            "source_lap_id": int(src_row["id"]),
            "source_kind": source_kind,
            "source_driver": source_driver,
        })

    return {
        "scope": scope,
        "lap_count": len(local_rows),
        "ideal_time": ideal_time,
        "best_real_duration": best_duration,
        "best_real_lap_id": int(local_rows[best_position]["id"]),
        "gain_available": best_duration - ideal_time,
        "included_community": bool(community_rows),
        "segments": out_segments,
    }


# -- ИИ-инженер --------------------------------------------------------------
#
# Слой строго надстроечный: конкретные реализации провайдеров сюда не
# импортируются, `build_provider` тянет их лениво. Стриминговые ручки собирают
# досье и создают тред до старта стрима, а на время ответа держат одно читающее
# соединение (закрывается в `finally` генератора). Провайдер не настроен —
# аккуратная JSON-ошибка ещё до открытия стрима.


class EngineerAsk(BaseModel):
    """Вопрос инженеру. Пусто — берётся вопрос по умолчанию (общий разбор)."""

    question: str = ""


def _provider_or_error() -> tuple[ai_config.AiConfig, object]:
    """Конфиг и собранный провайдер, либо HTTP-ошибка до открытия стрима."""
    try:
        cfg = ai_config.load()
    except ProviderError as exc:
        raise HTTPException(503, str(exc)) from exc
    if cfg is None:
        raise HTTPException(503, "ИИ-инженер не настроен — задай провайдера в /settings")
    try:
        return cfg, ai_config.build_provider(cfg)
    except ProviderError as exc:
        raise HTTPException(503, str(exc)) from exc


def _open_reading_conn() -> sqlite3.Connection:
    """Читающее соединение для стрима: живёт дольше тела ручки, поэтому не через
    `_conn()`. `check_same_thread=False` — генератор крутится в потоке пула."""
    conn = db.connect(db.DEFAULT_DB_PATH, ensure_schema=False, check_same_thread=False)
    try:
        db.check_version(conn)
    except db.SchemaVersionError as exc:
        conn.close()
        raise HTTPException(500, str(exc)) from exc
    return conn


def _sse(payload: dict) -> str:
    """Один кадр SSE. `ensure_ascii=False` — в тексте кириллица."""
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _tool_frame(event: engineer.ToolInvoked) -> dict:
    """Кадр активности инструмента: только имя и аргументы. Сырой результат
    остаётся на бэкенде — модели он нужен, дашборду нет."""
    return {"type": "tool", "name": event.name, "arguments": event.arguments}


def _name_thread(
    conn: sqlite3.Connection,
    provider: LlmProvider,
    thread_id: int,
    messages: Sequence[Message],
) -> str:
    """Назвать тред по теме ответа; пустая строка — назвать не вышло.

    Проверка «уже названо» здесь не дублирует ту, что в `store.set_title`: там
    она бережёт записанное имя, тут — лишний вызов модели на каждом дозапросе.
    Тема считается один раз, по первому разбору.
    """
    row = conn.execute("SELECT title FROM ai_threads WHERE id = ?", (thread_id,)).fetchone()
    if row is None or row["title"]:
        return ""
    answer = next(
        (m.text for m in reversed(messages) if m.role == "assistant" and m.text.strip()),
        "",
    )
    name = ai_title.compose(provider, answer)
    if name:
        store.set_title(conn, thread_id, name)
    return name


def _engineer_stream(
    conn: sqlite3.Connection,
    thread_id: int,
    events: Iterator[engineer.EngineerEvent],
    save_from: int,
    provider: LlmProvider,
) -> Iterator[str]:
    """Перевести события инженера в кадры SSE, на `Done` сохранить новый хвост.

    Широкий `except` намеренный: обрыв посреди ответа (таймаут, лимит, разрыв
    провайдера) отдаём кадром `error` — остальной дашборд остаётся жив, а не
    падает 500. Соединение закрывается в любом случае.
    """
    try:
        for event in events:
            if isinstance(event, engineer.Say):
                yield _sse({"type": "text", "text": event.text})
            elif isinstance(event, engineer.ToolInvoked):
                yield _sse(_tool_frame(event))
            elif isinstance(event, engineer.Truncated):
                yield _sse({"type": "truncated", "rounds": event.rounds})
            elif isinstance(event, engineer.Done):
                store.save_messages(conn, thread_id, event.messages[save_from:])
                yield _sse({"type": "done", "thread_id": thread_id})
                # Имя треда считается ПОСЛЕ `done`: это ещё один поход к модели,
                # и до него ответ уже дорисован. Иначе готовый разбор лишнюю
                # секунду висит под спиннером ради подписи в списке слева.
                name = _name_thread(conn, provider, thread_id, event.messages)
                if name:
                    yield _sse({"type": "title", "thread_id": thread_id, "title": name})
    except Exception as exc:  # noqa: BLE001 — обрыв стрима не должен ронять сервер
        log.exception("сбой стрима инженера (тред %s)", thread_id)
        yield _sse({"type": "error", "detail": str(exc)})
    finally:
        conn.close()


@app.get("/api/ai/status", response_model=AiStatusResponse)
def ai_status() -> dict:
    """Настроен ли инженер и чем. Фронт по этому решает, что рисовать.

    Сюда же едет дефолтный вопрос: первый ход треда собирается из досье и его,
    а в истории диалога такой вопрос показывать нечего — он не пилотский. Чтобы
    фронт мог его отличить, текст отдаётся отсюда, а не дублируется в разметке.
    """
    return _provider_view() | {"default_question": engineer.DEFAULT_QUESTION}


@app.get("/api/sessions/{session_id}/setup", response_model=SetupResponse)
def session_setup(session_id: int) -> dict:
    """Плоский сетап сессии. Пустой список ⇒ фронт предложит `reparse`."""
    with _conn() as conn:
        try:
            facts = SessionFacts(conn, session_id)
        except FactsError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"setup": facts.setup()}


@app.post("/api/sessions/{session_id}/engineer")
def engineer_session(session_id: int, body: EngineerAsk | None = None) -> StreamingResponse:
    """Новый разбор сессии: досье + тред создаются до стрима, ответ идёт SSE."""
    question = (body.question if body else "").strip()
    cfg, provider = _provider_or_error()
    conn = _open_reading_conn()
    try:
        facts = SessionFacts(conn, session_id)
        doss = ai_dossier.build(facts)  # материализует агрегаты до старта стрима
        dossier_text = ai_dossier.render(doss)
        thread_id = store.create_thread(conn, session_id, provider.name, provider.model, doss)
    except FactsError as exc:
        conn.close()
        raise HTTPException(404, str(exc)) from exc
    except Exception:
        conn.close()
        raise

    events = engineer.run(provider, facts, dossier_text, question or None, cfg.max_tool_rounds)
    # Первый разбор сохраняем целиком (в т.ч. первую строку user с досье).
    return StreamingResponse(
        _engineer_stream(conn, thread_id, events, save_from=0, provider=provider),
        media_type="text/event-stream",
    )


@app.post("/api/threads/{thread_id}/messages")
def thread_message(thread_id: int, body: EngineerAsk) -> StreamingResponse:
    """Дозапрос по треду: история сплющивается, сохраняется только новый хвост."""
    question = (body.question or "").strip()
    if not question:
        raise HTTPException(422, "вопрос пустой")
    cfg, provider = _provider_or_error()
    conn = _open_reading_conn()
    try:
        thread = conn.execute(
            "SELECT id, session_id FROM ai_threads WHERE id = ?", (thread_id,)
        ).fetchone()
        if thread is None:
            raise HTTPException(404, "тред не найден")
        facts = SessionFacts(conn, int(thread["session_id"]))
        history = store.load_history(conn, thread_id)
    except HTTPException:
        conn.close()
        raise
    except FactsError as exc:
        conn.close()
        raise HTTPException(404, str(exc)) from exc
    except Exception:
        conn.close()
        raise

    events = engineer.continue_thread(provider, facts, history, question, cfg.max_tool_rounds)
    # Старую историю не переписываем — сохраняем только новый хвост.
    return StreamingResponse(
        _engineer_stream(conn, thread_id, events, save_from=len(history), provider=provider),
        media_type="text/event-stream",
    )


@app.get("/api/threads/{thread_id}", response_model=ThreadDetailResponse)
def get_thread(thread_id: int) -> dict:
    """Метаданные треда и вся история сообщений."""
    with _conn() as conn:
        thread = conn.execute(
            "SELECT id, session_id, provider, model, created_at FROM ai_threads WHERE id = ?",
            (thread_id,),
        ).fetchone()
        if thread is None:
            raise HTTPException(404, "тред не найден")
        messages = [
            dict(row)
            for row in conn.execute(
                "SELECT role, content, tool_name, created_at FROM ai_messages"
                " WHERE thread_id = ? ORDER BY id",
                (thread_id,),
            )
        ]
    return {"thread": dict(thread), "messages": messages}


@app.get("/api/sessions/{session_id}/threads", response_model=list[ThreadRow])
def list_session_threads(session_id: int) -> list[dict]:
    """Список тредов ИИ-инженера для конкретной сессии."""
    with _conn() as conn:
        return [
            dict(row)
            for row in conn.execute(
                "SELECT t.id, t.session_id, t.provider, t.model, t.created_at, t.title,"
                " (SELECT COUNT(*) FROM ai_messages m WHERE m.thread_id = t.id) AS message_count"
                " FROM ai_threads t WHERE t.session_id = ? ORDER BY t.id DESC",
                (session_id,),
            )
        ]


@app.get("/api/tracks/{track_id}/cars/{car_id}/threads", response_model=list[ThreadRow])
def list_track_car_threads(track_id: int, car_id: int) -> list[dict]:
    """Все треды диалогов с ИИ-инженером по машине и трассе (сортировка/история)."""
    with _conn() as conn:
        return [
            dict(row)
            for row in conn.execute(
                "SELECT t.id, t.session_id, t.provider, t.model, t.created_at, t.title,"
                " s.started_at, s.session_type,"
                " (SELECT COUNT(*) FROM ai_messages m WHERE m.thread_id = t.id) AS message_count"
                " FROM ai_threads t"
                " JOIN sessions s ON s.id = t.session_id"
                " WHERE s.track_id = ? AND s.car_id = ?"
                " ORDER BY t.id DESC",
                (track_id, car_id),
            )
        ]


@app.delete("/api/threads/{thread_id}")
def delete_thread(thread_id: int) -> dict:
    """Удаляет тред ИИ-инженера вместе с его сообщениями."""
    with _conn() as conn:
        thread = conn.execute("SELECT id FROM ai_threads WHERE id = ?", (thread_id,)).fetchone()
        if thread is None:
            raise HTTPException(404, "тред не найден")
        conn.execute("DELETE FROM ai_messages WHERE thread_id = ?", (thread_id,))
        conn.execute("DELETE FROM ai_threads WHERE id = ?", (thread_id,))
        conn.commit()
    return {"status": "ok", "deleted_thread_id": thread_id}




# -- живая телеметрия (realtime) ---------------------------------------------
#
# Движок — один экземпляр на процесс, HTTP-агностичен: поднимается по первой
# подписке и живёт в фоне (стинт копится и без открытой вкладки). Ручки только
# подписываются. Источник по умолчанию — живой сим (IrsdkSource); тесты
# подменяют `_live` реплеем через `reset_live_engine`. irsdk грузится лениво
# внутри IrsdkSource — импорт этого модуля SDK не тянет (Инвариант).

_live: Engine | None = None
_live_lock = threading.Lock()


def _build_advisor():
    """Адвайзер для живого движка, если провайдер настроен; иначе None (шаблоны).

    Ошибку конфигурации/сборки глушим в None: realtime обязан работать и без LLM
    (детерминированный стратег — самостоятельная ценность)."""
    from .realtime.advisor import Advisor

    try:
        cfg = ai_config.load()
        if cfg is None:
            return None
        return Advisor(ai_config.build_provider(cfg))
    except ProviderError:
        return None


def _get_live_engine() -> Engine:
    """Живой движок процесса, поднятый по первой подписке."""
    global _live
    with _live_lock:
        if _live is None:
            from .realtime.channel import NullChannel, TextChannel

            conn = db.connect(db.DEFAULT_DB_PATH, ensure_schema=False, check_same_thread=False)
            try:
                db.check_version(conn)
                channel = TextChannel(conn, session_ref="live")
            except db.SchemaVersionError as exc:
                # Живой поток телеметрии не зависит от БД — при непригодной схеме
                # логируем громко и продолжаем без записи подсказок, а не роняем
                # фоновый поток движка молча на первой же подсказке.
                log.error("live_advice недоступен (схема БД): %s — подсказки не логируются", exc)
                conn.close()
                channel = NullChannel()

            # Соединение под эталон — СВОЁ, не общее с TextChannel: тот пишется
            # ещё и из воркера LLM, а одно sqlite-соединение, используемое двумя
            # потоками разом, рано или поздно даёт сбой.
            from .realtime.reference import NullReferences, SqliteReferences

            references = NullReferences()
            ref_conn = None
            try:
                ref_conn = db.connect(
                    db.DEFAULT_DB_PATH, ensure_schema=False, check_same_thread=False
                )
                db.check_version(ref_conn)
                references = SqliteReferences(ref_conn)
            except (db.SchemaError, sqlite3.Error) as exc:
                # Живая дельта — не причина ронять /live: без эталона слот честно
                # скажет «нет эталона», а поток телеметрии пойдёт как шёл.
                log.error("live-дельта без эталона (база недоступна): %s", exc)
                if ref_conn is not None:
                    ref_conn.close()

            cfg_s = app_settings.load()
            _live = Engine(
                live_source.IrsdkSource(),
                channel=channel,
                advisor=_build_advisor(),
                references=references,
                avg_laps=cfg_s.live_fuel_avg_laps,
                margin_laps=cfg_s.live_fuel_margin_laps,
                # 20 Гц: HUD показывает газ/тормоз/руль, и на 10 Гц они заметно
                # запаздывают. Источник живьём даёт ~32 Гц, так что прорежение
                # остаётся настоящим, а не фиктивным.
                telemetry_hz=20.0,
            )
    return _live


def reset_live_engine() -> None:
    """Сбросить движок (для тестов и переинициализации)."""
    global _live
    with _live_lock:
        if _live is not None:
            _live.stop()
        _live = None


@app.get("/api/live/status", response_model=LiveStatusResponse)
def live_status() -> dict:
    """Подключён ли сим, фаза сессии, активен ли движок. Фронт решает, что рисовать."""
    eng = _get_live_engine()
    frame = eng._status_frame()
    frame["active"] = eng._thread is not None and not eng.finished
    return frame


async def _live_stream_gen(eng: Engine, sub) -> AsyncIterator[str]:
    """Дренит очередь подписчика в SSE-кадры. Блокирующий `get` уводим в поток,
    чтобы не морозить event loop; на финальном статусе закрываемся."""
    try:
        while True:
            try:
                frame = await asyncio.to_thread(sub.get, 1.0)
            except queue.Empty:
                if eng.finished:
                    break
                continue
            yield _sse(frame)
            if frame.get("type") == "status" and frame.get("phase") == "finished":
                break
    finally:
        eng.unsubscribe(sub)


@app.get("/api/live/stream")
def live_stream() -> StreamingResponse:
    """SSE: прорежённые кадры телеметрии + статус. Подписка ДО старта — кадры не
    теряются; старт идемпотентен."""
    eng = _get_live_engine()
    sub = eng.subscribe()
    eng.start()
    return StreamingResponse(_live_stream_gen(eng, sub), media_type="text/event-stream")


@app.get("/live")
def live_page() -> FileResponse:
    """Страница живой телеметрии. Открывается без учётки — realtime account-free."""
    return _page()


# -- настройки ---------------------------------------------------------------
#
# Настройки не трогают БД (только ai.toml и data/settings.json), поэтому `_conn`
# и проверка версии схемы здесь не нужны: страница настроек обязана открываться
# даже на устаревшей базе — чинить-то её и приходят.

_PROVIDER_KINDS = ("anthropic", "openai_compat")


class ProviderSettings(BaseModel):
    """Провайдер LLM. `api_key`, если передан непустым, сохраняется в OS
    credential store; пустой/отсутствующий — существующий сохранённый ключ не
    трогаем."""

    kind: str
    model: str
    api_key: str | None = None
    base_url: str = ""
    max_tool_rounds: int = 8


class ProviderTestBody(BaseModel):
    """Тело живой проверки провайдера — те же поля формы, ещё не обязательно сохранённые."""

    kind: str
    model: str
    api_key: str | None = None
    base_url: str = ""


#: Проверка соединения не должна висеть на многоминутном дефолтном таймауте SDK.
_TEST_TIMEOUT_S = 15.0


class AppSettingsBody(BaseModel):
    """Пути и предпочтения дашборда. Пустые пути допустимы (значит «дефолт»)."""

    telemetry_dir: str = ""
    setups_dir: str = ""
    iracing_install: str = ""
    default_ideal_scope: str = "all"
    auto_analyse: bool = True


def _provider_view() -> dict:
    """Текущий провайдер для страницы. Кривой ai.toml — не 500, а поле error."""
    try:
        cfg = ai_config.load()
    except ProviderError as exc:
        return {"configured": False, "error": str(exc), "kind": "anthropic",
                "model": "", "base_url": "", "max_tool_rounds": 8, "key_present": False}
    if cfg is None:
        return {"configured": False, "kind": "anthropic", "model": "",
                "base_url": "", "max_tool_rounds": 8, "key_present": False}
    return {
        "configured": True,
        "kind": cfg.kind,
        "model": cfg.model,
        "base_url": cfg.base_url,
        "max_tool_rounds": cfg.max_tool_rounds,
        # Есть ли ключ в OS credential store — показываем факт, не значение.
        "key_present": ai_config.get_api_key(cfg.kind) is not None,
    }


@app.get("/api/settings", response_model=SettingsResponse)
def get_settings() -> dict:
    """Всё для страницы настроек: провайдер, пути, их валидность."""
    settings = app_settings.load()
    return {
        "provider_kinds": list(_PROVIDER_KINDS),
        "provider": _provider_view(),
        "app": {
            "telemetry_dir": settings.telemetry_dir,
            "setups_dir": settings.setups_dir,
            "iracing_install": settings.iracing_install,
            "default_ideal_scope": settings.default_ideal_scope,
            "auto_analyse": settings.auto_analyse,
        },
        "telemetry_default": str(app_settings.DEFAULT_TELEMETRY_DIR),
        "telemetry_valid": app_settings.validate_dir(
            settings.telemetry_dir or str(app_settings.DEFAULT_TELEMETRY_DIR)
        ),
    }


@app.put("/api/settings/provider", response_model=ProviderSaveResponse)
def save_provider(body: ProviderSettings) -> dict:
    """Записать ai.toml. Пустой/отсутствующий api_key не трогает сохранённый ключ."""
    if body.kind not in _PROVIDER_KINDS:
        raise HTTPException(422, f"kind должен быть одним из {_PROVIDER_KINDS}")
    if not body.model.strip():
        raise HTTPException(422, "model не может быть пустым")
    if body.max_tool_rounds < 1:
        raise HTTPException(422, "max_tool_rounds должен быть не меньше 1")

    cfg = ai_config.AiConfig(
        kind=body.kind,
        model=body.model.strip(),
        base_url=body.base_url.strip(),
        max_tool_rounds=body.max_tool_rounds,
    )
    ai_config.write(cfg)
    if body.api_key and body.api_key.strip():
        ai_config.set_api_key(cfg.kind, body.api_key.strip())
    return {"saved": True, "key_present": ai_config.get_api_key(cfg.kind) is not None}


@app.delete("/api/settings/provider/key", response_model=ProviderKeyDeleteResponse)
def delete_provider_key(kind: str) -> dict:
    """Стереть сохранённый ключ провайдера из OS credential store."""
    if kind not in _PROVIDER_KINDS:
        raise HTTPException(422, f"kind должен быть одним из {_PROVIDER_KINDS}")
    ai_config.delete_api_key(kind)
    return {"deleted": True}


@app.post("/api/settings/provider/test", response_model=ProviderTestResponse)
def test_provider(body: ProviderTestBody) -> dict:
    """Живой запрос к провайдеру с текущими полями формы, до Save.

    Ключ: если в форме что-то напечатано — проверяем именно его; иначе падаем
    на уже сохранённый в OS credential store (см. `build_provider`).
    """
    if body.kind not in _PROVIDER_KINDS:
        raise HTTPException(422, f"kind должен быть одним из {_PROVIDER_KINDS}")
    if not body.model.strip():
        raise HTTPException(422, "model не может быть пустым")

    key = body.api_key.strip() if body.api_key and body.api_key.strip() else None
    cfg = ai_config.AiConfig(kind=body.kind, model=body.model.strip(), base_url=body.base_url.strip())
    try:
        provider = ai_config.build_provider(cfg, api_key=key, timeout=_TEST_TIMEOUT_S)
        events = provider.stream("", [Message(role="user", text="ping")], ())
        try:
            next(events)
        finally:
            events.close()
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True}


@app.put("/api/settings/app", response_model=AppSettingsSaveResponse)
def save_app_settings(body: AppSettingsBody) -> dict:
    """Записать пути и предпочтения в data/settings.json."""
    if body.default_ideal_scope not in ("all", "session"):
        raise HTTPException(422, "default_ideal_scope должен быть all или session")
    settings = app_settings.AppSettings(
        telemetry_dir=body.telemetry_dir.strip(),
        setups_dir=body.setups_dir.strip(),
        iracing_install=body.iracing_install.strip(),
        default_ideal_scope=body.default_ideal_scope,
        auto_analyse=body.auto_analyse,
    )
    app_settings.save(settings)
    return {
        "saved": True,
        "telemetry_valid": app_settings.validate_dir(
            settings.telemetry_dir or str(app_settings.DEFAULT_TELEMETRY_DIR)
        ),
    }


@app.get("/api/settings/validate", response_model=PathValidationResponse)
def validate_path(path: str) -> dict:
    """Живая проверка пути для UI: существует ли папка и сколько в ней .ibt."""
    return app_settings.validate_dir(path)


@app.get("/settings")
def settings_page() -> FileResponse:
    """Страница настроек: провайдер, пути, предпочтения. Открывается без учётки."""
    return _page()


# -- профиль пилота ----------------------------------------------------------


@app.get("/api/profile", response_model=ProfileResponse)
def get_profile() -> dict:
    """Сводка профиля: идентичность, фавориты, скилл-оси, личные рекорды.

    Всё выводится из накопленной базы; идентичность приходит из .ibt при импорте
    (для старых сессий её добавит `reparse`).
    """
    with _conn() as conn:
        return profile_mod.build(conn)


#: Ответ зависит от состояния входа, поэтому его нельзя даже класть в кэш:
#: тот, кто открывал `/profile` до выхода, иначе продолжает видеть страницу.
_NO_STORE = {"Cache-Control": "no-store"}

#: Остальные страницы кэшировать можно, но только с переспросом. `FileResponse`
#: шлёт `last-modified`/`etag` и ни одного `Cache-Control`, а без него браузер
#: берёт эвристическую свежесть (доля возраста файла) и отдаёт страницу из кэша,
#: вообще не сходив на сервер. После правки вёрстки пользователь ещё часами
#: видит старую разметку — со сломанными ссылками на переехавшие маршруты.
#: `no-cache` не запрещает хранить, а требует ревалидации: браузер спрашивает
#: каждый раз и в неизменном случае получает дешёвый 304.
_REVALIDATE = {"Cache-Control": "no-cache"}


DIST_DIR = WEB_DIR / "dist"


def _page() -> FileResponse:
    """Отдать собранное SPA. Без сборки — 503 с тем, что делать.

    Раньше здесь был фолбэк на `web/<name>.html`. Он ушёл вместе со
    страницами: фолбэк на файл, которого нет, отдавал 500 без текста, и
    забытый `npm run build` читался как поломка бэкенда.
    """
    index = DIST_DIR / "index.html"
    if not index.exists():
        raise HTTPException(503, "фронтенд не собран: cd frontend && npm run build")
    return FileResponse(index, headers=_REVALIDATE)


@app.get("/profile")
def profile_page() -> Response:
    """Страница профиля пилота — за входом."""
    if not webdata_auth.has_credentials():
        return RedirectResponse("/?next=/profile", status_code=307,
                                headers=_NO_STORE)
    index = DIST_DIR / "index.html"
    if not index.exists():
        raise HTTPException(503, "фронтенд не собран: cd frontend && npm run build")
    return FileResponse(index, headers=_NO_STORE)


# -- аутентификация онлайн-слоя ----------------------------------------------


class LoginBody(BaseModel):
    email: str
    password: str
    client_id: str
    client_secret: str


@app.post("/api/auth/login", response_model=AuthLoginResponse)
def auth_login(body: LoginBody, background: BackgroundTasks) -> dict:
    """Живой вход в iRacing (OAuth2). Успех: фоновый sync + {ok:true}; провал: 401."""
    from .webdata import client as webdata_client
    email = body.email.strip()
    client_id = body.client_id.strip()
    if not (email and body.password and client_id and body.client_secret):
        raise HTTPException(422, "нужны email, пароль, client_id и client_secret")
    try:
        webdata_auth.login(email, body.password, client_id, body.client_secret)
    except webdata_client.WebDataError as exc:
        raise HTTPException(401, str(exc)) from exc
    background.add_task(_background_sync)
    return {"ok": True}


@app.post("/api/auth/sync", dependencies=[Depends(require_auth)], response_model=SyncResponse)
def auth_sync() -> dict:
    """Ручная синхронизация из настроек. Офлайн (нет живого клиента) — 503."""
    from .webdata import sync as webdata_sync
    live = webdata_auth.client()
    if live is None:
        raise HTTPException(503, "iRacing недоступен — синхронизация пропущена")
    result = webdata_sync.sync(live)
    return {"ok": True, "cars": result.cars, "tracks": result.tracks,
            "profile": result.profile}


@app.post("/api/auth/logout", response_model=OkResponse)
def auth_logout() -> dict:
    """Выход: чистит keyring, email и состояние процесса."""
    webdata_auth.logout()
    return {"ok": True}


@app.get("/api/auth/status", response_model=AuthStatusResponse)
def auth_status() -> dict:
    """Состояние входа для фронта: что рисовать (логин / дашборд / офлайн-баннер)."""
    settings = app_settings.load()
    return {
        "authenticated": webdata_auth.has_credentials(),
        "email": settings.iracing_email,
        "client_id": settings.iracing_client_id,
        "online": webdata_auth.online(),
        "last_sync": settings.last_sync,
    }


# -- аутентификация Garage61 --------------------------------------------------
#
# Зеркало блока iRacing выше, но для второго онлайн-слоя. Вход — OAuth2
# authorization_code + PKCE (не password_grant): браузер идёт на Garage61,
# возвращается с `code` в /api/garage61/callback, сервер сверяет state и
# обменивает code на токены. `require_garage61_auth` — гейт для будущих ручек,
# которым нужен живой клиент (Этап 2: sync-refs); четыре ручки этапа 1 гейта не
# несут: authorize — начало входа, callback — сам вход, status — как auth_status,
# logout — идемпотентный (как auth_logout).

#: redirect_uri по умолчанию, если в настройках пусто (старый файл настроек).
_GARAGE61_DEFAULT_REDIRECT = "http://localhost:8712/api/garage61/callback"


def require_garage61_auth() -> None:
    """Зависимость для Garage61-ручек: без учётки — 401 с диагностикой."""
    if not garage61_auth.has_credentials():
        raise HTTPException(401, "нужен вход в Garage61")


class Garage61AppCredentials(BaseModel):
    """Параметры OAuth-приложения Garage61.

    `client_secret`, если передан непустым, сохраняется в keyring; пустой/
    отсутствующий — существующий секрет не трогаем (как `api_key` у провайдера).
    `redirect_uri` по умолчанию берётся из настроек/дефолта бэкенда."""

    client_id: str
    client_secret: str | None = None
    redirect_uri: str = ""


@app.put("/api/garage61/credentials", response_model=Garage61CredentialsResponse)
def garage61_save_credentials(body: Garage61AppCredentials) -> dict:
    """Сохранить параметры OAuth-приложения Garage61 (первичная настройка из UI).

    Без этого шага `/api/garage61/authorize` падает с 422: OAuth-танцу нужен
    `client_id`. `client_id`/`redirect_uri` — в settings, `client_secret` — в
    keyring (через `credentials.set_app_credentials`). Пустой `client_secret`
    оставляет сохранённый секрет как есть; если и его нет — 422. Гейта ручка не
    несёт: это настройка приложения, а не вход пилота."""
    from .garage61 import credentials as g61_credentials

    client_id = body.client_id.strip()
    if not client_id:
        raise HTTPException(422, "client_id не может быть пустым")
    redirect_uri = body.redirect_uri.strip() or _GARAGE61_DEFAULT_REDIRECT

    secret = body.client_secret.strip() if body.client_secret else ""
    if secret:
        client_secret = secret
    else:
        client_secret = g61_credentials.get_client_secret()
        if not client_secret:
            raise HTTPException(
                422, "client_secret не задан: введи секрет приложения"
            )
    g61_credentials.set_app_credentials(client_id, redirect_uri, client_secret)
    return {"saved": True, "secret_present": bool(g61_credentials.get_client_secret())}


@app.get("/api/garage61/authorize", response_model=Garage61AuthorizeResponse)
def garage61_authorize() -> dict:
    """Начать OAuth-танец: вернуть URL + state, сохранить PKCE-сессию в процессе.

    Без `client_id` приложения (настройки) танец не начать — 422 с подсказкой.
    Сама ручка НЕ требует auth-гейта: это и есть начало входа."""
    settings = app_settings.load()
    client_id = settings.garage61_client_id.strip()
    if not client_id:
        raise HTTPException(422, "нужен client_id приложения Garage61 в настройках")
    redirect_uri = settings.garage61_redirect_uri or _GARAGE61_DEFAULT_REDIRECT
    started = garage61_auth.begin_authorize(client_id, redirect_uri)
    return {"authorize_url": started["authorize_url"], "state": started["state"]}


def _garage61_callback_html(ok: bool, message: str | None) -> Response:
    """Минимальная HTML-страница результата callback (авторедирект на /settings).

    `no-store`: результат зависит от состояния входа, кэшировать нельзя. Текст
    ошибки экранируется (`html.escape`), чтобы поле Garage61 не ломало разметку
    и не тащило XSS — это внешний ответ, доверять ему нельзя."""
    if ok:
        body = (
            "<p>Вход в Garage61 выполнен. Перенаправление в настройки…</p>"
            "<script>setTimeout(function(){location.href='/settings'},2000)</script>"
        )
    else:
        msg = _html.escape(message or "неизвестная ошибка")
        body = (
            f"<p>Не удалось войти в Garage61: {msg}.</p>"
            "<p><a href='/settings'>Назад к настройкам</a></p>"
        )
    html_doc = f"<!doctype html><html><head><meta charset='utf-8'></head><body>{body}</body></html>"
    return Response(content=html_doc, media_type="text/html", headers=_NO_STORE)


@app.get("/api/garage61/callback")
def garage61_callback(code: str, state: str) -> Response:
    """Приём `code` от Garage61: сверка state, обмен, HTML-результат.

    На любой ошибке (несовпадение state, invalid_grant, нет client_secret) —
    HTML с сообщением и кнопкой «Назад». Успех — авторедирект на /settings."""
    from .garage61 import credentials as g61_credentials

    settings = app_settings.load()
    client_id = settings.garage61_client_id.strip()
    redirect_uri = settings.garage61_redirect_uri or _GARAGE61_DEFAULT_REDIRECT
    client_secret = g61_credentials.get_client_secret()
    if not (client_id and client_secret):
        return _garage61_callback_html(
            False, "сначала задайте client_id и client_secret приложения Garage61 в настройках"
        )
    try:
        garage61_auth.complete_authorize(code, state, client_id, client_secret, redirect_uri)
    except Exception as exc:  # noqa: BLE001 — текст ошибки в HTML, не трейсбек
        return _garage61_callback_html(False, str(exc))
    return _garage61_callback_html(True, None)


@app.post("/api/garage61/logout", response_model=OkResponse)
def garage61_logout() -> dict:
    """Выход из Garage61: чистит keyring, client_id и состояние процесса.

    Гейта не несёт (как auth_logout): повторный выход идемпотентен, а 401 на
    logout лишь путает пилота."""
    garage61_auth.logout()
    return {"ok": True}


@app.get("/api/garage61/status", response_model=Garage61StatusResponse)
def garage61_status() -> dict:
    """Состояние входа в Garage61 для фронта (как auth_status для iRacing)."""
    settings = app_settings.load()
    return {
        "authenticated": garage61_auth.has_credentials(),
        "client_id": settings.garage61_client_id,
        "redirect_uri": settings.garage61_redirect_uri,
        "online": garage61_auth.online(),
    }


@app.get("/")
def login_page() -> FileResponse:
    return _page()


@app.get("/main")
def main_page() -> FileResponse:
    return _page()


@app.get("/analysis")
def analysis() -> FileResponse:
    return _page()


@app.get("/live")
def live_page_route() -> FileResponse:
    return _page()


@app.get("/settings")
def settings_page_route() -> FileResponse:
    return _page()


if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=DIST_DIR, html=True), name="dist")



