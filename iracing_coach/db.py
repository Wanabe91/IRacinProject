"""Хранилище знаний: SQLite для метаданных и метрик.

Трассировки кругов сюда не кладём — они лежат рядом в Parquet. Причина в
объёме: сырой круг весит около 6 МБ, приведённый к сетке — 78 КБ, и тысяча
кругов в колоночном формате читается пачкой быстрее, чем построчно из БД.

Метрики хранятся в длинном формате (ключ-значение), а не колонками: набор
метрик будет расти с каждой новой идеей, и миграция схемы на каждую из них
быстро станет тормозом.

Форма схемы версионируется через `PRAGMA user_version`; см. `SCHEMA_VERSION` и
`MIGRATIONS` ниже. `SCHEMA` — это форма *текущей* версии и применяется только к
пустому файлу; уже существующие базы доводятся до неё шагами миграций.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from pathlib import Path

from .setup import SetupParam

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id            INTEGER PRIMARY KEY,
    ir_name       TEXT NOT NULL UNIQUE,
    display_name  TEXT NOT NULL,
    config        TEXT NOT NULL DEFAULT '',
    length_m      REAL NOT NULL DEFAULT 0,
    num_turns     INTEGER NOT NULL DEFAULT 0,
    -- Связка с каталогом /data (v5). В конце таблицы: миграция добавляет ALTER
    -- TABLE ADD COLUMN, а он дописывает колонки в хвост — свежая и мигрированная
    -- базы обязаны совпасть по форме.
    ir_track_id   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS cars (
    id            INTEGER PRIMARY KEY,
    ir_path       TEXT NOT NULL UNIQUE,
    screen_name   TEXT NOT NULL,
    -- Связка с каталогом /data (v5). В конце таблицы: миграция добавляет ALTER
    -- TABLE ADD COLUMN, а он дописывает колонки в хвост — свежая и мигрированная
    -- базы обязаны совпасть по форме.
    ir_car_id     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
    id            INTEGER PRIMARY KEY,
    ibt_path      TEXT NOT NULL,
    file_hash     TEXT NOT NULL UNIQUE,
    track_id      INTEGER NOT NULL REFERENCES tracks(id),
    car_id        INTEGER NOT NULL REFERENCES cars(id),
    session_type  TEXT NOT NULL DEFAULT '',
    started_at    TEXT NOT NULL DEFAULT '',
    tick_rate     INTEGER NOT NULL DEFAULT 60,
    imported_at   TEXT NOT NULL DEFAULT (datetime('now')),
    -- Идентичность пилота (v4). В конце таблицы намеренно: миграция добавляет их
    -- через ALTER TABLE ADD COLUMN, а он дописывает колонки в хвост — свежая
    -- база и мигрированная обязаны совпасть по форме (test_old_database...).
    driver_name   TEXT NOT NULL DEFAULT '',
    driver_custid INTEGER NOT NULL DEFAULT 0,
    irating       INTEGER NOT NULL DEFAULT 0,
    license       TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS laps (
    id            INTEGER PRIMARY KEY,
    session_id    INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    lap_no        INTEGER NOT NULL,
    lap_time      REAL NOT NULL,
    duration_s    REAL NOT NULL DEFAULT 0,
    is_complete   INTEGER NOT NULL DEFAULT 0,
    is_valid      INTEGER NOT NULL DEFAULT 0,
    is_clean      INTEGER NOT NULL DEFAULT 0,
    is_out_lap    INTEGER NOT NULL DEFAULT 0,
    is_in_lap     INTEGER NOT NULL DEFAULT 0,
    incidents     INTEGER NOT NULL DEFAULT 0,
    fuel_used     REAL NOT NULL DEFAULT 0,
    trace_path    TEXT NOT NULL DEFAULT '',
    UNIQUE (session_id, lap_no)
);

CREATE TABLE IF NOT EXISTS lap_metrics (
    lap_id        INTEGER NOT NULL REFERENCES laps(id) ON DELETE CASCADE,
    key           TEXT NOT NULL,
    value         REAL,
    PRIMARY KEY (lap_id, key)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS turns (
    id            INTEGER PRIMARY KEY,
    track_id      INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    car_id        INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    turn_no       INTEGER NOT NULL,
    start_pct     REAL NOT NULL,
    apex_pct      REAL NOT NULL,
    end_pct       REAL NOT NULL,
    direction     TEXT NOT NULL DEFAULT '',
    radius_m      REAL NOT NULL DEFAULT 0,
    source        TEXT NOT NULL DEFAULT 'auto',
    UNIQUE (track_id, car_id, turn_no)
);

CREATE TABLE IF NOT EXISTS turn_metrics (
    lap_id        INTEGER NOT NULL REFERENCES laps(id) ON DELETE CASCADE,
    turn_id       INTEGER NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
    key           TEXT NOT NULL,
    value         REAL,
    PRIMARY KEY (lap_id, turn_id, key)
) WITHOUT ROWID;

-- Заметка привязана к повороту, а поворот уже размечен на трасса+машина,
-- поэтому машина известна через turn_id — отдельная колонка не нужна.
CREATE TABLE IF NOT EXISTS turn_notes (
    id            INTEGER PRIMARY KEY,
    turn_id       INTEGER NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
    note          TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS refs (
    id            INTEGER PRIMARY KEY,
    track_id      INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    car_id        INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL DEFAULT 'best',
    lap_id        INTEGER REFERENCES laps(id) ON DELETE CASCADE,
    trace_path    TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    -- Время круга эталона и длительность от линии до линии. Для best-эталона
    -- дублирует laps.lap_time/duration_s, но у community-эталона (lap_id=NULL,
    -- Этап 2) ссылаться на laps неоткуда — здесь путь чтения эталона унифицируется
    -- (R6, Этап 3). Nullable: у старых best-записей до миграции v7 их нет.
    lap_time      REAL,
    duration_s    REAL,
    UNIQUE (track_id, car_id, kind)
);

CREATE TABLE IF NOT EXISTS findings (
    id            INTEGER PRIMARY KEY,
    lap_id        INTEGER NOT NULL REFERENCES laps(id) ON DELETE CASCADE,
    turn_id       INTEGER REFERENCES turns(id) ON DELETE CASCADE,
    rule_key      TEXT NOT NULL,
    severity      TEXT NOT NULL DEFAULT 'info',
    time_loss_s   REAL NOT NULL DEFAULT 0,
    message       TEXT NOT NULL
);

-- Сетап машины сессии плоскими путями (Chassis.LeftFront.Camber). `raw` рядом с
-- `value` намеренно: пилоту показываем ровно ту строку, что в гараже.
CREATE TABLE IF NOT EXISTS setups (
    session_id    INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    path          TEXT NOT NULL,
    raw           TEXT NOT NULL,
    value         REAL,
    unit          TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (session_id, path)
) WITHOUT ROWID;

-- Тред разбора инженера. `dossier` — JSON ровно в том виде, что видела модель:
-- журнал для будущего обучения собирается именно отсюда.
CREATE TABLE IF NOT EXISTS ai_threads (
    id            INTEGER PRIMARY KEY,
    session_id    INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    provider      TEXT NOT NULL DEFAULT '',
    model         TEXT NOT NULL DEFAULT '',
    dossier       TEXT NOT NULL DEFAULT '',
    title         TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ai_messages (
    id            INTEGER PRIMARY KEY,
    thread_id     INTEGER NOT NULL REFERENCES ai_threads(id) ON DELETE CASCADE,
    role          TEXT NOT NULL,
    content       TEXT NOT NULL,
    tool_name     TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Каталог машин из /data/car/get (v5). `raw` — запись целиком, рядом с
-- извлёнными колонками: показываем удобное, не теряя остального. Всё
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

-- Лог событий-подсказок realtime-стратега для обучения локальной модели: снимок
-- ситуации (числа стратегии + тип события) → текст подсказки → (позже) исход.
-- Производная таблица (лог), пилотского в ней нет — миграция её просто создаёт.
CREATE TABLE IF NOT EXISTS live_advice (
    id          INTEGER PRIMARY KEY,
    session_ref TEXT NOT NULL DEFAULT '',
    event       TEXT NOT NULL,
    snapshot    TEXT NOT NULL DEFAULT '',
    text        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_laps_session ON laps(session_id);
CREATE INDEX IF NOT EXISTS idx_findings_lap ON findings(lap_id);
CREATE INDEX IF NOT EXISTS idx_turn_metrics_lap ON turn_metrics(lap_id);
CREATE INDEX IF NOT EXISTS idx_ai_messages_thread ON ai_messages(thread_id);

-- Топ-N community-кругов связки трасса+машина (v7): пул для ideal_lap и источник
-- одиночного community-эталона. НЕ в laps/sessions — иначе замутятся списки и
-- сводка. `trace_path` ведёт на `data/laps/garage61/<g61_lap_id>.parquet`;
-- `conditions` — JSON температуры/погоды/топлива из ответа /laps.
CREATE TABLE IF NOT EXISTS community_laps (
    id           INTEGER PRIMARY KEY,
    track_id     INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    car_id       INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    g61_lap_id   TEXT NOT NULL,
    driver_name  TEXT NOT NULL DEFAULT '',
    lap_time     REAL NOT NULL,
    duration_s   REAL NOT NULL,
    trace_path   TEXT NOT NULL,
    conditions   TEXT NOT NULL DEFAULT '{}',
    fetched_at   TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (track_id, car_id, g61_lap_id)
);

-- Профиль пилота на Garage61 одним JSON-снимком (v7): набор полей будет расти,
-- и гонять миграцию под каждое — та же боль, из-за которой метрики в длинном
-- формате. Ключ жёстко = 1: учётка одна на базу.
CREATE TABLE IF NOT EXISTS garage61_profile (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    snapshot   TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Сетапы community-кругов (v7): плоский JSON по каждому кругу, что видел
-- Garage61. Здесь только регистрация (Этап 5 наполнит); bảng создаётся сейчас,
-- чтобы свежая и мигрированная базы совпадали по форме.
CREATE TABLE IF NOT EXISTS community_setups (
    id          INTEGER PRIMARY KEY,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    car_id      INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    g61_lap_id  TEXT NOT NULL,
    driver_name TEXT NOT NULL DEFAULT '',
    lap_time    REAL NOT NULL,
    setup_json  TEXT NOT NULL DEFAULT '{}',
    conditions  TEXT NOT NULL DEFAULT '{}',
    fetched_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (track_id, car_id, g61_lap_id)
);
"""

