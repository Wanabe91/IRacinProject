"""Проверки версионирования схемы и миграций.

Старая форма схемы записана здесь дословно, а не собрана из `db.SCHEMA`: тест
должен ловить расхождение между зафиксированным прошлым и текущим кодом, а если
брать обе стороны из одного источника, ловить будет нечего.
"""

from __future__ import annotations

import sqlite3

import pytest

from iracing_coach import api, db
from iracing_coach.ai import store

# Схема на коммите cfdc805: повороты размечены на трассу, у заметки своя
# колонка car_id. Отличия от актуальной — ровно то, что чинит миграция до v2.
V1_SCHEMA = """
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
    turn_no       INTEGER NOT NULL,
    start_pct     REAL NOT NULL,
    apex_pct      REAL NOT NULL,
    end_pct       REAL NOT NULL,
    direction     TEXT NOT NULL DEFAULT '',
    radius_m      REAL NOT NULL DEFAULT 0,
    source        TEXT NOT NULL DEFAULT 'auto',
    UNIQUE (track_id, turn_no)
);

CREATE TABLE IF NOT EXISTS turn_metrics (
    lap_id        INTEGER NOT NULL REFERENCES laps(id) ON DELETE CASCADE,
    turn_id       INTEGER NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
    key           TEXT NOT NULL,
    value         REAL,
    PRIMARY KEY (lap_id, turn_id, key)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS turn_notes (
    id            INTEGER PRIMARY KEY,
    turn_id       INTEGER NOT NULL REFERENCES turns(id) ON DELETE CASCADE,
    car_id        INTEGER REFERENCES cars(id),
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


def _raw(path) -> sqlite3.Connection:
    """Соединение в обход `db.connect`: миграции не должны запускаться сами."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def make_v1_db(path, laps_by_car: dict[str, int] = {"testcar": 3}):
    """База старой формы: трасса, машины с разным пробегом, повороты и заметка.

    `laps_by_car` задаёт, сколько кругов накатано каждой машиной — от этого
    зависит, кому миграция припишет старую разметку.
    """
    conn = _raw(path)
    conn.executescript(V1_SCHEMA)
    conn.execute(
        "INSERT INTO tracks (id, ir_name, display_name, length_m, num_turns)"
        " VALUES (1, 'testtrack', 'Test Circuit', 2000.0, 3)"
    )
    for index, (car_path, lap_count) in enumerate(laps_by_car.items(), start=1):
        conn.execute(
            "INSERT INTO cars (id, ir_path, screen_name) VALUES (?, ?, ?)",
            (index, car_path, car_path.upper()),
        )
        conn.execute(
            "INSERT INTO sessions (id, ibt_path, file_hash, track_id, car_id)"
            " VALUES (?, ?, ?, 1, ?)",
            (index, f"{car_path}.ibt", f"hash-{car_path}", index),
        )
        conn.executemany(
            "INSERT INTO laps (session_id, lap_no, lap_time, duration_s, is_complete,"
            " is_clean) VALUES (?, ?, 60.0, 60.0, 1, 1)",
            [(index, lap_no) for lap_no in range(lap_count)],
        )

    # Поворот 1 размечен автоматикой, поворот 2 поправлен пилотом — второй
    # обязан пережить миграцию дословно.
    conn.executemany(
        "INSERT INTO turns (id, track_id, turn_no, start_pct, apex_pct, end_pct,"
        " direction, radius_m, source) VALUES (?, 1, ?, ?, ?, ?, ?, 40.0, ?)",
        [
            (10, 1, 0.15, 0.20, 0.25, "L", "auto"),
            (11, 2, 0.45, 0.50, 0.55, "R", "manual"),
        ],
    )
    conn.execute(
        "INSERT INTO turn_notes (id, turn_id, car_id, note)"
        " VALUES (100, 11, 1, 'тормозить у 100-метровой доски')"
    )
    conn.commit()
    conn.close()
    return path


