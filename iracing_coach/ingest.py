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
from .ibt import IbtFile
from .laps import resample_lap, split_laps
from .metrics import lap_metrics, per_turn_delta, turn_metrics
from .traces import DEFAULT_TRACE_DIR, read_trace, trace_path, write_trace
from .turns import Turn, detect_turns


@dataclass
class ImportResult:
    path: Path
    session_id: int | None
    laps_imported: int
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
        " started_at, tick_rate) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            str(path),
            file_hash,
            track_id,
            car_id,
            info.sessions.get(session_num, ""),
            started_at,
            tick_rate,
        ),
    )
    session_id = int(cursor.lastrowid)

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
            conn.execute(
                "INSERT OR REPLACE INTO refs (track_id, car_id, kind, lap_id, trace_path)"
                " VALUES (?, ?, 'best', ?, ?)",
                (track_id, car_id, ref_lap_id, reference["trace_path"]),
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