DEFAULT_DB_PATH = Path("data/iracing.db")


# -- версии схемы -------------------------------------------------------------
#
# `CREATE TABLE IF NOT EXISTS` создаёт недостающие таблицы, но ничего не знает о
# недостающих *колонках*: база, созданная до появления `turns.car_id`, молча
# оставалась старой формы, и запрос к несуществующей колонке падал уже в API.
# Поэтому форма схемы пронумерована, номер лежит в самом файле базы
# (`PRAGMA user_version`), а расхождение — явная ошибка, а не пустой ответ.

SCHEMA_VERSION = 8
"""Форма схемы, которую ждёт этот код."""

BASELINE_VERSION = 1
"""Базы, созданные до появления счётчика: `user_version = 0`, форма — та, что
была на коммите cfdc805 (повороты размечены на трассу, без машины)."""


class SchemaError(RuntimeError):
    """Схема на диске не та, с которой код умеет работать."""


class SchemaVersionError(SchemaError):
    """Версия базы неизвестна коду: новее ожидаемой или ещё не мигрирована."""


class MigrationError(SchemaError):
    """Шаг миграции не прошёл; его изменения откачены."""


def schema_version(conn: sqlite3.Connection) -> int:
    """Версия схемы, записанная в файле базы. 0 — счётчика ещё нет."""
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _has_tables(conn: sqlite3.Connection) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table'"
        " AND name NOT LIKE 'sqlite_%' LIMIT 1"
    ).fetchone()
    return row is not None


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    # Имя таблицы не параметризуется, но приходит только из констант модуля.
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


