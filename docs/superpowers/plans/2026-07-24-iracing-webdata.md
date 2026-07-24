# iRacing Online Layer (webdata) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an authenticated online layer to the dashboard — iRacing account login-gate, car/track catalogs, official driver profile (career + iRating trend), and track maps — via the `iracingdataapi` `/data` wrapper, without touching the offline telemetry-import core.

**Architecture:** A strictly additive package `iracing_coach/webdata/` (modelled on `ai/`) holds credentials (keyring + settings), a lazy `irDataClient` wrapper, process login-state, catalog/profile sync, and `.ibt`↔catalog matching. The FastAPI layer imports only `webdata.auth` for a *soft* gateway (login required only until credentials are saved; offline degrades, never blocks). Online data follows the project's write/read split: CLI/background `sync` writes a SQLite cache (schema v5), read endpoints only read it.

**Tech Stack:** Python ≥3.14, `uv`, FastAPI, SQLite (metadata cache), `keyring` (secret), `iracingdataapi` (new dependency, lazy-imported), Vue 3 no-build frontend, pytest.

## Global Constraints

- Python `requires-python = ">=3.14"`; package manager is `uv` (`uv sync`, `uv run pytest`).
- `webdata/` is strictly additive: the telemetry-import core (`ingest.py`, `ibt.py`, `metrics/`) must never import it. `iracingdataapi` is lazy-imported **only inside `webdata/client.py` functions**.
- `api.py` may import **only** `webdata.auth` (for the gateway), never `webdata.sync`/`webdata.client`. `has_credentials()` must not pull in `iracingdataapi`.
- The iRacing password lives in the OS credential store via `keyring` (`service="iracing-coach"`, `username="iracing_password"`), never in a file or the DB. Email is not secret — it lives in `data/settings.json`.
- DB migrations: a new column/table = a new step in `db.MIGRATIONS` **and** `SCHEMA_VERSION` bumped 4→5. Migration form snapshots are **copied verbatim** into the migration step, not built from `db.SCHEMA`. Only writers migrate (`connect(ensure_schema=True)`); readers use `ensure_schema=False` + `db.check_version`.
- Piloted data (`turns.source='manual'`, `turn_notes`) is never rewritten by the online layer.
- All tests run without network: inject a fake iRacing client and use the existing `fake_keyring` fixture. Never call the real `/data` API in tests.
- Windows console: CLI already forces UTF-8 via `cli._use_utf8()` — keep new CLI output going through the same `main()`.
- Comments and user-facing copy are in Russian, matching the codebase.

---

## File Structure

**New files:**
- `iracing_coach/webdata/__init__.py` — package marker.
- `iracing_coach/webdata/credentials.py` — email (settings) + password (keyring).
- `iracing_coach/webdata/client.py` — thin `irDataClient` wrapper, lazy import, `WebDataError`, `authenticate`.
- `iracing_coach/webdata/auth.py` — process login-state singleton; the only `webdata/` module `api.py` imports.
- `iracing_coach/webdata/match.py` — `.ibt`↔catalog path normalization + matching.
- `iracing_coach/webdata/sync.py` — fetch catalogs/profile/assets → write cache.
- `tests/test_webdata_credentials.py`, `tests/test_webdata_auth.py`, `tests/test_webdata_match.py`, `tests/test_webdata_sync.py`, `tests/test_webdata_api.py`.
- `tests/fakes.py` — shared `FakeIrClient` for sync/auth tests.

**Modified files:**
- `iracing_coach/settings.py` — add `iracing_email`, `last_sync` fields.
- `iracing_coach/db.py` — schema v5 (catalog tables, `member_profile`, `cars.ir_car_id`, `tracks.ir_track_id`), migration step 5.
- `iracing_coach/api.py` — gateway (`require_auth`, page guards), `/api/auth/*`, `/api/catalog/*`, `/api/profile` merge, track-map in `lap_detail`.
- `iracing_coach/cli.py` — `iracing-coach sync` command.
- `iracing_coach/profile.py` — `career_snapshot()` merged into `build()`.
- `web/index.html` — login gate.
- `web/settings.html` — iRacing connection status + Sync/Logout.
- `web/profile.html` — career block + iRating trend SVG.
- `web/analysis.html` — track map.
- `pyproject.toml` / `uv.lock` — add `iracingdataapi`.
- `tests/test_migrations.py` — v4→v5 coverage.

---

## Task 1: Credentials (email in settings, password in keyring)

**Files:**
- Modify: `iracing_coach/settings.py`
- Create: `iracing_coach/webdata/__init__.py`
- Create: `iracing_coach/webdata/credentials.py`
- Test: `tests/test_webdata_credentials.py`

**Interfaces:**
- Consumes: `settings.load/save`, `AppSettings`; `fake_keyring` fixture (`tests/conftest.py`).
- Produces:
  - `settings.AppSettings.iracing_email: str = ""`, `settings.AppSettings.last_sync: str = ""`
  - `credentials.set_credentials(email: str, password: str) -> None`
  - `credentials.get_credentials() -> tuple[str, str] | None`
  - `credentials.clear_credentials() -> None`
  - `credentials.has_credentials() -> bool`  (keyring + settings only; no network, no SDK)
  - `credentials._SERVICE = "iracing-coach"`, `credentials._PASSWORD_KEY = "iracing_password"`

- [ ] **Step 1: Add settings fields**

In `iracing_coach/settings.py`, add two fields to `AppSettings` (after `auto_analyse`):

```python
    #: Учётка iRacing онлайн-слоя. Email — не секрет, лежит здесь; пароль — в
    #: OS credential store (webdata/credentials.py). Пусто — вход не выполнен.
    iracing_email: str = ""
    #: ISO-время последней успешной синхронизации онлайн-кэша (webdata/sync.py).
    last_sync: str = ""
```

- [ ] **Step 2: Write the failing credentials test**

Create `tests/test_webdata_credentials.py`:

```python
"""Учётка iRacing: email в settings.json, пароль в OS credential store."""

from __future__ import annotations

import pytest

from iracing_coach import settings as app_settings
from iracing_coach.webdata import credentials


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    """settings.json во временной папке + подставной keyring."""
    path = tmp_path / "settings.json"
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", path)
    return path


def test_no_credentials_initially(isolated):
    assert credentials.has_credentials() is False
    assert credentials.get_credentials() is None


def test_set_then_get_roundtrip(isolated):
    credentials.set_credentials("me@example.com", "s3cret")
    assert credentials.has_credentials() is True
    assert credentials.get_credentials() == ("me@example.com", "s3cret")
    # Email виден в настройках, пароль в них не попал.
    assert app_settings.load().iracing_email == "me@example.com"


def test_clear_removes_both(isolated):
    credentials.set_credentials("me@example.com", "s3cret")
    credentials.clear_credentials()
    assert credentials.has_credentials() is False
    assert credentials.get_credentials() is None
    assert app_settings.load().iracing_email == ""


def test_has_credentials_needs_both(isolated, fake_keyring):
    # Только email, без пароля — не считается входом.
    settings = app_settings.load()
    settings.iracing_email = "me@example.com"
    app_settings.save(settings)
    assert credentials.has_credentials() is False
```

- [ ] **Step 3: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_credentials.py -v`
Expected: FAIL — `ModuleNotFoundError: iracing_coach.webdata`.

- [ ] **Step 4: Create the package marker and credentials module**

Create `iracing_coach/webdata/__init__.py`:

```python
"""Онлайн-слой iRacing: учётка, каталоги, профиль, карты.

Строго надстроечный пакет (по образцу `ai/`): ядро импорта телеметрии его не
импортирует, а `iracingdataapi` подгружается лениво только в `client.py`.
"""
```

Create `iracing_coach/webdata/credentials.py`:

```python
"""Учётка iRacing: email в settings.json, пароль в OS credential store.

Пароль хранится ровно как ключ LLM-провайдера (`ai/config.py`): через `keyring`,
адрес — пара (service="iracing-coach", username="iracing_password"). Email —
не секрет, поэтому лежит в `data/settings.json` рядом с прочими настройками.

`has_credentials` не ходит в сеть и не тянет `iracingdataapi`: на нём стоит guard
HTTP-слоя, а он не должен подтягивать SDK на импорте `api.py` (Инвариант).
"""

from __future__ import annotations

import keyring
from keyring.errors import PasswordDeleteError

from .. import settings as app_settings

#: Тот же сервис, что и у ключа провайдера; ключи различаются username.
_SERVICE = "iracing-coach"
_PASSWORD_KEY = "iracing_password"


def set_credentials(email: str, password: str) -> None:
    """Сохранить учётку: email в настройки, пароль в OS credential store."""
    settings = app_settings.load()
    settings.iracing_email = email
    app_settings.save(settings)
    keyring.set_password(_SERVICE, _PASSWORD_KEY, password)


def get_credentials() -> tuple[str, str] | None:
    """(email, password) или None, если чего-то из пары нет."""
    email = app_settings.load().iracing_email
    if not email:
        return None
    password = keyring.get_password(_SERVICE, _PASSWORD_KEY)
    if not password:
        return None
    return email, password


def clear_credentials() -> None:
    """Стереть учётку целиком. Молча ок, если её и не было."""
    settings = app_settings.load()
    settings.iracing_email = ""
    app_settings.save(settings)
    try:
        keyring.delete_password(_SERVICE, _PASSWORD_KEY)
    except PasswordDeleteError:
        pass


def has_credentials() -> bool:
    """Есть ли сохранённая учётка. Без сети и без SDK — только keyring+settings."""
    return get_credentials() is not None
```

- [ ] **Step 5: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_credentials.py -v`
Expected: PASS (4 tests).

- [ ] **Step 6: Commit**

```bash
git add iracing_coach/settings.py iracing_coach/webdata/__init__.py iracing_coach/webdata/credentials.py tests/test_webdata_credentials.py
git commit -m "feat(webdata): учётка iRacing — email в settings, пароль в keyring"
```

