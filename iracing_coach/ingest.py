"""Импорт телеметрии и пересчёт анализа.

Работа разделена на два прохода, и это осознанно:

* `import_file` — разбор одного .ibt: круги, трассировки, метрики круга.
  Зависит только от самого файла.
* `analyse` — разметка поворотов, выбор эталона, пер-поворотные метрики и
  подсказки. Зависит от *всей* накопленной базы: эталон улучшается с каждой
  новой сессией, и повороты стоит размечать по лучшему кругу из имеющихся.

Смешивать проходы нельзя — иначе первый импорт разметит трассу по случайному
кругу, и все последующие сравнения унаследуют эту случайность.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import db
from .coach import analyse_lap, analyse_turns
from .ibt import IbtError, IbtFile
from .laps import resample_lap, split_laps
from .metrics import lap_metrics, per_turn_delta, turn_metrics
from .setup import parse_setup
from .traces import DEFAULT_TRACE_DIR, read_trace, trace_path, write_trace
from .turns import Turn, detect_turns


@dataclass
class ImportResult:
    path: Path
    session_id: int | None
    laps_imported: int
    skipped: bool
    reason: str = ""


@dataclass
class ReparseResult:
    session_id: int
    path: Path
    setup_params: int
    traces_rewritten: int
    skipped: bool
    reason: str = ""


def _started_at(file: IbtFile) -> str:
    try:
        return datetime.fromtimestamp(file.session_start_date, tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return ""


def import_file(
    conn: sqlite3.Connection, path: str | Path, trace_root: str | Path = DEFAULT_TRACE_DIR
) -> ImportResult:
    """Разобрать один .ibt. Повторный импорт того же файла — пустая операция."""
    path = Path(path)
    with IbtFile(path) as file:
        file_hash = file.file_hash()
        if db.session_id_for_hash(conn, file_hash) is not None:
            return ImportResult(path, None, 0, skipped=True, reason="уже импортирован")

        info = file.session_info
        setup = parse_setup(file.raw_session_info)
        data = file.read()
        tick_rate = file.tick_rate
        started_at = _started_at(file)

    laps = split_laps(data, tick_rate)
    complete = [lap for lap in laps if lap.is_complete]
    if not complete:
        return ImportResult(path, None, 0, skipped=True, reason="нет полных кругов")

    session_num = int(data["SessionNum"][-1]) if "SessionNum" in data else 0
    track_id = db.get_or_create_track(
        conn,
        info.track_name,
        info.track_display_name,
        info.track_config,
        info.track_length_m,
        info.track_num_turns,
    )
    car_id = db.get_or_create_car(conn, info.car_path, info.car_screen_name)

    cursor = conn.execute(
        "INSERT INTO sessions (ibt_path, file_hash, track_id, car_id, session_type,"
        " started_at, tick_rate, driver_name, driver_custid, irating, license)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(path),
            file_hash,
            track_id,
            car_id,
            info.sessions.get(session_num, ""),
            started_at,
            tick_rate,
            info.driver_name,
            info.driver_custid,
            info.irating,
            info.license,
        ),
    )
    session_id = int(cursor.lastrowid)
    db.store_setup(conn, session_id, setup)

    for lap in complete:
        # Точная длительность считается вместе с трассировкой: она берётся с той
        # же оси дистанции, поэтому дельты по участкам сходятся в сумме.
        trace, duration = resample_lap(data, lap, tick_rate)
        destination = write_trace(trace_path(session_id, lap.number, trace_root), trace)
        lap_cursor = conn.execute(
            "INSERT INTO laps (session_id, lap_no, lap_time, duration_s, is_complete, is_valid,"
            " is_clean, is_out_lap, is_in_lap, incidents, fuel_used, trace_path)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session_id,
                lap.number,
                lap.lap_time,
                duration,
                int(lap.is_complete),
                int(lap.is_valid),
                int(lap.is_clean),
                int(lap.is_out_lap),
                int(lap.is_in_lap),
                lap.incidents,
                lap.fuel_used,
                str(destination),
            ),
        )
        db.store_metrics(conn, int(lap_cursor.lastrowid), lap_metrics(trace, duration))

    conn.commit()
    return ImportResult(path, session_id, len(complete), skipped=False)


def import_directory(
    conn: sqlite3.Connection,
    directory: str | Path,
    trace_root: str | Path = DEFAULT_TRACE_DIR,
) -> list[ImportResult]:
    return [
        import_file(conn, path, trace_root)
        for path in sorted(Path(directory).glob("*.ibt"))
    ]


# -- обратное заполнение из файла --------------------------------------------


def reparse(
    conn: sqlite3.Connection, trace_root: str | Path = DEFAULT_TRACE_DIR
) -> list[ReparseResult]:
    """Перечитать .ibt всех сессий и дописать то, что выводится из файла.

    Сетап и новые каналы телеметрии приходят из самого .ibt, то есть относятся к
    первому проходу (`import_file`). Он идемпотентен по `file_hash` и уже
    отработал по всем файлам, поэтому пополнить старые сессии новыми данными
    можно только перечитав файлы заново — этим и занят `reparse`.

    Отдельная команда, а не расширение `analyse`: `analyse` по контракту не
    трогает файлы, он считает по накопленной базе. Смешать их — стереть границу
    между двумя проходами, ключевой инвариант проекта.

    Файл, которого больше нет на диске или чьё содержимое разошлось с
    сохранённым хешем, пропускается с причиной, а не роняет прогон: у сессии
    остаётся то, что было.
    """
    results: list[ReparseResult] = []
    sessions = conn.execute(
        "SELECT id, ibt_path, file_hash FROM sessions ORDER BY id"
    ).fetchall()

    for srow in sessions:
        session_id = int(srow["id"])
        path = Path(srow["ibt_path"])
        if not path.exists():
            results.append(
                ReparseResult(session_id, path, 0, 0, True, "файла нет на диске")
            )
            continue

        try:
            with IbtFile(path) as file:
                if file.file_hash() != srow["file_hash"]:
                    results.append(
                        ReparseResult(session_id, path, 0, 0, True, "содержимое изменилось")
                    )
                    continue
                setup = parse_setup(file.raw_session_info)
                info = file.session_info
                data = file.read()
                tick_rate = file.tick_rate
        except IbtError as exc:
            results.append(ReparseResult(session_id, path, 0, 0, True, str(exc)))
            continue

        # Идентичность пилота приходит из того же .ibt — обратно заполняем и её.
        conn.execute(
            "UPDATE sessions SET driver_name = ?, driver_custid = ?, irating = ?,"
            " license = ? WHERE id = ?",
            (info.driver_name, info.driver_custid, info.irating, info.license, session_id),
        )
        params = db.store_setup(conn, session_id, setup)

        # Перезаписываем трассировки уже импортированных кругов с новым набором
        # каналов. Круги сопоставляем по номеру: границы кругов детерминированы,
        # так что тот же файл даёт тот же разрез.
        complete = {lap.number: lap for lap in split_laps(data, tick_rate) if lap.is_complete}
        stored = conn.execute(
            "SELECT lap_no, trace_path FROM laps WHERE session_id = ?", (session_id,)
        ).fetchall()
        rewritten = 0
        for lrow in stored:
            lap = complete.get(int(lrow["lap_no"]))
            if lap is None or not lrow["trace_path"]:
                continue
            trace, _ = resample_lap(data, lap, tick_rate)
            write_trace(lrow["trace_path"], trace)
            rewritten += 1

        results.append(ReparseResult(session_id, path, params, rewritten, False))

    conn.commit()
    return results


# -- второй проход: анализ ---------------------------------------------------


def _fastest_clean_lap(conn: sqlite3.Connection, track_id: int, car_id: int | None = None):
    query = (
        "SELECT l.id, l.lap_time, l.duration_s, l.trace_path FROM laps l"
        " JOIN sessions s ON s.id = l.session_id"
        " WHERE s.track_id = ? AND l.is_clean = 1"
    )
    params: list[object] = [track_id]
    if car_id is not None:
        query += " AND s.car_id = ?"
        params.append(car_id)
    query += " ORDER BY l.lap_time LIMIT 1"
    return conn.execute(query, params).fetchone()


def ensure_turns(conn: sqlite3.Connection, track_id: int, car_id: int) -> list[Turn]:
    """Разметить повороты связки трасса+машина, если этого ещё не сделали.

    Повороты размечаются на машину, а не только на трассу: границы и точка
    торможения зависят от машины, поэтому у каждой связки своя разметка по её
    лучшему кругу. Ручную правку не трогаем: как только пилот поправил границы,
    автоматика больше не имеет права их переписывать.
    """
    existing = conn.execute(
        "SELECT turn_no, start_pct, apex_pct, end_pct, direction, radius_m, source"
        " FROM turns WHERE track_id = ? AND car_id = ? ORDER BY turn_no",
        (track_id, car_id),
    ).fetchall()
    if existing:
        return [
            Turn(
                row["turn_no"],
                row["start_pct"],
                row["apex_pct"],
                row["end_pct"],
                row["direction"],
                row["radius_m"],
            )
            for row in existing
        ]

    track = conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
    reference = _fastest_clean_lap(conn, track_id, car_id)
    if reference is None:
        return []

    trace = read_trace(reference["trace_path"])
    turns = detect_turns(
        trace["Speed"],
        trace["YawRate"],
        trace.get("LatAccel"),
        expected_count=track["num_turns"] or None,
        track_length_m=track["length_m"],
    )
    conn.executemany(
        "INSERT OR REPLACE INTO turns (track_id, car_id, turn_no, start_pct, apex_pct, end_pct,"
        " direction, radius_m, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'auto')",
        [
            (track_id, car_id, t.number, t.start_pct, t.apex_pct, t.end_pct, t.direction, t.radius_m)
            for t in turns
        ],
    )
    conn.commit()
    return turns


def _turn_ids(conn: sqlite3.Connection, track_id: int, car_id: int) -> dict[int, int]:
    rows = conn.execute(
        "SELECT id, turn_no FROM turns WHERE track_id = ? AND car_id = ?", (track_id, car_id)
    )
    return {int(row["turn_no"]): int(row["id"]) for row in rows}


def analyse(conn: sqlite3.Connection) -> dict[str, int]:
    """Разметить повороты, выбрать эталоны, посчитать пер-поворотные метрики и подсказки."""
    stats = {"tracks": 0, "laps": 0, "findings": 0}

    for track in conn.execute("SELECT * FROM tracks").fetchall():
        track_id = int(track["id"])
        length_m = float(track["length_m"])
        track_counted = False

        cars = conn.execute(
            "SELECT DISTINCT car_id FROM sessions WHERE track_id = ?", (track_id,)
        ).fetchall()
        for car_row in cars:
            car_id = int(car_row["car_id"])
            turns = ensure_turns(conn, track_id, car_id)
            if not turns:
                continue
            turn_ids = _turn_ids(conn, track_id, car_id)
            if not track_counted:
                stats["tracks"] += 1
                track_counted = True

            reference = _fastest_clean_lap(conn, track_id, car_id)
            if reference is None:
                continue

            ref_trace = read_trace(reference["trace_path"])
            # Для арифметики по трассировке нужна длительность от линии до линии,
            # а не официальное время: они расходятся на первом круге гонки.
            ref_duration = float(reference["duration_s"])
            ref_lap_id = int(reference["id"])
            # Локальный эталон: lap_time/duration_s дублируют laps, чтобы compare
            # и ideal_lap читали эталон из refs единообразно (R6) — без join'а laps
            # для best и без laps вовсе для community. INSERT OR REPLACE + UNIQUE
            # (track_id, car_id, kind) => повторный analyse перезаписывает, не дублирует.
            conn.execute(
                "INSERT OR REPLACE INTO refs"
                " (track_id, car_id, kind, lap_id, trace_path, lap_time, duration_s)"
                " VALUES (?, ?, 'best', ?, ?, ?, ?)",
                (
                    track_id,
                    car_id,
                    ref_lap_id,
                    reference["trace_path"],
                    float(reference["lap_time"]),
                    ref_duration,
                ),
            )

            # Community-эталон: самый быстрый круг из community_laps связки.
            # Переписываем на каждом analyse — sync мог прибавить/обновить круги,
            # и refs обязан отражать текущую БД. lap_id=NULL: чужой круг не лежит
            # в laps. Повороты НЕ переобнаруживаются — turns едины для связки.
            community = conn.execute(
                "SELECT lap_time, duration_s, trace_path FROM community_laps"
                " WHERE track_id = ? AND car_id = ?"
                " ORDER BY lap_time ASC LIMIT 1",
                (track_id, car_id),
            ).fetchone()
            if community is not None:
                conn.execute(
                    "INSERT OR REPLACE INTO refs"
                    " (track_id, car_id, kind, lap_id, trace_path, lap_time, duration_s)"
                    " VALUES (?, ?, 'community', NULL, ?, ?, ?)",
                    (
                        track_id,
                        car_id,
                        community["trace_path"],
                        float(community["lap_time"]),
                        float(community["duration_s"]),
                    ),
                )

            ref_turn_metrics = {
                turn.number: turn_metrics(ref_trace, turn, ref_duration, length_m)
                for turn in turns
            }
            ref_lap_metrics = _load_metrics(conn, ref_lap_id)

            laps = conn.execute(
                "SELECT l.id, l.duration_s, l.trace_path FROM laps l"
                " JOIN sessions s ON s.id = l.session_id"
                " WHERE s.track_id = ? AND s.car_id = ? AND l.is_complete = 1",
                (track_id, car_id),
            ).fetchall()

            for lap in laps:
                lap_id = int(lap["id"])
                trace = read_trace(lap["trace_path"])
                duration = float(lap["duration_s"])

                measured = {
                    turn.number: turn_metrics(trace, turn, duration, length_m) for turn in turns
                }
                for turn_no, values in measured.items():
                    db.store_turn_metrics(conn, lap_id, turn_ids[turn_no], values)

                deltas = per_turn_delta(trace, ref_trace, turns, duration, ref_duration)
                conn.execute("DELETE FROM findings WHERE lap_id = ?", (lap_id,))
                if lap_id == ref_lap_id:
                    stats["laps"] += 1
                    continue

                findings = analyse_turns(deltas, measured, ref_turn_metrics)
                findings += analyse_lap(_load_metrics(conn, lap_id), ref_lap_metrics)
                conn.executemany(
                    "INSERT INTO findings (lap_id, turn_id, rule_key, severity, time_loss_s,"
                    " message) VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (
                            lap_id,
                            turn_ids.get(f.turn_no) if f.turn_no else None,
                            f.rule_key,
                            f.severity,
                            f.time_loss_s,
                            f.message,
                        )
                        for f in findings
                    ],
                )
                stats["findings"] += len(findings)
                stats["laps"] += 1

    conn.commit()
    return stats


def _load_metrics(conn: sqlite3.Connection, lap_id: int) -> dict[str, float]:
    rows = conn.execute(
        "SELECT key, value FROM lap_metrics WHERE lap_id = ?", (lap_id,)
    ).fetchall()
    return {row["key"]: float(row["value"]) for row in rows}