# Форма таблиц на версии 2. Снимок скопирован намеренно, а не собран из
# `SCHEMA`: миграция описывает переход между двумя *зафиксированными* формами, и
# следующая правка `SCHEMA` не должна задним числом менять смысл этого шага.

_TURNS_V2 = """
CREATE TABLE turns__v2 (
    id            INTEGER PRIMARY KEY,
    track_id      INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    car_id        INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    turn_no       INTEGER NOT NULL,
    start_pct     REAL NOT NULL,
    apex_pct      REAL NOT NULL,
    end_pct       REAL NOT NULL,
    direction     TEXT NOT NULL DEFAULT '',
    radius_m      REAL NOT NULL DEFAULT 0,
    source        TEXT NOT NULL DEFAULT 'auto',
    UNIQUE (track_id, car_id, turn_no)
)
"""

_TURN_NOTES_V2 = """
CREATE TABLE turn_notes__v2 (
    id            INTEGER PRIMARY KEY,
    turn_id       INTEGER NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
    note          TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
)
"""


def _car_by_track(conn: sqlite3.Connection) -> dict[int, int]:
    """Кому достанется разметка, сделанная до разделения по машинам.

    Берём машину с наибольшим числом кругов на трассе: под неё границы почти
    наверняка и правились. Второй машине `ingest.analyse` разметит повороты
    заново — это дешевле, чем выбросить ручную правку пилота.
    """
    rows = conn.execute(
        "SELECT s.track_id, s.car_id, COUNT(l.id) AS laps"
        " FROM sessions s LEFT JOIN laps l ON l.session_id = s.id"
        " GROUP BY s.track_id, s.car_id"
        " ORDER BY s.track_id, laps DESC, s.car_id"
    ).fetchall()
    chosen: dict[int, int] = {}
    for row in rows:
        chosen.setdefault(int(row["track_id"]), int(row["car_id"]))
    return chosen