def _table_shapes(path) -> dict[str, list[tuple]]:
    """Форма всех таблиц: имя -> список колонок (имя, тип, NOT NULL, PK)."""
    conn = _raw(path)
    tables = [
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    shapes = {
        table: [
            (row["name"], row["type"], row["notnull"], row["pk"])
            for row in conn.execute(f"PRAGMA table_info({table})")
        ]
        for table in tables
    }
    conn.close()
    return shapes


def _indexes(path, table: str) -> set[tuple]:
    """Уникальные индексы таблицы как набор кортежей колонок."""
    conn = _raw(path)
    found = set()
    for index in conn.execute(f"PRAGMA index_list({table})"):
        if index["unique"]:
            columns = tuple(
                row["name"] for row in conn.execute(f"PRAGMA index_info({index['name']})")
            )
            found.add(columns)
    conn.close()
    return found


# -- версия ------------------------------------------------------------------


def test_fresh_database_gets_current_version(tmp_path):
    conn = db.connect(tmp_path / "fresh.db")
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    db.check_version(conn)  # не должен ругаться
    conn.close()


def test_migrations_end_at_schema_version():
    """Забытый бамп `SCHEMA_VERSION` — ровно тот класс ошибок, что мы чиним."""
    versions = [version for version, _, _ in db.MIGRATIONS]
    assert versions == sorted(set(versions)), "шаги не упорядочены или дублируются"
    assert versions[0] > db.BASELINE_VERSION
    assert versions[-1] == db.SCHEMA_VERSION


def test_newer_database_is_rejected_loudly(tmp_path):
    path = tmp_path / "future.db"
    conn = db.connect(path)
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    conn.commit()
    conn.close()

    with pytest.raises(db.SchemaVersionError, match="новее кода"):
        db.connect(path)


def test_read_path_neither_creates_nor_migrates(tmp_path):
    """Инвариант: читающие ручки не берут блокировку записи."""
    path = make_v1_db(tmp_path / "old.db")
    conn = db.connect(path, ensure_schema=False)
    assert db.schema_version(conn) == 0
    assert "car_id" not in db._columns(conn, "turns")
    conn.close()


# -- миграция v1 -> v2 -------------------------------------------------------


def test_old_database_reaches_current_shape(tmp_path):
    path = make_v1_db(tmp_path / "old.db")
    fresh = tmp_path / "fresh.db"
    db.connect(fresh).close()

    conn = db.connect(path)
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    conn.close()

    assert _table_shapes(path) == _table_shapes(fresh)
    assert _indexes(path, "turns") == _indexes(fresh, "turns")


def test_manual_turn_and_note_survive_migration(tmp_path):
    path = make_v1_db(tmp_path / "old.db")
    db.connect(path).close()

    conn = _raw(path)
    turn = conn.execute("SELECT * FROM turns WHERE id = 11").fetchone()
    note = conn.execute("SELECT * FROM turn_notes WHERE id = 100").fetchone()
    conn.close()

    assert turn["source"] == "manual"
    assert turn["turn_no"] == 2
    assert turn["start_pct"] == pytest.approx(0.45)
    assert turn["apex_pct"] == pytest.approx(0.50)
    assert turn["end_pct"] == pytest.approx(0.55)
    assert turn["direction"] == "R"
    # Заметка осталась привязанной к тому же повороту: id строк не менялись.
    assert note["turn_id"] == 11
    assert note["note"] == "тормозить у 100-метровой доски"


def test_migration_backfills_car_with_most_laps(tmp_path):
    """Старая разметка достаётся основной машине, а не первой попавшейся."""
    path = make_v1_db(tmp_path / "two-cars.db", laps_by_car={"slowcar": 2, "maincar": 9})
    db.connect(path).close()

    conn = _raw(path)
    main_car = conn.execute("SELECT id FROM cars WHERE ir_path = 'maincar'").fetchone()["id"]
    assigned = {row["car_id"] for row in conn.execute("SELECT car_id FROM turns")}
    conn.close()
    assert assigned == {main_car}


def test_repaired_database_is_only_stamped(tmp_path):
    """База актуальной формы, но без счётчика (её чинили руками) — не ломается."""
    path = tmp_path / "repaired.db"
    conn = db.connect(path)
    conn.execute("INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'x', 'X')")
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (1, 'c', 'C')")
    conn.execute(
        "INSERT INTO turns (id, track_id, car_id, turn_no, start_pct, apex_pct, end_pct,"
        " source) VALUES (7, 1, 1, 1, 0.1, 0.2, 0.3, 'manual')"
    )
    conn.execute("PRAGMA user_version = 0")  # как будто счётчика ещё не было
    conn.commit()
    conn.close()

    conn = db.connect(path)
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    kept = conn.execute("SELECT * FROM turns WHERE id = 7").fetchone()
    conn.close()
    assert kept["source"] == "manual"
    assert kept["car_id"] == 1


def test_migration_is_idempotent(tmp_path):
    path = make_v1_db(tmp_path / "old.db")
    db.connect(path).close()
    before = _table_shapes(path)
    db.connect(path).close()

    conn = _raw(path)
    turns = conn.execute("SELECT COUNT(*) AS n FROM turns").fetchone()["n"]
    notes = conn.execute("SELECT COUNT(*) AS n FROM turn_notes").fetchone()["n"]
    conn.close()
    assert _table_shapes(path) == before
    assert (turns, notes) == (2, 1)


def test_unresolvable_track_aborts_instead_of_dropping_turns(tmp_path):
    """Разметку без единой сессии молча не выбрасываем — падаем и не трогаем."""
    path = tmp_path / "orphan.db"
    conn = _raw(path)
    conn.executescript(V1_SCHEMA)
    conn.execute("INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'x', 'X')")
    conn.execute(
        "INSERT INTO turns (id, track_id, turn_no, start_pct, apex_pct, end_pct, source)"
        " VALUES (1, 1, 1, 0.1, 0.2, 0.3, 'manual')"
    )
    conn.commit()
    conn.close()

    with pytest.raises(db.MigrationError, match="машину не определить"):
        db.connect(path)

    conn = _raw(path)
    assert conn.execute("SELECT COUNT(*) AS n FROM turns").fetchone()["n"] == 1
    assert "car_id" not in {row["name"] for row in conn.execute("PRAGMA table_info(turns)")}
    conn.close()


# -- миграция v2 -> v3 -------------------------------------------------------


def test_v2_database_gains_ai_tables(tmp_path):
    """База формы v2 (без таблиц ИИ-слоя) добирает их шагом до v3.

    Новые таблицы, в отличие от новых колонок, создаются в существующей базе
    штатно — но только если шаг миграции есть: без него правка одной `SCHEMA`
    до уже существующей базы не доедет.
    """
    path = tmp_path / "v2.db"
    conn = db.connect(path)  # свежая база уже актуальной формы
    for table in ("ai_messages", "ai_threads", "setups"):
        conn.execute(f"DROP TABLE {table}")
    conn.execute("PRAGMA user_version = 2")  # как будто это база формы v2
    conn.commit()
    conn.close()

    conn = db.connect(path)
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    tables = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    conn.close()
    assert {"setups", "ai_threads", "ai_messages"} <= tables


def test_old_v1_database_reaches_ai_tables(tmp_path):
    """Полный путь v1 -> v3 тоже создаёт таблицы ИИ-слоя, не только v2 -> v3."""
    path = make_v1_db(tmp_path / "old.db")
    db.connect(path).close()

    conn = _raw(path)
    tables = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    conn.close()
    assert {"setups", "ai_threads", "ai_messages"} <= tables


# -- миграция v3 -> v4 -------------------------------------------------------


def test_old_database_gains_driver_identity_columns(tmp_path):
    """Полный путь v1 -> v4 добавляет колонки идентичности пилота на sessions."""
    path = make_v1_db(tmp_path / "old.db")
    db.connect(path).close()

    conn = _raw(path)
    columns = db._columns(conn, "sessions")
    conn.close()
    assert {"driver_name", "driver_custid", "irating", "license"} <= columns


# -- как расхождение видно снаружи -------------------------------------------


def test_api_reports_stale_schema_as_500(tmp_path, monkeypatch):
    """Раньше это был OperationalError, который фронт показывал как «нет данных»."""
    path = make_v1_db(tmp_path / "old.db")
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", path)

    with pytest.raises(api.HTTPException) as exc:
        api.sessions()
    assert exc.value.status_code == 500
    assert "устарела" in exc.value.detail


def test_api_reports_missing_database_as_500(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "absent.db")

    with pytest.raises(api.HTTPException) as exc:
        api.sessions()
    assert exc.value.status_code == 500
    assert "ещё не создана" in exc.value.detail


def test_api_works_on_current_schema(tmp_path, monkeypatch):
    """Проверка версии не должна мешать нормальной базе отвечать."""
    path = tmp_path / "fresh.db"
    db.connect(path).close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", path)
    assert api.sessions() == []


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


# -- миграция v5 -> v6 -------------------------------------------------------


def test_v5_database_gains_live_advice_table(tmp_path):
    """v5 → v6: таблица live_advice создаётся, версия доходит до текущей."""
    path = tmp_path / "v5.db"
    conn = db.connect(path)  # свежая БД уже на SCHEMA_VERSION
    conn.execute("PRAGMA user_version = 5")  # откатываем метку версии на v5
    conn.execute("DROP TABLE IF EXISTS live_advice")
    conn.commit()
    conn.close()

    conn = db.connect(path)  # повторное подключение мигрирует до текущей
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(live_advice)")}
    assert {"id", "session_ref", "event", "snapshot", "text", "created_at"} <= cols
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    conn.close()


# -- миграция v6 -> v7 -------------------------------------------------------


# Форма ai_threads на версии 6 — без `title`. Списана дословно, а не собрана из
# `db.SCHEMA`: тесту нужно зафиксированное прошлое, иначе сравнивать не с чем.
_AI_THREADS_V6 = """
CREATE TABLE ai_threads (
    id            INTEGER PRIMARY KEY,
    session_id    INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    provider      TEXT NOT NULL DEFAULT '',
    model         TEXT NOT NULL DEFAULT '',
    dossier       TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def make_v6_db(path):
    """База формы v6 с заполненным тредом: разбор, который уже лежит у пилота."""
    conn = db.connect(path)  # свежая БД сразу на SCHEMA_VERSION
    conn.execute("INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'x', 'X')")
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (1, 'c', 'C')")
    conn.execute(
        "INSERT INTO sessions (id, ibt_path, file_hash, track_id, car_id)"
        " VALUES (1, 'x.ibt', 'hash-x', 1, 1)"
    )
    conn.execute("DROP TABLE ai_messages")
    conn.execute("DROP TABLE ai_threads")
    conn.executescript(_AI_THREADS_V6)
    conn.execute(
        "CREATE TABLE ai_messages ("
        " id INTEGER PRIMARY KEY,"
        " thread_id INTEGER NOT NULL REFERENCES ai_threads(id) ON DELETE CASCADE,"
        " role TEXT NOT NULL,"
        " content TEXT NOT NULL,"
        " tool_name TEXT NOT NULL DEFAULT '',"
        " created_at TEXT NOT NULL DEFAULT (datetime('now')))"
    )
    conn.execute(
        "INSERT INTO ai_threads (id, session_id, provider, model, dossier)"
        " VALUES (5, 1, 'anthropic', 'claude', '{\"laps\": 3}')"
    )
    conn.executemany(
        "INSERT INTO ai_messages (id, thread_id, role, content) VALUES (?, 5, ?, ?)",
        [(50, "user", "досье"), (51, "assistant", "перетормаживаешь в 3-м")],
    )
    conn.execute("PRAGMA user_version = 6")
    conn.commit()
    conn.close()
    return path


def test_v6_database_gains_thread_title(tmp_path):
    """v6 → v7: колонка появляется, а лежащий разбор не теряется.

    Тред и его сообщения — единственное в ИИ-слое, что не пересчитывается:
    заново сходить в модель за тем же ответом нельзя.
    """
    path = make_v6_db(tmp_path / "v6.db")

    conn = db.connect(path)
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    thread = conn.execute("SELECT * FROM ai_threads WHERE id = 5").fetchone()
    rows = conn.execute("SELECT content FROM ai_messages ORDER BY id")
    messages = [row["content"] for row in rows]
    conn.close()

    assert thread["title"] == ""
    assert thread["provider"] == "anthropic"
    assert thread["dossier"] == '{"laps": 3}'
    assert messages == ["досье", "перетормаживаешь в 3-м"]


def _thread(path) -> int:
    """Свежая база с одним пустым тредом; возвращает его id."""
    conn = db.connect(path)
    conn.execute("INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'x', 'X')")
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (1, 'c', 'C')")
    conn.execute(
        "INSERT INTO sessions (id, ibt_path, file_hash, track_id, car_id)"
        " VALUES (1, 'x.ibt', 'hash-x', 1, 1)"
    )
    thread_id = store.create_thread(conn, 1, "anthropic", "claude", {"laps": 3})
    conn.close()
    return thread_id


def _title(path, thread_id: int) -> str:
    conn = _raw(path)
    title = conn.execute("SELECT title FROM ai_threads WHERE id = ?", (thread_id,)).fetchone()[0]
    conn.close()
    return title


def test_set_title_names_empty_thread(tmp_path):
    path = tmp_path / "ai.db"
    thread_id = _thread(path)

    conn = db.connect(path)
    store.set_title(conn, thread_id, "Торможение в 3-м повороте")
    conn.close()

    assert _title(path, thread_id) == "Торможение в 3-м повороте"


def test_set_title_keeps_first_name(tmp_path):
    """Дозапрос не переименовывает ветку: тема считается по первому ответу."""
    path = tmp_path / "ai.db"
    thread_id = _thread(path)

    conn = db.connect(path)
    store.set_title(conn, thread_id, "Торможение в 3-м повороте")
    store.set_title(conn, thread_id, "Давление в шинах")
    conn.close()

    assert _title(path, thread_id) == "Торможение в 3-м повороте"


@pytest.mark.parametrize("blank", ["", "   ", "\n\t"])
def test_blank_title_neither_names_nor_erases(tmp_path, blank):
    """Пустая тема — не название: ни занять пустой тред, ни затереть готовое."""
    path = tmp_path / "ai.db"
    thread_id = _thread(path)

    conn = db.connect(path)
    store.set_title(conn, thread_id, blank)
    assert _title(path, thread_id) == ""
    store.set_title(conn, thread_id, "Торможение в 3-м повороте")
    store.set_title(conn, thread_id, blank)
    conn.close()

    assert _title(path, thread_id) == "Торможение в 3-м повороте"


def test_v7_database_gains_garage61_tables(tmp_path):
    """v7 → v8: таблицы Garage61 и колонки refs появляются, версия доходит до текущей."""
    path = tmp_path / "v7.db"
    conn = db.connect(path)  # свежая БД сразу на SCHEMA_VERSION
    # Откатываем метку версии и удаляем то, что должен создать шаг v7.
    conn.execute("PRAGMA user_version = 7")
    for table in ("community_laps", "garage61_profile", "community_setups"):
        conn.execute(f"DROP TABLE IF EXISTS {table}")
    # Убираем новые колонки refs, перестроив таблицу в v6-форме.
    conn.execute("ALTER TABLE refs RENAME TO refs__v6")
    conn.execute(
        "CREATE TABLE refs ("
        " id INTEGER PRIMARY KEY,"
        " track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,"
        " car_id INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,"
        " kind TEXT NOT NULL DEFAULT 'best',"
        " lap_id INTEGER REFERENCES laps(id) ON DELETE CASCADE,"
        " trace_path TEXT NOT NULL DEFAULT '',"
        " created_at TEXT NOT NULL DEFAULT (datetime('now')),"
        " UNIQUE (track_id, car_id, kind))"
    )
    conn.execute("INSERT INTO refs (id, track_id, car_id, kind, lap_id, trace_path, created_at)"
                " SELECT id, track_id, car_id, kind, lap_id, trace_path, created_at FROM refs__v6")
    conn.execute("DROP TABLE refs__v6")
    conn.commit()
    conn.close()

    conn = db.connect(path)  # миграция до текущей
    tables = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"community_laps", "garage61_profile", "community_setups"} <= tables
    refs_cols = db._columns(conn, "refs")
    assert {"lap_time", "duration_s"} <= refs_cols
    # Колонки nullable: пилоту не должны попасться NOT NULL-записи без значения.
    notnull = {row["name"]: row["notnull"] for row in conn.execute("PRAGMA table_info(refs)")}
    assert notnull["lap_time"] == 0
    assert notnull["duration_s"] == 0
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    conn.close()


def test_old_database_reaches_garage61_tables(tmp_path):
    """Полный путь v1 → v7 создаёт таблицы Garage61 и колонки refs."""
    path = make_v1_db(tmp_path / "old.db")
    db.connect(path).close()

    conn = _raw(path)
    tables = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    refs_cols = db._columns(conn, "refs")
    conn.close()
    assert {"community_laps", "garage61_profile", "community_setups"} <= tables
    assert {"lap_time", "duration_s"} <= refs_cols