---

## Task 2: Schema v5 (catalog tables, member_profile, link columns)

**Files:**
- Modify: `iracing_coach/db.py`
- Test: `tests/test_migrations.py`

**Interfaces:**
- Consumes: `db.SCHEMA`, `db.SCHEMA_VERSION`, `db.MIGRATIONS`, `db._columns`, `db.connect`.
- Produces (schema v5): tables `catalog_cars`, `catalog_tracks`, `member_profile`; columns `cars.ir_car_id INTEGER NOT NULL DEFAULT 0`, `tracks.ir_track_id INTEGER NOT NULL DEFAULT 0`; migration step `(5, ..., _add_webdata_tables)`; `SCHEMA_VERSION == 5`.

- [ ] **Step 1: Write the failing migration tests**

Append to `tests/test_migrations.py` (after the v3→v4 section):

```python
# -- миграция v4 -> v5 -------------------------------------------------------


def test_old_database_gains_webdata_tables_and_columns(tmp_path):
    """Полный путь v1 -> v5: каталоги, профиль и колонки-связки появляются."""
    path = make_v1_db(tmp_path / "old.db")
    db.connect(path).close()

    conn = _raw(path)
    tables = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    car_cols = db._columns(conn, "cars")
    track_cols = db._columns(conn, "tracks")
    conn.close()
    assert {"catalog_cars", "catalog_tracks", "member_profile"} <= tables
    assert "ir_car_id" in car_cols
    assert "ir_track_id" in track_cols


def test_v5_migration_preserves_manual_turns(tmp_path):
    """Пилотская разметка (source='manual') переживает путь до v5."""
    path = make_v1_db(tmp_path / "old.db")
    db.connect(path).close()
    conn = _raw(path)
    turn = conn.execute("SELECT * FROM turns WHERE id = 11").fetchone()
    conn.close()
    assert turn["source"] == "manual"
    assert turn["turn_no"] == 2
```

The existing `test_old_database_reaches_current_shape` and `test_migrations_end_at_schema_version` will now also exercise v5.

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_migrations.py -v`
Expected: FAIL — new tables/columns absent, and `test_migrations_end_at_schema_version` fails once you bump nothing (it asserts `versions[-1] == SCHEMA_VERSION`).

- [ ] **Step 3: Add v5 shapes to `db.SCHEMA`**

In `iracing_coach/db.py`, add the three new tables to the `SCHEMA` string (before the `CREATE INDEX` block), and add the two columns to the `tracks` and `cars` table definitions.

Add to `cars` (after `screen_name`):

```sql
    screen_name   TEXT NOT NULL,
    -- Связка с каталогом /data (v5). В конце таблицы: миграция добавляет ALTER
    -- TABLE ADD COLUMN, а он дописывает колонки в хвост — свежая и мигрированная
    -- базы обязаны совпасть по форме.
    ir_car_id     INTEGER NOT NULL DEFAULT 0
```

Add to `tracks` (after `num_turns`):

```sql
    num_turns     INTEGER NOT NULL DEFAULT 0,
    ir_track_id   INTEGER NOT NULL DEFAULT 0