def _turns_to_car_scope(conn: sqlite3.Connection) -> None:
    """v1 -> v2: разметка поворотов переезжает на связку трасса+машина.

    Таблицы пересобираются целиком (`ALTER TABLE` не умеет добавить `NOT NULL
    REFERENCES` и сменить UNIQUE), но `id` строк сохраняются — поэтому ссылки из
    `turn_notes`, `turn_metrics` и `findings` остаются валидными.

    Шаг рассчитан и на базу, которую уже починили руками: обе перестройки
    смотрят на фактический набор колонок и на актуальной форме ничего не делают.
    """
    if "car_id" not in _columns(conn, "turns"):
        rows = conn.execute("SELECT * FROM turns").fetchall()
        cars = _car_by_track(conn)
        unresolved = sorted({int(row["track_id"]) for row in rows} - cars.keys())
        if unresolved:
            raise MigrationError(
                f"у трасс {unresolved} размечены повороты, но нет ни одной сессии —"
                " машину не определить; разметка не тронута"
            )
        conn.execute(_TURNS_V2)
        conn.executemany(
            "INSERT INTO turns__v2 (id, track_id, car_id, turn_no, start_pct, apex_pct,"
            " end_pct, direction, radius_m, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    row["id"],
                    row["track_id"],
                    cars[int(row["track_id"])],
                    row["turn_no"],
                    row["start_pct"],
                    row["apex_pct"],
                    row["end_pct"],
                    row["direction"],
                    row["radius_m"],
                    row["source"],
                )
                for row in rows
            ],
        )
        conn.execute("DROP TABLE turns")
        conn.execute("ALTER TABLE turns__v2 RENAME TO turns")

    # `turn_notes.car_id` стал избыточным: машина известна через turn_id.
    if "car_id" in _columns(conn, "turn_notes"):
        conn.execute(_TURN_NOTES_V2)
        conn.execute(
            "INSERT INTO turn_notes__v2 (id, turn_id, note, created_at)"
            " SELECT id, turn_id, note, created_at FROM turn_notes"
        )
        conn.execute("DROP TABLE turn_notes")
        conn.execute("ALTER TABLE turn_notes__v2 RENAME TO turn_notes")


