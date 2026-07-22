"""Хранилище знаний: SQLite для метаданных и метрик.

Трассировки кругов сюда не кладём — они лежат рядом в Parquet. Причина в
объёме: сырой круг весит около 6 МБ, приведённый к сетке — 78 КБ, и тысяча
кругов в колоночном формате читается пачкой быстрее, чем построчно из БД.

Метрики хранятся в длинном формате (ключ-значение), а не колонками: набор
метрик будет расти с каждой новой идеей, и миграция схемы на каждую из них
быстро станет тормозом.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id            INTEGER PRIMARY KEY,
    ir_name       TEXT NOT NULL UNIQUE,
    display_name  TEXT NOT NULL,
    config        TEXT NOT NULL DEFAULT '',
    length_m      REAL NOT NULL DEFAULT 0,
    num_turns     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS cars (
    id            INTEGER PRIMARY KEY,
    ir_path       TEXT NOT NULL UNIQUE,
    screen_name   TEXT NOT NULL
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
    imported_at   TEXT NOT NULL DEFAULT (datetime('now'))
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

CREATE INDEX IF NOT EXISTS idx_laps_session ON laps(session_id);
CREATE INDEX IF NOT EXISTS idx_findings_lap ON findings(lap_id);
CREATE INDEX IF NOT EXISTS idx_turn_metrics_lap ON turn_metrics(lap_id);
"""

DEFAULT_DB_PATH = Path("data/iracing.db")


def connect(
    path: str | Path = DEFAULT_DB_PATH, ensure_schema: bool = True
) -> sqlite3.Connection:
    """Открыть базу, при необходимости создав файл и схему.

    Читающим потребителям (HTTP-слой) схему создавать незачем: `executescript`
    на каждый запрос берёт блокировку записи и мешает импорту работать
    параллельно.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if ensure_schema:
        conn.executescript(SCHEMA)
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