```

Add the three tables (before `CREATE INDEX IF NOT EXISTS idx_laps_session`):

```sql
-- Каталог машин из /data/car/get (v5). `raw` — запись целиком, рядом с
-- извлечёнными колонками: показываем удобное, не теряя остального. Всё
-- производное — `sync` пересобирает заменой.
CREATE TABLE IF NOT EXISTS catalog_cars (
    ir_car_id  INTEGER PRIMARY KEY,
    dirpath    TEXT NOT NULL DEFAULT '',
    name       TEXT NOT NULL DEFAULT '',
    category   TEXT NOT NULL DEFAULT '',
    raw        TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS catalog_tracks (
    ir_track_id INTEGER PRIMARY KEY,
    dirpath     TEXT NOT NULL DEFAULT '',
    name        TEXT NOT NULL DEFAULT '',
    config      TEXT NOT NULL DEFAULT '',
    category    TEXT NOT NULL DEFAULT '',
    length_km   REAL NOT NULL DEFAULT 0,
    corners     INTEGER NOT NULL DEFAULT 0,
    map_base    TEXT NOT NULL DEFAULT '',
    map_layers  TEXT NOT NULL DEFAULT '',
    raw         TEXT NOT NULL DEFAULT ''
);

-- Официальный профиль пилота одним JSON-снимком: набор полей будет расти, и
-- гонять миграцию под каждое — та же боль, из-за которой метрики в длинном
-- формате. Ключ — cust_id аутентифицированного пилота.
CREATE TABLE IF NOT EXISTS member_profile (
    custid     INTEGER PRIMARY KEY,
    snapshot   TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);
```

- [ ] **Step 4: Add the migration step**

In `iracing_coach/db.py`, add the v5 form snapshot (copied, not built from `SCHEMA`) and the step function, placed after `_add_driver_identity`:

```python
# Форма таблиц онлайн-слоя на версии 5. Снимок скопирован, а не собран из
# `SCHEMA`: шаг описывает переход к зафиксированной форме, и следующая правка
# `SCHEMA` не должна задним числом менять его смысл.
_WEBDATA_TABLES_V5 = """
CREATE TABLE IF NOT EXISTS catalog_cars (
    ir_car_id  INTEGER PRIMARY KEY,
    dirpath    TEXT NOT NULL DEFAULT '',
    name       TEXT NOT NULL DEFAULT '',
    category   TEXT NOT NULL DEFAULT '',
    raw        TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS catalog_tracks (
    ir_track_id INTEGER PRIMARY KEY,
    dirpath     TEXT NOT NULL DEFAULT '',
    name        TEXT NOT NULL DEFAULT '',
    config      TEXT NOT NULL DEFAULT '',
    category    TEXT NOT NULL DEFAULT '',
    length_km   REAL NOT NULL DEFAULT 0,
    corners     INTEGER NOT NULL DEFAULT 0,
    map_base    TEXT NOT NULL DEFAULT '',
    map_layers  TEXT NOT NULL DEFAULT '',
    raw         TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS member_profile (
    custid     INTEGER PRIMARY KEY,
    snapshot   TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

# Колонки-связки к каталогу, добавляемые на версии 5.
_CATALOG_LINK_COLUMNS = (
    ("cars", "ir_car_id", "INTEGER NOT NULL DEFAULT 0"),
    ("tracks", "ir_track_id", "INTEGER NOT NULL DEFAULT 0"),
)


def _add_webdata_tables(conn: sqlite3.Connection) -> None:
    """v4 -> v5: каталоги, профиль и колонки-связки онлайн-слоя.

    Новые таблицы создаются штатно (`CREATE TABLE IF NOT EXISTS`), а связки —
    через `ALTER TABLE ADD COLUMN` (nullable с дефолтом, перестройка не нужна,
    как идентичность пилота в v4). Всё производное: наполнит `webdata.sync`.
    """
    conn.executescript(_WEBDATA_TABLES_V5)
    for table, name, decl in _CATALOG_LINK_COLUMNS:
        if name not in _columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
```

- [ ] **Step 5: Register the step and bump the version**

In `iracing_coach/db.py`, change `SCHEMA_VERSION = 4` to `SCHEMA_VERSION = 5`, and add the step to `MIGRATIONS`:

```python
MIGRATIONS: tuple[tuple[int, str, Callable[[sqlite3.Connection], None]], ...] = (
    (2, "разметка поворотов на связку трасса+машина", _turns_to_car_scope),
    (3, "таблицы ИИ-слоя: setups, ai_threads, ai_messages", _add_ai_tables),
    (4, "идентичность пилота на sessions", _add_driver_identity),
    (5, "онлайн-слой: каталоги, профиль, колонки-связки", _add_webdata_tables),
)
```

- [ ] **Step 6: Run the full migration suite**

Run: `uv run pytest tests/test_migrations.py -v`
Expected: PASS — including `test_old_database_reaches_current_shape` (fresh v5 == migrated v5) and `test_migrations_end_at_schema_version`.

- [ ] **Step 7: Commit**

```bash
git add iracing_coach/db.py tests/test_migrations.py
git commit -m "feat(db): схема v5 — каталоги, профиль, колонки-связки онлайн-слоя"
```

---

## Task 3: iRacing client wrapper + dependency

**Files:**
- Modify: `pyproject.toml`
- Create: `iracing_coach/webdata/client.py`
- Test: `tests/test_webdata_client.py`

**Interfaces:**
- Consumes: `iracingdataapi.client.irDataClient` (lazy).
- Produces:
  - `client.WebDataError(RuntimeError)`
  - `client.authenticate(email: str, password: str) -> object`  (returns a live `irDataClient`; raises `WebDataError` on bad login / no network)

- [ ] **Step 1: Add the dependency**

In `pyproject.toml`, add to `dependencies` (after `keyring`):

```toml
    "keyring>=25.0.0",
    "iracingdataapi>=1.2.4",
```

Then run:

```bash
uv sync
```

Expected: resolves and installs `iracingdataapi` (pulls `requests`); `uv.lock` updated.

- [ ] **Step 2: Write the failing client test**

Create `tests/test_webdata_client.py`:

```python
"""Обёртка над irDataClient: ленивый импорт, типизированная ошибка."""

from __future__ import annotations

import pytest

from iracing_coach.webdata import client


def test_authenticate_wraps_failure_as_webdataerror(monkeypatch):
    """Провал конструктора/проверки — это WebDataError, а не сырое исключение SDK."""

    class Boom:
        def __init__(self, *a, **k):
            raise RuntimeError("Invalid login")

    monkeypatch.setattr(client, "_ir_data_client", lambda: Boom)
    with pytest.raises(client.WebDataError):
        client.authenticate("me@example.com", "wrong")


def test_authenticate_returns_live_client(monkeypatch):
    class Ok:
        def __init__(self, username, password):
            self.username = username

        def member_info(self):
            return {"cust_id": 42}

    monkeypatch.setattr(client, "_ir_data_client", lambda: Ok)
    live = client.authenticate("me@example.com", "right")
    assert live.member_info()["cust_id"] == 42
```

- [ ] **Step 3: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_client.py -v`
Expected: FAIL — module `client` has no `authenticate`.

- [ ] **Step 4: Write the client wrapper**

Create `iracing_coach/webdata/client.py`:

```python
"""Тонкая обёртка над `irDataClient` из `iracingdataapi`.

`iracingdataapi` импортируется лениво внутри функции (как SDK в
`ai/config.build_provider`): пакет подгружается на первом живом обращении, а не
на импорте приложения — иначе `api.py`, которому нужен лишь `auth.has_credentials`,
тянул бы SDK транзитивно.

Все сетевые и аутентификационные сбои SDK заворачиваются в `WebDataError`, чтобы
потребители ловили один тип, а не зоопарк исключений `requests`/библиотеки.
"""

from __future__ import annotations


class WebDataError(RuntimeError):
    """iRacing недоступен, учётка неверна или /data ответил ошибкой."""


def _ir_data_client():
    """Класс `irDataClient` — ленивый импорт. Вынесен, чтобы тест подменял его.

    ВНИМАНИЕ исполнителю: сверь конструктор и имена методов с установленной
    версией `iracingdataapi` (`irDataClient(username=..., password=...)`,
    `get_cars`, `get_tracks`, `get_tracks_assets`, `member_info`,
    `stats_member_career`, `member_profile`, `stats_member_recent_races`,
    `member_chart_data`, `lookup_licenses`). Спека фиксирует эти имена.
    """
    from iracingdataapi.client import irDataClient

    return irDataClient


def authenticate(email: str, password: str) -> object:
    """Живой клиент iRacing или `WebDataError`.

    Проверку входа форсируем вызовом `member_info()`: конструктор в разных
    версиях библиотеки логинится лениво, а нам нужен ранний внятный отказ на
    неверной паре/отсутствии сети.
    """
    ir_data_client = _ir_data_client()
    try:
        live = ir_data_client(username=email, password=password)
        live.member_info()
    except Exception as exc:  # noqa: BLE001 — любой сбой SDK/сети -> один тип
        raise WebDataError(f"вход в iRacing не удался: {exc}") from exc
    return live
```

- [ ] **Step 5: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_client.py -v`
Expected: PASS (2 tests).

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock iracing_coach/webdata/client.py tests/test_webdata_client.py
git commit -m "feat(webdata): обёртка irDataClient с ленивым импортом и WebDataError"
```

---

## Task 4: Process login-state (`auth.py`)

**Files:**
- Create: `iracing_coach/webdata/auth.py`
- Create: `tests/fakes.py`
- Test: `tests/test_webdata_auth.py`

**Interfaces:**
- Consumes: `credentials.*`, `client.authenticate`, `client.WebDataError`.
- Produces:
  - `auth.has_credentials() -> bool`
  - `auth.client() -> object | None`  (cached live client, or silent login from saved creds; `None` if none / offline; never raises)
  - `auth.login(email: str, password: str) -> None`  (live check; on success saves creds + caches client/custid; raises `WebDataError` on failure — creds NOT saved)
  - `auth.logout() -> None`
  - `auth.member_custid() -> int | None`
  - `auth.reset()` (clears in-memory cache; for tests)

- [ ] **Step 1: Create the shared fake client**

Create `tests/fakes.py`:

```python
"""Подставной irDataClient для тестов онлайн-слоя (сеть не нужна).

Отдаёт заготовленные каталоги/профиль/ассеты и записывает вызовы. Имена методов
повторяют `iracingdataapi` (см. webdata/client._ir_data_client)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FakeIrClient:
    cust_id: int = 42
    calls: list[str] = field(default_factory=list)

    def _log(self, name: str) -> None:
        self.calls.append(name)

    def member_info(self) -> dict:
        self._log("member_info")
        return {"cust_id": self.cust_id, "display_name": "Test Driver"}

    def get_cars(self) -> list[dict]:
        self._log("get_cars")
        return [
            {"car_id": 111, "car_dirpath": "rt2000", "car_name": "Skip Barber RT2000",
             "categories": ["road"]},
            {"car_id": 222, "car_dirpath": "mx5 mx52016", "car_name": "Mazda MX-5",
             "categories": ["road"]},
        ]

    def get_tracks(self) -> list[dict]:
        self._log("get_tracks")
        return [
            {"track_id": 18, "track_dirpath": "okayama\\full", "track_name": "Okayama",
             "config_name": "Full", "category": "road", "track_config_length": 3.703,
             "corners_per_lap": 13},
        ]

    def get_tracks_assets(self) -> dict:
        self._log("get_tracks_assets")
        return {
            "18": {
                "track_map": "https://dqfp1ltauwzas.cloudfront.net/public/track-maps/18/",
                "track_map_layers": {
                    "background": "background.svg", "inactive": "inactive.svg",
                    "active": "active.svg", "pitroad": "pitroad.svg",
                    "start-finish": "start-finish.svg", "turns": "turns.svg",
                },
            }
        }

    def stats_member_career(self, cust_id: int) -> dict:
        self._log("stats_member_career")
        return {"stats": [{"category": "Road", "starts": 120, "wins": 8, "avg_finish_position": 6.2}]}

    def member_profile(self, cust_id: int) -> dict:
        self._log("member_profile")
        return {"member_info": {"display_name": "Test Driver", "member_since": "2019"}}

    def stats_member_recent_races(self, cust_id: int) -> dict:
        self._log("stats_member_recent_races")
        return {"races": [{"series_name": "GT3 Challenge", "finish_position": 3, "start_time": "2026-07-20"}]}

    def member_chart_data(self, cust_id: int, category_id: int = 2, chart_type: int = 1) -> dict:
        self._log("member_chart_data")
        return {"data": [{"when": "2026-06-01", "value": 3200}, {"when": "2026-07-01", "value": 3420}]}

    def lookup_licenses(self) -> list[dict]:
        self._log("lookup_licenses")
        return [{"license_group": 3, "group_name": "Class A"}]
```

- [ ] **Step 2: Write the failing auth test**

Create `tests/test_webdata_auth.py`:

```python
"""Состояние входа процесса: мягкий шлюз, тихий вход, logout."""

from __future__ import annotations

import pytest

from iracing_coach import settings as app_settings
from iracing_coach.webdata import auth, client, credentials
from fakes import FakeIrClient


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    auth.reset()
    yield
    auth.reset()


def test_login_saves_credentials_and_caches(isolated, monkeypatch):
    fake = FakeIrClient(cust_id=99)
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: fake)
    auth.login("me@example.com", "pw")
    assert credentials.has_credentials() is True
    assert auth.member_custid() == 99
    assert auth.client() is fake  # из памяти, второй раз не логинится


def test_failed_login_does_not_save(isolated, monkeypatch):
    def boom(e, p):
        raise client.WebDataError("bad login")

    monkeypatch.setattr(auth._client_mod, "authenticate", boom)
    with pytest.raises(client.WebDataError):
        auth.login("me@example.com", "wrong")
    assert credentials.has_credentials() is False


def test_client_silently_logs_in_from_saved_credentials(isolated, monkeypatch):
    credentials.set_credentials("me@example.com", "pw")
    fake = FakeIrClient()
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: fake)
    assert auth.client() is fake


def test_client_returns_none_when_offline(isolated, monkeypatch):
    credentials.set_credentials("me@example.com", "pw")

    def boom(e, p):
        raise client.WebDataError("no network")

    monkeypatch.setattr(auth._client_mod, "authenticate", boom)
    assert auth.client() is None  # деградирует, не бросает


def test_client_none_without_credentials(isolated):
    assert auth.client() is None
    assert auth.member_custid() is None


def test_logout_clears_everything(isolated, monkeypatch):
    fake = FakeIrClient()
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: fake)
    auth.login("me@example.com", "pw")
    auth.logout()
    assert credentials.has_credentials() is False
    assert auth.client() is None
    assert auth.member_custid() is None
```

- [ ] **Step 3: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_auth.py -v`
Expected: FAIL — no `auth` module.

- [ ] **Step 4: Write `auth.py`**

Create `iracing_coach/webdata/auth.py`:

```python
"""Состояние входа процесса — модульный синглтон.

«Аутентифицирован» для целей шлюза = в keyring лежит учётка (`has_credentials`).
Живой вход нужен для свежести онлайн-данных, но не блокирует локальный анализ:
`client()` при недоступном iRacing отдаёт `None`, а не бросает — потребители-
читатели деградируют. Единственный модуль `webdata/`, который импортирует
`api.py` (только ради шлюза).
"""

from __future__ import annotations

from . import client as _client_mod
from . import credentials

#: Закэшированный живой клиент и cust_id аутентифицированного пилота.
_client: object | None = None
_custid: int | None = None


def reset() -> None:
    """Сбросить кэш процесса (учётку в keyring не трогает). Для тестов и logout."""
    global _client, _custid
    _client = None
    _custid = None


def has_credentials() -> bool:
    """Есть ли сохранённая учётка. Проксирует в `credentials`; на нём guard."""
    return credentials.has_credentials()


def _extract_custid(live: object) -> int | None:
    try:
        return int(live.member_info().get("cust_id"))
    except Exception:  # noqa: BLE001 — нет cust_id не должно ронять вход
        return None


def client() -> object | None:
    """Живой клиент: из памяти, иначе тихий вход из сохранённой учётки.

    Нет учётки или вход не удался (офлайн/iRacing лёг) → None. Не бросает.
    """
    global _client, _custid
    if _client is not None:
        return _client
    creds = credentials.get_credentials()
    if creds is None:
        return None
    try:
        live = _client_mod.authenticate(*creds)
    except _client_mod.WebDataError:
        return None
    _client = live
    _custid = _extract_custid(live)
    return _client


def login(email: str, password: str) -> None:
    """Живая проверка входа. Успех: сохранить учётку, закэшировать клиент+custid.

    Провал бросает `WebDataError`, и учётка НЕ сохраняется — на диске не остаётся
    заведомо нерабочей пары.
    """
    global _client, _custid
    live = _client_mod.authenticate(email, password)  # бросит WebDataError
    _client = live
    _custid = _extract_custid(live)
    credentials.set_credentials(email, password)


def logout() -> None:
    """Стереть учётку и сбросить состояние процесса."""
    credentials.clear_credentials()
    reset()


def member_custid() -> int | None:
    """cust_id аутентифицированного пилота (для профиля). Тихо логинится при нужде."""
    if _custid is not None:
        return _custid
    if client() is None:
        return None
    return _custid
```