# Форма таблиц ИИ-слоя на версии 3. Снимок скопирован, а не собран из `SCHEMA`
# по той же причине, что и `_TURNS_V2`: шаг описывает переход к зафиксированной
# форме, и следующая правка `SCHEMA` не должна задним числом менять его смысл.
_AI_TABLES_V3 = """
CREATE TABLE IF NOT EXISTS setups (
    session_id    INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    path          TEXT NOT NULL,
    raw           TEXT NOT NULL,
    value         REAL,
    unit          TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (session_id, path)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS ai_threads (
    id            INTEGER PRIMARY KEY,
    session_id    INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    provider      TEXT NOT NULL DEFAULT '',
    model         TEXT NOT NULL DEFAULT '',
    dossier       TEXT NOT NULL DEFAULT '',
    title         TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ai_messages (
    id            INTEGER PRIMARY KEY,
    thread_id     INTEGER NOT NULL REFERENCES ai_threads(id) ON DELETE CASCADE,
    role          TEXT NOT NULL,
    content       TEXT NOT NULL,
    tool_name     TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_ai_messages_thread ON ai_messages(thread_id);
"""


def _add_ai_tables(conn: sqlite3.Connection) -> None:
    """v2 -> v3: таблицы ИИ-слоя (сетап, треды, сообщения).

    Новые *таблицы*, в отличие от новых колонок, в существующей базе создаются
    штатно: `CREATE TABLE IF NOT EXISTS` отработает и ничего не перестраивает.
    Данные не трогаются — таблицы просто добавляются пустыми.
    """
    conn.executescript(_AI_TABLES_V3)


# Колонки идентичности пилота, добавляемые к sessions на версии 4.
_SESSION_IDENTITY_COLUMNS = (
    ("driver_name", "TEXT NOT NULL DEFAULT ''"),
    ("driver_custid", "INTEGER NOT NULL DEFAULT 0"),
    ("irating", "INTEGER NOT NULL DEFAULT 0"),
    ("license", "TEXT NOT NULL DEFAULT ''"),
)


def _add_driver_identity(conn: sqlite3.Connection) -> None:
    """v3 -> v4: идентичность пилота на sessions (имя, cust id, iRating, лицензия).

    Добавление колонки — как раз тот случай, где `ALTER TABLE ADD COLUMN`
    достаточно и перестройка таблицы не нужна: колонки nullable с дефолтом,
    ссылок на sessions это не касается. Существующие сессии получают пустые
    значения; заполнит их `reparse`, перечитав .ibt.
    """
    have = _columns(conn, "sessions")
    for name, decl in _SESSION_IDENTITY_COLUMNS:
        if name not in have:
            conn.execute(f"ALTER TABLE sessions ADD COLUMN {name} {decl}")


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


# Форма таблицы realtime-лога на версии 6. Снимок скопирован, а не собран из
# `SCHEMA`, по той же причине, что и предыдущие шаги.
_LIVE_ADVICE_V6 = """
CREATE TABLE IF NOT EXISTS live_advice (
    id          INTEGER PRIMARY KEY,
    session_ref TEXT NOT NULL DEFAULT '',
    event       TEXT NOT NULL,
    snapshot    TEXT NOT NULL DEFAULT '',
    text        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def _add_live_advice(conn: sqlite3.Connection) -> None:
    """v5 -> v6: лог подсказок realtime-стратега.

    Новая таблица создаётся штатно (`CREATE TABLE IF NOT EXISTS`), данные не
    трогаются. Таблица производная — наполнит её движок по ходу стинта.
    """
    conn.executescript(_LIVE_ADVICE_V6)


# Форма таблиц онлайн-слоя Garage61 на версии 7. Снимок скопирован, а не собран
# из `SCHEMA`, по той же причине, что и предыдущие шаги: следующая правка `SCHEMA`
# не должна задним числом менять смысл этого перехода.
_GARAGE61_TABLES_V7 = """
CREATE TABLE IF NOT EXISTS community_laps (
    id           INTEGER PRIMARY KEY,
    track_id     INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    car_id       INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    g61_lap_id   TEXT NOT NULL,
    driver_name  TEXT NOT NULL DEFAULT '',
    lap_time     REAL NOT NULL,
    duration_s   REAL NOT NULL,
    trace_path   TEXT NOT NULL,
    conditions   TEXT NOT NULL DEFAULT '{}',
    fetched_at   TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (track_id, car_id, g61_lap_id)
);