- [ ] **Step 5: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_auth.py -v`
Expected: PASS (6 tests).

- [ ] **Step 6: Commit**

```bash
git add iracing_coach/webdata/auth.py tests/fakes.py tests/test_webdata_auth.py
git commit -m "feat(webdata): состояние входа процесса, мягкий шлюз (auth.py)"
```

---

## Task 5: `.ibt`↔catalog matching (`match.py`)

**Files:**
- Create: `iracing_coach/webdata/match.py`
- Test: `tests/test_webdata_match.py`

**Interfaces:**
- Consumes: sqlite connection with `cars`, `tracks`, `catalog_cars`, `catalog_tracks`.
- Produces:
  - `match.normalize_path(value: str) -> str`  (canon: lowercase, `\`/`/`/whitespace → single space, collapsed, stripped)
  - `match.match_catalog(conn) -> tuple[int, int]`  (returns `(cars_matched, tracks_matched)`; sets `cars.ir_car_id`, `tracks.ir_track_id`; unmatched left at 0)

- [ ] **Step 1: Write the failing match test**

Create `tests/test_webdata_match.py`:

```python
"""Сопоставление путей .ibt ↔ каталог /data."""

from __future__ import annotations

import pytest

from iracing_coach import db
from iracing_coach.webdata import match


@pytest.mark.parametrize("raw, expected", [
    ("okayama\\full", "okayama full"),
    ("okayama full", "okayama full"),
    ("Okayama/Full", "okayama full"),
    ("  spa   grandprix ", "spa grandprix"),
    ("rt2000", "rt2000"),
])
def test_normalize_path_canonicalises(raw, expected):
    assert match.normalize_path(raw) == expected


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "m.db")
    yield c
    c.close()


def _seed(conn):
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (1, 'rt2000', 'RT2000')")
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (2, 'nocatalog', 'X')")
    conn.execute("INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'okayama full', 'Okayama')")
    conn.execute(
        "INSERT INTO catalog_cars (ir_car_id, dirpath, name) VALUES (111, 'rt2000', 'RT2000')"
    )
    conn.execute(
        "INSERT INTO catalog_tracks (ir_track_id, dirpath, name, config)"
        " VALUES (18, 'okayama\\full', 'Okayama', 'Full')"
    )
    conn.commit()


def test_match_sets_link_ids(conn):
    _seed(conn)
    cars, tracks = match.match_catalog(conn)
    assert (cars, tracks) == (1, 1)
    assert conn.execute("SELECT ir_car_id FROM cars WHERE id = 1").fetchone()[0] == 111
    assert conn.execute("SELECT ir_track_id FROM tracks WHERE id = 1").fetchone()[0] == 18


def test_unmatched_stays_zero(conn):
    _seed(conn)
    match.match_catalog(conn)
    assert conn.execute("SELECT ir_car_id FROM cars WHERE id = 2").fetchone()[0] == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_match.py -v`
Expected: FAIL — no `match` module.

- [ ] **Step 3: Write `match.py`**

Create `iracing_coach/webdata/match.py`:

```python
"""Сопоставление локальных машин/трасс с каталогом /data.

`.ibt` даёт `CarPath` (`rt2000`) и `TrackName` (`okayama full`); каталог — свои
`dirpath` (`okayama\\full`). Совпадение обычно точное после нормализации
разделителей и регистра. Несопоставленное молча остаётся с `ir_*_id = 0`:
онлайн-блоки для него просто не появятся, локальный анализ не страдает.
"""

from __future__ import annotations

import re
import sqlite3

_SEP = re.compile(r"[\\/\s]+")


def normalize_path(value: str) -> str:
    """Канон пути: нижний регистр, `\\`/`/`/пробелы → один пробел, схлопнуто."""
    return _SEP.sub(" ", value.strip()).lower()


def match_catalog(conn: sqlite3.Connection) -> tuple[int, int]:
    """Проставить `cars.ir_car_id` и `tracks.ir_track_id` по каталогу.

    Возвращает (сопоставлено машин, сопоставлено трасс). Идемпотентна: гоняется
    после каждой выгрузки каталогов в `sync`.
    """
    car_index = {
        normalize_path(row["dirpath"]): int(row["ir_car_id"])
        for row in conn.execute("SELECT ir_car_id, dirpath FROM catalog_cars")
        if row["dirpath"]
    }
    track_index = {
        normalize_path(row["dirpath"]): int(row["ir_track_id"])
        for row in conn.execute("SELECT ir_track_id, dirpath FROM catalog_tracks")
        if row["dirpath"]
    }

    cars_matched = 0
    for row in conn.execute("SELECT id, ir_path FROM cars"):
        ir_car_id = car_index.get(normalize_path(row["ir_path"]))
        if ir_car_id:
            conn.execute("UPDATE cars SET ir_car_id = ? WHERE id = ?", (ir_car_id, row["id"]))
            cars_matched += 1

    tracks_matched = 0
    for row in conn.execute("SELECT id, ir_name FROM tracks"):
        ir_track_id = track_index.get(normalize_path(row["ir_name"]))
        if ir_track_id:
            conn.execute(
                "UPDATE tracks SET ir_track_id = ? WHERE id = ?", (ir_track_id, row["id"])
            )
            tracks_matched += 1

    conn.commit()
    return cars_matched, tracks_matched
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_match.py -v`
Expected: PASS (7 tests).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/webdata/match.py tests/test_webdata_match.py
git commit -m "feat(webdata): сопоставление .ibt ↔ каталог с нормализацией путей"
```

---

## Task 6: Catalog + profile sync (`sync.py`)

**Files:**
- Create: `iracing_coach/webdata/sync.py`
- Test: `tests/test_webdata_sync.py`

**Interfaces:**
- Consumes: `db.connect`, `match.match_catalog`, `settings.load/save`, a client exposing the `FakeIrClient` method names.
- Produces:
  - `sync.SyncResult` dataclass: `cars: int`, `tracks: int`, `matched_cars: int`, `matched_tracks: int`, `profile: bool`
  - `sync.sync(client, *, db_path=None, settings_path=None) -> SyncResult`  (opens its own writer connection `connect(ensure_schema=True)`, writes catalogs + profile by full replace, matches, stamps `settings.last_sync`)

- [ ] **Step 1: Write the failing sync test**

Create `tests/test_webdata_sync.py`:

```python
"""sync наполняет catalog_* и member_profile, проставляет связки, ставит last_sync."""

from __future__ import annotations

import json

import pytest

from iracing_coach import db, settings as app_settings
from iracing_coach.webdata import sync
from fakes import FakeIrClient


@pytest.fixture
def paths(tmp_path, monkeypatch):
    db_path = tmp_path / "iracing.db"
    settings_path = tmp_path / "settings.json"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", settings_path)
    # Локальная машина/трасса, чтобы было что сопоставлять.
    conn = db.connect(db_path)
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (1, 'rt2000', 'RT2000')")
    conn.execute("INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'okayama full', 'Okayama')")
    conn.commit()
    conn.close()
    return db_path, settings_path


def test_sync_fills_catalogs_and_matches(paths):
    db_path, _ = paths
    result = sync.sync(FakeIrClient(cust_id=99), db_path=db_path)
    assert result.cars == 2 and result.tracks == 1
    assert result.matched_cars == 1 and result.matched_tracks == 1
    assert result.profile is True

    conn = db.connect(db_path, ensure_schema=False)
    assert conn.execute("SELECT COUNT(*) FROM catalog_cars").fetchone()[0] == 2
    assert conn.execute("SELECT ir_track_id FROM tracks WHERE id = 1").fetchone()[0] == 18
    row = conn.execute("SELECT map_base, map_layers FROM catalog_tracks WHERE ir_track_id = 18").fetchone()
    assert row["map_base"].endswith("/18/")
    assert json.loads(row["map_layers"])["turns"] == "turns.svg"
    snap = conn.execute("SELECT snapshot FROM member_profile WHERE custid = 99").fetchone()["snapshot"]
    conn.close()
    payload = json.loads(snap)
    assert "career" in payload and "irating_trend" in payload


def test_sync_replaces_previous_catalog(paths):
    db_path, _ = paths
    sync.sync(FakeIrClient(), db_path=db_path)
    sync.sync(FakeIrClient(), db_path=db_path)  # второй прогон не удваивает
    conn = db.connect(db_path, ensure_schema=False)
    assert conn.execute("SELECT COUNT(*) FROM catalog_cars").fetchone()[0] == 2
    conn.close()


def test_sync_stamps_last_sync(paths):
    db_path, settings_path = paths
    sync.sync(FakeIrClient(), db_path=db_path, settings_path=settings_path)
    assert app_settings.load(settings_path).last_sync != ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_sync.py -v`
Expected: FAIL — no `sync` module.

- [ ] **Step 3: Write `sync.py`**

Create `iracing_coach/webdata/sync.py`:

```python
"""Выгрузка каталогов/профиля/ассетов из /data → запись в кэш.

Модель «CLI/фон пишет кэш → HTTP читает кэш»: `sync` — путь записи, поэтому
открывает своё соединение `connect(ensure_schema=True)` и при необходимости
мигрирует базу до v5 (writer'ы мигрируют — инвариант «читатели не мигрируют» не
нарушается). Каждая группа пишется заменой (сначала DELETE, как `store_setup`),
чтобы исчезнувшая из каталога запись не висела. По завершении — отметка времени
в settings.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .. import db
from .. import settings as app_settings
from . import match


@dataclass
class SyncResult:
    cars: int = 0
    tracks: int = 0
    matched_cars: int = 0
    matched_tracks: int = 0
    profile: bool = False


def _write_cars(conn: sqlite3.Connection, cars: list[dict]) -> int:
    conn.execute("DELETE FROM catalog_cars")
    rows = [
        (
            int(c.get("car_id", 0)),
            c.get("car_dirpath", ""),
            c.get("car_name", ""),
            ",".join(c.get("categories", []) or []),
            json.dumps(c, ensure_ascii=False),
        )
        for c in cars
    ]
    conn.executemany(
        "INSERT OR REPLACE INTO catalog_cars (ir_car_id, dirpath, name, category, raw)"
        " VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    return len(rows)


def _write_tracks(conn: sqlite3.Connection, tracks: list[dict], assets: dict) -> int:
    conn.execute("DELETE FROM catalog_tracks")
    rows = []
    for t in tracks:
        track_id = int(t.get("track_id", 0))
        asset = assets.get(str(track_id), {}) if assets else {}
        rows.append((
            track_id,
            t.get("track_dirpath", ""),
            t.get("track_name", ""),
            t.get("config_name", ""),
            t.get("category", ""),
            float(t.get("track_config_length", 0) or 0),
            int(t.get("corners_per_lap", 0) or 0),
            asset.get("track_map", ""),
            json.dumps(asset.get("track_map_layers", {}), ensure_ascii=False),
            json.dumps(t, ensure_ascii=False),
        ))
    conn.executemany(
        "INSERT OR REPLACE INTO catalog_tracks"
        " (ir_track_id, dirpath, name, config, category, length_km, corners,"
        "  map_base, map_layers, raw) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    return len(rows)


def _write_profile(conn: sqlite3.Connection, client: object, cust_id: int) -> bool:
    """Единый JSON-снимок карьеры/лицензий/недавних гонок/тренда iRating."""
    snapshot = {
        "career": client.stats_member_career(cust_id=cust_id),
        "profile": client.member_profile(cust_id=cust_id),
        "recent_races": client.stats_member_recent_races(cust_id=cust_id),
        "irating_trend": client.member_chart_data(cust_id=cust_id),
        "licenses": client.lookup_licenses(),
    }
    conn.execute("DELETE FROM member_profile WHERE custid = ?", (cust_id,))
    conn.execute(
        "INSERT OR REPLACE INTO member_profile (custid, snapshot, fetched_at)"
        " VALUES (?, ?, ?)",
        (cust_id, json.dumps(snapshot, ensure_ascii=False),
         datetime.now(timezone.utc).isoformat()),
    )
    return True


def sync(client: object, *, db_path: str | Path | None = None,
         settings_path: str | Path | None = None) -> SyncResult:
    """Наполнить кэш из /data. Клиент передаётся (из фона после входа или из CLI)."""
    result = SyncResult()
    conn = db.connect(db_path or db.DEFAULT_DB_PATH, ensure_schema=True)
    try:
        conn.execute("BEGIN")
        result.cars = _write_cars(conn, client.get_cars())
        result.tracks = _write_tracks(conn, client.get_tracks(), client.get_tracks_assets())
        conn.execute("COMMIT")

        result.matched_cars, result.matched_tracks = match.match_catalog(conn)

        cust_id = int(client.member_info().get("cust_id", 0))
        if cust_id:
            conn.execute("BEGIN")
            result.profile = _write_profile(conn, client, cust_id)
            conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()

    settings = app_settings.load(settings_path)
    settings.last_sync = datetime.now(timezone.utc).isoformat()
    app_settings.save(settings, settings_path)
    return result
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_sync.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/webdata/sync.py tests/test_webdata_sync.py
git commit -m "feat(webdata): sync — каталоги, ассеты, профиль в кэш заменой"
```

---

## Task 7: CLI `iracing-coach sync`

**Files:**
- Modify: `iracing_coach/cli.py`
- Test: `tests/test_webdata_sync.py` (add CLI cases) or new `tests/test_cli_sync.py`

**Interfaces:**
- Consumes: `credentials.get_credentials`, `client.authenticate`, `client.WebDataError`, `sync.sync`.
- Produces: `cli.cmd_sync(args) -> int` (0 ok; 2 no credentials; 1 network/login failure); subparser `sync`.

- [ ] **Step 1: Write the failing CLI test**

Create `tests/test_cli_sync.py`:

```python
"""CLI iracing-coach sync: коды выхода и наполнение кэша."""

from __future__ import annotations

import pytest

from iracing_coach import cli, db, settings as app_settings
from iracing_coach.webdata import client, credentials
from fakes import FakeIrClient


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    db_path = tmp_path / "iracing.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    return db_path


def _run(monkeypatch, db_path):
    return cli.main(["--db", str(db_path), "sync"])


def test_sync_without_credentials_errors(isolated, monkeypatch):
    assert _run(monkeypatch, isolated) == 2


def test_sync_with_credentials_succeeds(isolated, monkeypatch):
    credentials.set_credentials("me@example.com", "pw")
    monkeypatch.setattr(cli, "_webdata_authenticate", lambda e, p: FakeIrClient())
    assert _run(monkeypatch, isolated) == 0
    conn = db.connect(isolated, ensure_schema=False)
    assert conn.execute("SELECT COUNT(*) FROM catalog_cars").fetchone()[0] == 2
    conn.close()


def test_sync_network_failure_is_nonzero(isolated, monkeypatch):
    credentials.set_credentials("me@example.com", "pw")

    def boom(e, p):
        raise client.WebDataError("no network")

    monkeypatch.setattr(cli, "_webdata_authenticate", boom)
    assert _run(monkeypatch, isolated) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_cli_sync.py -v`
Expected: FAIL — no `sync` subcommand / `_webdata_authenticate`.

- [ ] **Step 3: Add the command**

In `iracing_coach/cli.py`, add a lazy-import indirection (so `cli` import stays SDK-free) and the command. Add near the top-level functions:

```python
def _webdata_authenticate(email: str, password: str) -> object:
    """Косвенность для теста: реальный вход в iRacing через webdata.client."""
    from .webdata import client
    return client.authenticate(email, password)


def cmd_sync(args: argparse.Namespace) -> int:
    """Синхронизация онлайн-кэша: каталоги, ассеты, профиль пилота.

    Пишущий путь — мигрирует базу штатно. Нет учётки → инструкция и код 2; нет
    сети/провал входа → код 1, кэш не тронут.
    """
    from .webdata import client as webdata_client, credentials, sync as webdata_sync

    creds = credentials.get_credentials()
    if creds is None:
        print("нет учётки iRacing: войди через дашборд или задай её в настройках",
              file=sys.stderr)
        return 2
    try:
        live = _webdata_authenticate(*creds)
    except webdata_client.WebDataError as exc:
        print(f"вход в iRacing не удался: {exc}", file=sys.stderr)
        return 1

    result = webdata_sync.sync(live, db_path=args.db)
    print(
        f"машин {result.cars} (связано {result.matched_cars}),"
        f" трасс {result.tracks} (связано {result.matched_tracks}),"
        f" профиль {'да' if result.profile else 'нет'}"
    )
    return 0
```

Register the subparser in `build_parser` (after `stats`):

```python
    syncer = sub.add_parser("sync", help="синхронизировать онлайн-кэш iRacing (нужна учётка)")
    syncer.set_defaults(func=cmd_sync)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_cli_sync.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/cli.py tests/test_cli_sync.py
git commit -m "feat(cli): команда sync — синхронизация онлайн-кэша iRacing"
```

---

## Task 8: HTTP gateway + auth endpoints

**Files:**
- Modify: `iracing_coach/api.py`
- Test: `tests/test_webdata_api.py`

**Interfaces:**
- Consumes: `webdata.auth` (`has_credentials`, `client`, `login`, `logout`), `webdata.client.WebDataError`, FastAPI `Depends`, `BackgroundTasks`, `RedirectResponse`.
- Produces:
  - `api.require_auth()` dependency (raises `HTTPException(401)` if not `auth.has_credentials()`)
  - `api._require_page() -> RedirectResponse | None`
  - `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/status`
  - `require_auth` applied to protected data endpoints; page guards on `/analysis`, `/profile`, `/settings`

- [ ] **Step 1: Write the failing gateway test**

Create `tests/test_webdata_api.py`:

```python
"""Шлюз и ручки аутентификации на TestClient (сеть не нужна)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import build_ibt, synth_session
from iracing_coach import api, db, ingest, settings as app_settings
from iracing_coach.webdata import auth, client as webdata_client, credentials
from fakes import FakeIrClient


@pytest.fixture
def client(tmp_path, monkeypatch, fake_keyring):
    db_path = tmp_path / "iracing.db"
    conn = db.connect(db_path)
    ibt = build_ibt(tmp_path / "synth.ibt", synth_session())
    ingest.import_file(conn, ibt, tmp_path / "laps")
    ingest.analyse(conn)
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    auth.reset()
    tc = TestClient(api.app, follow_redirects=False)
    yield tc
    auth.reset()


def test_protected_api_401_without_credentials(client):
    assert client.get("/api/sessions").status_code == 401


def test_page_redirects_without_credentials(client):
    resp = client.get("/analysis")
    assert resp.status_code == 302
    assert resp.headers["location"] == "/"


def test_open_routes_stay_open(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/auth/status").status_code == 200


def test_login_success_authorises_and_syncs(client, monkeypatch):
    fake = FakeIrClient()
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: fake)
    synced = {}
    monkeypatch.setattr(api, "_background_sync", lambda: synced.setdefault("ran", True))
    resp = client.post("/api/auth/login", json={"email": "me@example.com", "password": "pw"})
    assert resp.status_code == 200 and resp.json()["ok"] is True
    assert credentials.has_credentials() is True
    assert client.get("/api/sessions").status_code == 200  # теперь пускает
    assert synced.get("ran") is True


def test_login_failure_is_401(client, monkeypatch):
    def boom(e, p):
        raise webdata_client.WebDataError("bad login")

    monkeypatch.setattr(auth._client_mod, "authenticate", boom)
    resp = client.post("/api/auth/login", json={"email": "me@example.com", "password": "x"})
    assert resp.status_code == 401
    assert credentials.has_credentials() is False


def test_status_reports_state(client, monkeypatch):
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: FakeIrClient())
    client.post("/api/auth/login", json={"email": "me@example.com", "password": "pw"})
    body = client.get("/api/auth/status").json()
    assert body["authenticated"] is True
    assert body["email"] == "me@example.com"


def test_logout_clears(client, monkeypatch):
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: FakeIrClient())
    client.post("/api/auth/login", json={"email": "me@example.com", "password": "pw"})
    assert client.post("/api/auth/logout").json()["ok"] is True
    assert credentials.has_credentials() is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_api.py -v`
Expected: FAIL — no gateway/endpoints; `/api/sessions` returns 200 without creds.

- [ ] **Step 3: Add imports and gateway helpers to `api.py`**

In `iracing_coach/api.py`, extend the FastAPI imports and add `webdata.auth`:

```python
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
```

Add to the project imports block (line ~21):

```python
from .webdata import auth as webdata_auth
```

Add the gateway helpers after `app = FastAPI(...)`:

```python
# -- шлюз аутентификации ------------------------------------------------------
#
# Мягкий: guard стоит на факте сохранённой учётки (`has_credentials`), а не на
# живом входе. `api.py` импортирует только `webdata.auth` — `has_credentials` не
# тянет `iracingdataapi`, поэтому SDK на импорте не подгружается (Инвариант).


def require_auth() -> None:
    """Зависимость для защищённых /api/*: без учётки — 401 с диагностикой."""
    if not webdata_auth.has_credentials():
        raise HTTPException(401, "нужен вход в аккаунт iRacing")


def _require_page() -> RedirectResponse | None:
    """Guard страниц дашборда: без учётки — редирект на страницу входа."""
    if not webdata_auth.has_credentials():
        return RedirectResponse("/", status_code=302)
    return None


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
```

- [ ] **Step 4: Add the auth endpoints**

Add to `api.py` (a new section, e.g. after the profile section):

```python
# -- аутентификация онлайн-слоя ----------------------------------------------


class LoginBody(BaseModel):
    email: str
    password: str


@app.post("/api/auth/login")
def auth_login(body: LoginBody, background: BackgroundTasks) -> dict:
    """Живой вход в iRacing. Успех: фоновый sync + {ok:true}; провал: 401."""
    from .webdata import client as webdata_client
    email = body.email.strip()
    if not email or not body.password:
        raise HTTPException(422, "нужны email и пароль")
    try:
        webdata_auth.login(email, body.password)
    except webdata_client.WebDataError as exc:
        raise HTTPException(401, str(exc)) from exc
    background.add_task(_background_sync)
    return {"ok": True}


@app.post("/api/auth/logout")
def auth_logout() -> dict:
    """Выход: чистит keyring, email и состояние процесса."""
    webdata_auth.logout()
    return {"ok": True}


@app.get("/api/auth/status")
def auth_status() -> dict:
    """Состояние входа для фронта: что рисовать (логин / дашборд / офлайн-баннер)."""
    settings = app_settings.load()
    return {
        "authenticated": webdata_auth.has_credentials(),
        "email": settings.iracing_email,
        "online": webdata_auth.client() is not None,
        "last_sync": settings.last_sync,
    }
```

- [ ] **Step 5: Apply the guard to protected data endpoints and pages**

Add `dependencies=[Depends(require_auth)]` to each protected data route decorator. Protected: `/api/sessions`, `/api/sessions/{session_id}/laps`, `/api/laps/{lap_id}`, `/api/laps/{lap_id}/trace`, `/api/tracks/{track_id}/cars/{car_id}/turns` (GET/PATCH), the notes routes, `/api/compare`, `/api/laps/{lap_id}/ideal`, `/api/ai/status`, `/api/sessions/{session_id}/setup`, `/api/sessions/{session_id}/engineer`, `/api/threads/{thread_id}/messages`, `/api/threads/{thread_id}`, `/api/profile`. Leave **open**: `/api/settings*`, `/api/auth/*`, `/`, `/static/*`.

Example (apply the same edit shape to each):

```python
@app.get("/api/sessions", dependencies=[Depends(require_auth)])
def sessions() -> list[dict]:
    ...
```

Guard the pages `/analysis`, `/profile`, `/settings`:

```python
@app.get("/analysis")
def analysis() -> FileResponse | RedirectResponse:
    return _require_page() or FileResponse(WEB_DIR / "analysis.html")


@app.get("/profile")
def profile_page() -> FileResponse | RedirectResponse:
    return _require_page() or FileResponse(WEB_DIR / "profile.html")


@app.get("/settings")
def settings_page() -> FileResponse | RedirectResponse:
    return _require_page() or FileResponse(WEB_DIR / "settings.html")
```

- [ ] **Step 6: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_api.py -v`
Expected: PASS (7 tests).

- [ ] **Step 7: Run the existing API suites to catch guard regressions**

Run: `uv run pytest tests/test_api.py tests/test_ai_api.py -v`
Expected: some may now 401. Fix by having those fixtures set credentials before requests — add to each `client` fixture body, after DB setup:

```python
    from iracing_coach.webdata import auth, credentials  # noqa: E402
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    credentials.set_credentials("me@example.com", "pw")
    auth.reset()
```

Requires the `fake_keyring` fixture argument and importing `settings as app_settings` in those test modules. Re-run until green.

- [ ] **Step 8: Commit**

```bash
git add iracing_coach/api.py tests/test_webdata_api.py tests/test_api.py tests/test_ai_api.py
git commit -m "feat(api): мягкий шлюз аутентификации + ручки /api/auth/*"
```

---

## Task 9: Login gate on `web/index.html`

**Files:**
- Modify: `web/index.html`
- Verify: browser preview

**Interfaces:**
- Consumes: `GET /api/auth/status`, `POST /api/auth/login`. Uses the project's no-build Vue (`/static/vendor/vue.global.prod.js`), like `analysis.html`.

- [ ] **Step 1: Confirm the vendored Vue path**

Run: `uv run python -c "import pathlib; print([p.name for p in pathlib.Path('web/vendor').iterdir()])"`
Expected: lists `vue.global.prod.js` (confirm exact filename to reference below).

- [ ] **Step 2: Mount a Vue login gate**

In `web/index.html`, before `</body>`, add the Vue app and a login form that overlays the two cards. Replace the static `.cards` block with a Vue-controlled region:

Wrap the existing `.cards` div and add a login card. Add `id="app"` to `.content`, and inside it:

```html
    <!-- Гейт входа: пока нет сохранённой учётки — форма; после — карточки. -->
    <form v-if="!authenticated" class="card" style="width:340px" @submit.prevent="submit">
      <div class="card-eyebrow"><span>iRacing</span></div>
      <div class="card-title">Sign in</div>
      <input v-model="email" type="email" placeholder="email"
             style="width:100%;padding:10px;margin-top:8px;border-radius:8px;border:1px solid rgba(255,255,255,.2);background:rgba(0,0,0,.3);color:var(--ink)">
      <input v-model="password" type="password" placeholder="password"
             style="width:100%;padding:10px;margin-top:8px;border-radius:8px;border:1px solid rgba(255,255,255,.2);background:rgba(0,0,0,.3);color:var(--ink)">
      <button :disabled="busy" type="submit"
              style="margin-top:12px;padding:10px 16px;border-radius:8px;cursor:pointer">
        {{ busy ? '…' : 'Enter' }}
      </button>
      <div v-if="error" class="card-note" style="color:#ff8a8a">{{ error }}</div>
    </form>

    <div v-else class="cards">
      <div class="card card-soon" aria-disabled="true">
        <div class="card-eyebrow"><span class="card-dot"></span><span>Live — soon</span></div>
        <div class="card-title">Live Telemetry</div>
        <div class="card-note">Real-time inputs, delta &amp; racing line while you drive</div>
      </div>
      <a class="card" href="/analysis">
        <div class="card-eyebrow"><span>Review</span></div>
        <div class="card-title">Previous Runs Analysis</div>
        <div class="card-note">Break down past sessions, laps &amp; consistency</div>
      </a>
    </div>
```

Add before `</body>`:

```html
<script src="/static/vendor/vue.global.prod.js"></script>
<script>
  const { createApp } = Vue;
  createApp({
    data() { return { authenticated: false, email: '', password: '', busy: false, error: '' }; },
    async mounted() {
      const r = await fetch('/api/auth/status');
      this.authenticated = r.ok && (await r.json()).authenticated;
    },
    methods: {
      async submit() {
        this.busy = true; this.error = '';
        try {
          const r = await fetch('/api/auth/login', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: this.email, password: this.password }),
          });
          if (r.ok) { window.location.href = '/analysis'; return; }
          const body = await r.json().catch(() => ({}));
          this.error = body.detail || 'вход не удался';
        } catch (e) { this.error = String(e); }
        finally { this.busy = false; }
      },
    },
  }).mount('#app');