CREATE TABLE IF NOT EXISTS garage61_profile (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    snapshot   TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS community_setups (
    id          INTEGER PRIMARY KEY,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    car_id      INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    g61_lap_id  TEXT NOT NULL,
    driver_name TEXT NOT NULL DEFAULT '',
    lap_time    REAL NOT NULL,
    setup_json  TEXT NOT NULL DEFAULT '{}',
    conditions  TEXT NOT NULL DEFAULT '{}',
    fetched_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (track_id, car_id, g61_lap_id)
);
"""



def _add_thread_title(conn: sqlite3.Connection) -> None:
    """v7 -> v8: название треда инженера (`ai_threads.title`).

    Как идентичность пилота в v4: колонка с дефолтом, ограничения таблицы не
    меняются — перестройка не нужна, треды и их сообщения остаются на месте.
    Проверка существующих колонок нужна не для красоты: `ALTER TABLE` на уже
    добавленной колонке падает, а шаг обязан переживать повторный прогон.
    Старые треды получают пустое название — его проставит первый же дозапрос.
    """
    if "title" not in _columns(conn, "ai_threads"):
        conn.execute("ALTER TABLE ai_threads ADD COLUMN title TEXT NOT NULL DEFAULT ''")

def _add_garage61_tables(conn: sqlite3.Connection) -> None:
    """v6 -> v7: таблицы Garage61 (community_laps, профиль, сетапы) и колонки refs.

    Новые таблицы создаются штатно (`CREATE TABLE IF NOT EXISTS`), данные не
    трогаются. Колонки на `refs` — nullable (нет дефолта и NOT NULL намеренно):
    у best-эталона они дублируют `laps.lap_time`/`duration_s`, а у
    community-эталона (`lap_id=NULL`, Этап 2) — единственный источник времени.
    `ALTER TABLE ADD COLUMN` перестройку не требует.
    """
    conn.executescript(_GARAGE61_TABLES_V7)
    refs = _columns(conn, "refs")
    if "lap_time" not in refs:
        conn.execute("ALTER TABLE refs ADD COLUMN lap_time REAL")
    if "duration_s" not in refs:
        conn.execute("ALTER TABLE refs ADD COLUMN duration_s REAL")


MIGRATIONS: tuple[tuple[int, str, Callable[[sqlite3.Connection], None]], ...] = (
    (2, "разметка поворотов на связку трасса+машина", _turns_to_car_scope),
    (3, "таблицы ИИ-слоя: setups, ai_threads, ai_messages", _add_ai_tables),
    (4, "идентичность пилота на sessions", _add_driver_identity),
    (5, "онлайн-слой: каталоги, профиль, колонки-связки", _add_webdata_tables),
    (6, "лог подсказок realtime-стратега: live_advice", _add_live_advice),
    (7, "Garage61: community_laps/garage61_profile/community_setups + refs.lap_time/duration_s", _add_garage61_tables),
    (8, "название треда инженера: ai_threads.title", _add_thread_title),
)
"""Шаги «до какой версии» -> «что сделать», по возрастанию версии.

Новая колонка = новый шаг здесь и +1 к `SCHEMA_VERSION`; правки `SCHEMA` без
шага не доедут до уже существующих баз.
"""

# После перестройки таблиц проверяем ссылки — и в самих пересобранных таблицах,
# и в тех, что смотрят на `turns`.
_FK_CHECKED = ("turns", "turn_notes", "turn_metrics", "findings")


def migrate(conn: sqlite3.Connection) -> int:
    """Довести схему до `SCHEMA_VERSION`, вернуть итоговую версию.

    Вызывается только с путей записи (`connect(ensure_schema=True)`, то есть
    CLI). Читающим потребителям нужен `check_version`: он ничего не пишет.
    """
    version = schema_version(conn)
    if version > SCHEMA_VERSION:
        raise SchemaVersionError(
            f"схема базы версии {version} новее кода (ожидается {SCHEMA_VERSION});"
            " обнови iracing-coach — миграции вниз не предусмотрены"
        )

    # BEGIN/COMMIT ниже — свои, а не неявные: перестройка таблицы требует
    # выключенных внешних ключей, а `PRAGMA foreign_keys` внутри транзакции
    # молча ничего не делает.
    previous = conn.autocommit
    conn.autocommit = True
    try:
        conn.execute("PRAGMA foreign_keys = OFF")
        if version == 0:
            version = _initialise(conn)
        for target, note, step in MIGRATIONS:
            if target > version:
                _apply(conn, target, note, step)
                version = target
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.autocommit = previous
    return version


def _initialise(conn: sqlite3.Connection) -> int:
    """Проставить версию базе, у которой её ещё нет.

    Пустой файл — свежая база: `SCHEMA` создаёт сразу актуальную форму, и
    мигрировать нечего. Файл с таблицами создан до появления счётчика, то есть
    по определению базовой версии: недостающие таблицы досоздаём, а форму
    имеющихся доведут шаги миграций.
    """
    version = BASELINE_VERSION if _has_tables(conn) else SCHEMA_VERSION
    conn.executescript(SCHEMA)
    conn.execute(f"PRAGMA user_version = {version:d}")
    return version


def _apply(
    conn: sqlite3.Connection,
    target: int,
    note: str,
    step: Callable[[sqlite3.Connection], None],
) -> None:
    """Один шаг миграции: либо целиком, либо никак."""
    conn.execute("BEGIN")
    try:
        step(conn)
        broken = [
            tuple(row)
            for table in _FK_CHECKED
            for row in conn.execute(f"PRAGMA foreign_key_check({table})")
        ]
        if broken:
            raise MigrationError(f"остались висячие ссылки: {broken[:5]}")
        conn.execute(f"PRAGMA user_version = {target:d}")
    except Exception as exc:
        conn.execute("ROLLBACK")
        raise MigrationError(f"миграция до версии {target} ({note}) не прошла: {exc}") from exc
    conn.execute("COMMIT")


def check_version(conn: sqlite3.Connection) -> None:
    """Убедиться, что форма базы — ожидаемая. Ничего не пишет.

    Только чтение (`PRAGMA user_version` и `sqlite_master`), поэтому годится для
    читающих путей: блокировку записи не берёт и параллельному импорту не мешает.
    Расхождение — ошибка, а не пустые данные: молчаливое «эталона нет» на месте
    отвалившейся колонки уже однажды спрятало поломку на несколько дней.
    """
    version = schema_version(conn)
    if version == SCHEMA_VERSION:
        # Защитная самовосстанавливающая проверка: если версия 8 уже проставлена,
        # убеждаемся, что и таблицы Garage61, и колонка ai_threads.title присутствуют.
        refs = _columns(conn, "refs")
        if "lap_time" not in refs or "duration_s" not in refs:
            _add_garage61_tables(conn)
        threads = _columns(conn, "ai_threads")
        if "title" not in threads:
            _add_thread_title(conn)
        return
    if version == 0 and not _has_tables(conn):
        raise SchemaVersionError("база ещё не создана — запусти `iracing-coach import`")
    if version > SCHEMA_VERSION:
        raise SchemaVersionError(
            f"схема базы версии {version} новее кода (ожидается {SCHEMA_VERSION})"
            " — обнови iracing-coach"
        )
    raise SchemaVersionError(
        f"схема базы устарела (версия {version}, нужна {SCHEMA_VERSION})"
        " — запусти `iracing-coach analyse`, он применит миграции"
    )


def connect(
    path: str | Path = DEFAULT_DB_PATH,
    ensure_schema: bool = True,
    *,
    check_same_thread: bool = True,
) -> sqlite3.Connection:
    """Открыть базу, при необходимости создав файл и доведя схему до актуальной.

    Читающим потребителям (HTTP-слой) схему трогать незачем: создание и миграции
    берут блокировку записи и мешают импорту работать параллельно. Им нужен
    `check_version` — он только читает.

    `check_same_thread=False` нужен стриминговым ручкам: соединение открывается в
    одном потоке пула, а генератор `StreamingResponse` крутит его в другом (и даже
    в разных между итерациями). Обращения строго последовательны — параллельного
    доступа нет, — поэтому снять проверку безопасно. Обычным путям она остаётся.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=check_same_thread)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if ensure_schema:
        migrate(conn)
    return conn