</script>
```

Add `id="app"` to the existing `<div class="content">`.

- [ ] **Step 3: Verify in the browser**

Start the server and open the page:
- `preview_start` with `{name: "api"}` (see `.claude/launch.json`).
- Navigate to `/`. With no saved credentials, `read_page` should show the Sign-in form (not the cards).
- `read_console_messages` — no errors, Vue mounted.

Then confirm the authenticated branch: set credentials via `uv run python -c "from iracing_coach.webdata import credentials; credentials.set_credentials('me@example.com','pw')"`, reload `/`, confirm the two cards render. (Delete afterwards with `credentials.clear_credentials()` so the dev DB stays clean.)

- [ ] **Step 4: Screenshot proof and commit**

`computer {action: "screenshot"}` of the login gate.

```bash
git add web/index.html
git commit -m "feat(web): гейт входа на index.html — форма email/пароль"
```

---

## Task 10: Catalog read endpoints

**Files:**
- Modify: `iracing_coach/api.py`
- Test: `tests/test_webdata_api.py` (add cases)

**Interfaces:**
- Consumes: `_rows`, `require_auth`.
- Produces: `GET /api/catalog/cars`, `GET /api/catalog/tracks` (protected; read cache; empty when unsynced — not an error).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_webdata_api.py`:

```python
def _authorise(client, monkeypatch):
    from iracing_coach.webdata import auth
    monkeypatch.setattr(auth._client_mod, "authenticate", lambda e, p: FakeIrClient())
    client.post("/api/auth/login", json={"email": "me@example.com", "password": "pw"})


def test_catalog_cars_empty_when_unsynced(client, monkeypatch):
    _authorise(client, monkeypatch)
    resp = client.get("/api/catalog/cars")
    assert resp.status_code == 200 and resp.json() == []


def test_catalog_cars_after_sync(client, monkeypatch):
    _authorise(client, monkeypatch)
    from iracing_coach.webdata import sync
    sync.sync(FakeIrClient(), db_path=db.DEFAULT_DB_PATH)
    cars = client.get("/api/catalog/cars").json()
    assert any(c["name"] == "Mazda MX-5" for c in cars)
    tracks = client.get("/api/catalog/tracks").json()
    assert any(t["name"] == "Okayama" for t in tracks)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_api.py -k catalog -v`
Expected: FAIL — routes 404.

- [ ] **Step 3: Add the endpoints**

In `iracing_coach/api.py`:

```python
@app.get("/api/catalog/cars", dependencies=[Depends(require_auth)])
def catalog_cars() -> list[dict]:
    """Каталог машин из кэша. Пусто — ещё не синхронизировано, это не ошибка."""
    return _rows(
        "SELECT ir_car_id, dirpath, name, category FROM catalog_cars ORDER BY name"
    )


@app.get("/api/catalog/tracks", dependencies=[Depends(require_auth)])
def catalog_tracks() -> list[dict]:
    """Каталог трасс из кэша (метаданные + базовый URL карты)."""
    return _rows(
        "SELECT ir_track_id, dirpath, name, config, category, length_km, corners,"
        " map_base FROM catalog_tracks ORDER BY name, config"
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_api.py -k catalog -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/api.py tests/test_webdata_api.py
git commit -m "feat(api): ручки /api/catalog/cars|tracks из кэша"
```

---

## Task 11: Profile merge (offline + online career)

**Files:**
- Modify: `iracing_coach/profile.py`
- Test: `tests/test_profile.py` (add case)

**Interfaces:**
- Consumes: `member_profile` table.
- Produces: `profile.career_snapshot(conn) -> dict | None`; `profile.build` result gains `"career"` key (`None` when no snapshot).

- [ ] **Step 1: Write the failing test**

Append to `tests/test_profile.py`:

```python
import json


def test_build_includes_career_when_snapshot_present(tmp_path):
    from iracing_coach import db, profile
    conn = db.connect(tmp_path / "p.db")
    conn.execute(
        "INSERT INTO member_profile (custid, snapshot) VALUES (99, ?)",
        (json.dumps({"career": {"stats": [{"category": "Road", "starts": 10}]},
                     "irating_trend": {"data": [{"when": "2026-07", "value": 3400}]}}),),
    )
    conn.commit()
    result = profile.build(conn)
    assert result["career"] is not None
    assert result["career"]["irating_trend"]["data"][0]["value"] == 3400
    conn.close()


def test_build_career_is_none_without_snapshot(tmp_path):
    from iracing_coach import db, profile
    conn = db.connect(tmp_path / "p.db")
    assert profile.build(conn)["career"] is None
    conn.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_profile.py -k career -v`
Expected: FAIL — `build` has no `career` key.

- [ ] **Step 3: Add `career_snapshot` and merge into `build`**

In `iracing_coach/profile.py`, add:

```python
import json


def career_snapshot(conn: sqlite3.Connection) -> dict | None:
    """Онлайн-снимок карьеры из member_profile (самый свежий). None — нет данных.

    Слияние офлайн+онлайн — на бэкенде: страница получает единый объект.
    """
    row = conn.execute(
        "SELECT snapshot FROM member_profile ORDER BY fetched_at DESC LIMIT 1"
    ).fetchone()
    if row is None or not row["snapshot"]:
        return None
    try:
        return json.loads(row["snapshot"])
    except (json.JSONDecodeError, TypeError):
        return None
```

Extend `build`:

```python
def build(conn: sqlite3.Connection) -> dict:
    """Полный профиль для страницы: офлайн-скиллы плюс онлайн-карьера, если есть."""
    return {
        "driver": driver_identity(conn),
        "favorites": favorites(conn),
        "skills": skills(conn),
        "best_laps": best_laps(conn),
        "career": career_snapshot(conn),
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_profile.py -v`
Expected: PASS (including the new cases).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/profile.py tests/test_profile.py
git commit -m "feat(profile): слияние офлайн-профиля с онлайн-карьерой из кэша"
```

---

## Task 12: Profile page — career block + iRating trend

**Files:**
- Modify: `web/profile.html`
- Verify: browser preview

**Interfaces:**
- Consumes: `GET /api/profile` (now carries `career`). Uses the page's existing Vue app and its SVG-radar pattern.

- [ ] **Step 1: Read the current profile page structure**

Read `web/profile.html` to locate the Vue app's `data`/`mounted` and the skill-radar SVG, so the new block matches the established style (local fonts, `computed`, no external requests).

- [ ] **Step 2: Add the career block and iRating sparkline**

In the profile Vue app, the `/api/profile` response already flows into the component; bind a `career` computed:

```javascript
    computed: {
      career() { return this.profile && this.profile.career; },
      iratingTrend() {
        const data = this.career && this.career.irating_trend && this.career.irating_trend.data;
        if (!data || !data.length) return '';
        const xs = data.map((_, i) => i / (data.length - 1 || 1));
        const vals = data.map(d => d.value);
        const lo = Math.min(...vals), hi = Math.max(...vals) || 1;
        return data.map((d, i) =>
          `${(xs[i] * 300).toFixed(1)},${(80 - (d.value - lo) / (hi - lo || 1) * 76).toFixed(1)}`
        ).join(' ');
      },
    },
```

Add to the template (after the skill radar), rendering only when `career` exists — no `career` → block absent:

```html
    <section v-if="career" class="panel">
      <h2>Official career</h2>
      <table>
        <tr v-for="c in (career.career && career.career.stats) || []" :key="c.category">
          <td>{{ c.category }}</td>
          <td>{{ c.starts }} starts</td>
          <td>{{ c.wins }} wins</td>
          <td>avg {{ c.avg_finish_position }}</td>
        </tr>
      </table>
      <svg v-if="iratingTrend" viewBox="0 0 300 80" width="100%" height="80" aria-label="iRating trend">
        <polyline :points="iratingTrend" fill="none" stroke="#7fd1ff" stroke-width="2"/>
      </svg>
    </section>
```

(Match `panel`/`table` to the page's existing class names discovered in Step 1.)

- [ ] **Step 3: Verify in the browser**

- Populate a snapshot: `uv run python -c "from iracing_coach import db; import json; c=db.connect(); c.execute('INSERT OR REPLACE INTO member_profile (custid,snapshot) VALUES (1,?)',(json.dumps({'career':{'stats':[{'category':'Road','starts':120,'wins':8,'avg_finish_position':6.2}]},'irating_trend':{'data':[{'when':'2026-06','value':3200},{'when':'2026-07','value':3420}]}}),)); c.commit(); c.close()"` (guard the dev DB; remove the row afterward).
- Ensure credentials are set (page is guarded). Navigate to `/profile`, `read_page` to confirm the career table and the trend polyline render; `read_console_messages` clean.

- [ ] **Step 4: Screenshot and commit**

```bash
git add web/profile.html
git commit -m "feat(web): профиль — блок карьеры и график тренда iRating"
```

---

## Task 13: Track-map data plumbing

**Files:**
- Modify: `iracing_coach/api.py`
- Test: `tests/test_webdata_api.py` (add case)

**Interfaces:**
- Consumes: `lap_detail`'s existing join to `sessions`/`tracks`; `catalog_tracks` via `tracks.ir_track_id`.
- Produces: `lap_detail` response gains `"track_map": {"base": str, "layers": dict} | None`.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_webdata_api.py`:

```python
def test_lap_detail_carries_track_map_after_sync(client, monkeypatch):
    _authorise(client, monkeypatch)
    from iracing_coach.webdata import sync
    # Привяжем локальную трассу синтетической базы к каталожной вручную для теста.
    conn = db.connect(db.DEFAULT_DB_PATH)
    conn.execute("UPDATE tracks SET ir_name = 'okayama full'")
    conn.commit(); conn.close()
    sync.sync(FakeIrClient(), db_path=db.DEFAULT_DB_PATH)

    lap_id = client.get("/api/sessions").json()[0]["id"]
    laps = client.get(f"/api/sessions/{lap_id}/laps").json()
    detail = client.get(f"/api/laps/{laps[0]['id']}").json()
    assert detail["track_map"] is not None
    assert detail["track_map"]["base"].endswith("/18/")
    assert "turns" in detail["track_map"]["layers"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_api.py -k track_map -v`
Expected: FAIL — `track_map` key absent.

- [ ] **Step 3: Add the lookup to `lap_detail`**

In `iracing_coach/api.py`, inside `lap_detail`'s `with _conn()` block (after the `reference` query), add:

```python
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
```

Add `track_map` to the returned dict:

```python
    return {
        "lap": dict(lap),
        "metrics": metrics,
        "findings": findings,
        "reference_lap_id": reference["lap_id"] if reference else None,
        "track_map": track_map,
    }
```

(`json` is already imported at the top of `api.py`.)

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_api.py -k track_map -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/api.py tests/test_webdata_api.py
git commit -m "feat(api): URL карты трассы в ответе lap_detail через связку каталога"
```

---

## Task 14: Track map on `web/analysis.html`

**Files:**
- Modify: `web/analysis.html`
- Verify: browser preview

**Interfaces:**
- Consumes: `track_map` from `/api/laps/{id}`. Uses the page's existing Vue reactivity (add the map as one more source folded into the selected-track view).

- [ ] **Step 1: Read the current analysis page**

Read `web/analysis.html` to locate where `/api/laps/{id}` data lands and where the turns table renders — the map goes beside the turns table.

- [ ] **Step 2: Add the map render**

Bind `trackMap` from the lap-detail response into `data`, and render stacked CDN layers (active + turns) with `<img>`. This is the project's first deliberate external request (documented in the spec's "Осознанные отступления"):

```html
    <div v-if="trackMap" class="track-map" style="position:relative;min-width:280px">
      <img :src="trackMap.base + trackMap.layers.active" alt="track"
           style="width:100%;display:block" loading="lazy">
      <img :src="trackMap.base + trackMap.layers.turns" alt="turn numbers"
           style="position:absolute;inset:0;width:100%" loading="lazy">
    </div>
```

In the lap-detail loader, set `this.trackMap = data.track_map;` (guard the stale-response counter already in place). No `ir_track_id`/map → `track_map` is `null` → block absent.

- [ ] **Step 3: Verify in the browser**

- With credentials set and the track linked+synced (as in Task 13's manual steps against the dev DB), navigate to `/analysis`, select the session/lap, `read_page` to confirm the `.track-map` block, and `read_network_requests` to confirm the two CDN image requests fire. (Real CDN may or may not resolve for the synthetic `track_id=18`; the presence of the requests and the `<img>` elements is the checkpoint. A real track validates visually.)
- `read_console_messages` — no CSP/errors from the app itself.

- [ ] **Step 4: Screenshot and commit**

```bash
git add web/analysis.html
git commit -m "feat(web): карта трассы с CDN iRacing рядом с таблицей поворотов"
```

---

## Task 15: Settings page — iRacing connection status

**Files:**
- Modify: `web/settings.html`
- Verify: browser preview

**Interfaces:**
- Consumes: `GET /api/auth/status`, `POST /api/auth/logout`, and a Sync trigger. Add a small `POST /api/auth/sync` endpoint (foreground) so the button has a target.

- [ ] **Step 1: Add a manual sync endpoint (test-first)**

Append to `tests/test_webdata_api.py`:

```python
def test_manual_sync_endpoint(client, monkeypatch):
    _authorise(client, monkeypatch)
    resp = client.post("/api/auth/sync")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
```

Run: `uv run pytest tests/test_webdata_api.py -k manual_sync -v` → FAIL.

Add to `iracing_coach/api.py`:

```python
@app.post("/api/auth/sync", dependencies=[Depends(require_auth)])
def auth_sync() -> dict:
    """Ручная синхронизация из настроек. Офлайн (нет живого клиента) — 503."""
    from .webdata import sync as webdata_sync
    live = webdata_auth.client()
    if live is None:
        raise HTTPException(503, "iRacing недоступен — синхронизация пропущена")
    result = webdata_sync.sync(live)
    return {"ok": True, "cars": result.cars, "tracks": result.tracks,
            "profile": result.profile}
```

Run again → PASS.

- [ ] **Step 2: Read the current settings page and add the connection panel**

Read `web/settings.html`. Add a panel bound to the page's Vue app:

```html
    <section class="panel">
      <h2>iRacing</h2>
      <p v-if="auth.authenticated">Вошёл как {{ auth.email }} · {{ auth.online ? 'online' : 'offline' }}</p>
      <p v-else>Не выполнен вход</p>
      <p class="muted" v-if="auth.last_sync">Последняя синхронизация: {{ auth.last_sync }}</p>
      <button @click="doSync" :disabled="syncing">{{ syncing ? '…' : 'Синхронизировать' }}</button>
      <button @click="doLogout">Выйти</button>
      <span v-if="syncMsg" class="muted">{{ syncMsg }}</span>
    </section>
```

Add to the Vue app:

```javascript
    // в data(): auth: {}, syncing: false, syncMsg: ''
    async mounted() { /* ...existing... */ this.auth = await (await fetch('/api/auth/status')).json(); },
    methods: {
      async doSync() {
        this.syncing = true; this.syncMsg = '';
        const r = await fetch('/api/auth/sync', { method: 'POST' });
        const b = await r.json().catch(() => ({}));
        this.syncMsg = r.ok ? `машин ${b.cars}, трасс ${b.tracks}` : (b.detail || 'ошибка');
        this.auth = await (await fetch('/api/auth/status')).json();
        this.syncing = false;
      },
      async doLogout() { await fetch('/api/auth/logout', { method: 'POST' }); window.location.href = '/'; },
    },
```

- [ ] **Step 3: Verify in the browser**

With credentials set, navigate to `/settings`, `read_page` to confirm the panel shows the email and buttons; click Sync via `computer` and confirm `syncMsg` updates (fake data won't be present on real CDN but the endpoint returns counts). `read_console_messages` clean.

- [ ] **Step 4: Commit**

```bash
git add iracing_coach/api.py web/settings.html tests/test_webdata_api.py
git commit -m "feat(web): настройки — статус iRacing, кнопки Синхронизировать/Выйти"
```

---

## Task 16: Full-suite verification + docs

**Files:**
- Modify: `README.md` (if it documents CLI commands), `CLAUDE.md` (commands section)
- Verify: full test run

- [ ] **Step 1: Run the entire suite**

Run: `uv run pytest`
Expected: all pass (prior baseline was 104 passed, 8 skipped; new tests add to the passed count). Fix any regressions before proceeding.

- [ ] **Step 2: Confirm the additive-layer invariant by import graph**

Run:

```bash
uv run python -c "import iracing_coach.ingest, iracing_coach.ibt; import sys; assert not any(m.startswith('iracing_coach.webdata') for m in sys.modules), 'ядро тянет webdata'; assert 'iracingdataapi' not in sys.modules, 'SDK подгрузился на импорте'; print('ok: ядро чистое')"
```

Expected: `ok: ядро чистое`.

Run:

```bash
uv run python -c "import iracing_coach.api; import sys; assert 'iracingdataapi' not in sys.modules, 'api тянет SDK'; print('ok: api без SDK')"
```

Expected: `ok: api без SDK`.

- [ ] **Step 3: Update the commands docs**

In `CLAUDE.md`, add to the commands block:

```bash
uv run iracing-coach sync                   # синхронизировать онлайн-кэш iRacing (нужна учётка)
```

Add a short note to the architecture section describing `webdata/` as the additive online layer behind the soft auth gateway, mirroring the `ai/` description.

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md README.md
git commit -m "docs: онлайн-слой webdata — команда sync и заметка об архитектуре"
```

---

## Self-Review

**Spec coverage:**
- §1 package isolation → Tasks 1,3,4,5,6 (+ Task 16 invariant check).
- §2 auth + soft gateway → Task 4 (auth.py), Task 8 (login flow, background sync).
- §3 gateway boundaries (pages 302, api 401, open routes) → Task 8; CLI stays account-free → Tasks 7,16.
- §4 schema v5 → Task 2.
- §5 matching → Task 5.
- §6 sync → Task 6.
- §7 read consumers (`/api/catalog/*`, `/api/profile` merge, track-map plumbing) → Tasks 10,11,13.
- §8 frontend (index login, profile career+trend, analysis map, settings status) → Tasks 9,12,14,15.
- §9 CLI sync → Task 7.
- §10 errors/degradation → covered by auth `client()`→None (Task 4), background sync swallow (Task 8), manual sync 503 (Task 15), CLI exit codes (Task 7).
- §11 tests (fake client, fake keyring, sync, match, migration v4→v5, gateway, degradation) → Tasks 1–8,10,11,13.
- §12 dependency → Task 3.
- Milestones M1(Tasks 1–4,7,8,9,15)/M2(5,6,10)/M3(11,12)/M4(13,14) all mapped.

**Placeholder scan:** all code steps carry full code; frontend Tasks 9/12/14/15 include real snippets plus a Step 1 read to match existing class names (necessary because the page templates are large and not reproduced here — the snippets are complete, the read only aligns class names).

**Type consistency:** `authenticate` returns a live client (Tasks 3,4); `auth.client()`/`member_custid()` names consistent across Tasks 4,8; `match.match_catalog` returns `(cars, tracks)` used in Task 6; `sync.sync(client, *, db_path, settings_path)` signature consistent Tasks 6,7,8,15; `SyncResult` fields (`cars,tracks,matched_cars,matched_tracks,profile`) consistent Tasks 6,7,15; `require_auth`/`_require_page`/`_background_sync` consistent Task 8; settings fields `iracing_email`/`last_sync` consistent Tasks 1,6,8.