def get_or_create_track(
    conn: sqlite3.Connection,
    ir_name: str,
    display_name: str,
    config: str,
    length_m: float,
    num_turns: int,
) -> int:
    row = conn.execute("SELECT id FROM tracks WHERE ir_name = ?", (ir_name,)).fetchone()
    if row:
        return int(row["id"])
    cur = conn.execute(
        "INSERT INTO tracks (ir_name, display_name, config, length_m, num_turns)"
        " VALUES (?, ?, ?, ?, ?)",
        (ir_name, display_name, config, length_m, num_turns),
    )
    return int(cur.lastrowid)


def get_or_create_car(conn: sqlite3.Connection, ir_path: str, screen_name: str) -> int:
    row = conn.execute("SELECT id FROM cars WHERE ir_path = ?", (ir_path,)).fetchone()
    if row:
        return int(row["id"])
    cur = conn.execute(
        "INSERT INTO cars (ir_path, screen_name) VALUES (?, ?)", (ir_path, screen_name)
    )
    return int(cur.lastrowid)


def session_id_for_hash(conn: sqlite3.Connection, file_hash: str) -> int | None:
    row = conn.execute("SELECT id FROM sessions WHERE file_hash = ?", (file_hash,)).fetchone()
    return int(row["id"]) if row else None


def store_metrics(
    conn: sqlite3.Connection, lap_id: int, metrics: dict[str, float]
) -> None:
    conn.executemany(
        "INSERT OR REPLACE INTO lap_metrics (lap_id, key, value) VALUES (?, ?, ?)",
        [(lap_id, key, float(value)) for key, value in metrics.items()],
    )


def store_turn_metrics(
    conn: sqlite3.Connection, lap_id: int, turn_id: int, metrics: dict[str, float]
) -> None:
    conn.executemany(
        "INSERT OR REPLACE INTO turn_metrics (lap_id, turn_id, key, value) VALUES (?, ?, ?, ?)",
        [(lap_id, turn_id, key, float(value)) for key, value in metrics.items()],
    )


def store_setup(
    conn: sqlite3.Connection, session_id: int, params: Iterable[SetupParam]
) -> int:
    """Записать сетап сессии, заменив прежний целиком.

    Сетап сессии неизменен, но `reparse` перечитывает файл заново — поэтому
    сначала чистим, чтобы исчезнувший параметр не остался висеть от прошлого
    разбора. Возвращает число записанных параметров.
    """
    conn.execute("DELETE FROM setups WHERE session_id = ?", (session_id,))
    rows = [(session_id, p.path, p.raw, p.value, p.unit) for p in params]
    conn.executemany(
        "INSERT OR REPLACE INTO setups (session_id, path, raw, value, unit)"
        " VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    return len(rows)
