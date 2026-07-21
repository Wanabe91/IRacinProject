"""HTTP-слой: JSON для дашборда и отдача статики.

Бэкенд пишется набело и переживёт замену фронта: на первом этапе к нему
подключён голый HTML для проверки цифр, дальше — свёрстанный дашборд.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .metrics import per_turn_delta
from .traces import read_trace
from .turns import Turn

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

app = FastAPI(title="iRacing Coach", docs_url="/api/docs")


@contextmanager
def _conn() -> Iterator[sqlite3.Connection]:
    """Соединение на запрос, гарантированно закрытое.

    Штатный контекст-менеджер sqlite3 завершает транзакцию, но соединение не
    закрывает — на каждом запросе утекал бы хэндл, и база оставалась бы
    заблокированной для импорта.
    """
    conn = db.connect(db.DEFAULT_DB_PATH, ensure_schema=False)
    try:
        yield conn
    finally:
        conn.close()


def _rows(query: str, params: tuple = ()) -> list[dict]:
    with _conn() as conn:
        return [dict(row) for row in conn.execute(query, params).fetchall()]


def _turns_of(conn: sqlite3.Connection, track_id: int) -> list[Turn]:
    return [
        Turn(
            row["turn_no"], row["start_pct"], row["apex_pct"], row["end_pct"],
            row["direction"], row["radius_m"],
        )
        for row in conn.execute(
            "SELECT * FROM turns WHERE track_id = ? ORDER BY turn_no", (track_id,)
        )
    ]


@app.get("/api/sessions")
def sessions() -> list[dict]:
    return _rows(
        "SELECT s.id, s.session_type, s.started_at, t.display_name AS track,"
        " t.id AS track_id, c.screen_name AS car,"
        " COUNT(l.id) AS laps, MIN(CASE WHEN l.is_clean THEN l.lap_time END) AS best"
        " FROM sessions s"
        " JOIN tracks t ON t.id = s.track_id"
        " JOIN cars c ON c.id = s.car_id"
        " LEFT JOIN laps l ON l.session_id = s.id"
        " GROUP BY s.id ORDER BY s.started_at DESC, s.id DESC"
    )


@app.get("/api/sessions/{session_id}/laps")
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


@app.get("/api/laps/{lap_id}")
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
        reference = conn.execute(
            "SELECT lap_id FROM refs WHERE track_id = ? AND car_id = ? AND kind = 'best'",
            (lap["track_id"], lap["car_id"]),
        ).fetchone()

    return {
        "lap": dict(lap),
        "metrics": metrics,
        "findings": findings,
        "reference_lap_id": reference["lap_id"] if reference else None,
    }


@app.get("/api/laps/{lap_id}/trace")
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


@app.get("/api/tracks/{track_id}/turns")
def track_turns(track_id: int) -> list[dict]:
    return _rows("SELECT * FROM turns WHERE track_id = ? ORDER BY turn_no", (track_id,))


@app.get("/api/compare")
def compare(lap: int, reference: int | None = None) -> dict:
    """Дельта круга к эталону: кривая по дистанции и разложение по поворотам."""
    with _conn() as conn:
        target = conn.execute(
            "SELECT l.id, l.duration_s, l.lap_time, l.trace_path, s.track_id, s.car_id"
            " FROM laps l JOIN sessions s ON s.id = l.session_id WHERE l.id = ?",
            (lap,),
        ).fetchone()
        if target is None:
            raise HTTPException(404, "круг не найден")

        if reference is None:
            found = conn.execute(
                "SELECT lap_id FROM refs WHERE track_id = ? AND car_id = ? AND kind = 'best'",
                (target["track_id"], target["car_id"]),
            ).fetchone()
            if found is None:
                raise HTTPException(404, "эталон ещё не выбран")
            reference = int(found["lap_id"])

        ref = conn.execute(
            "SELECT id, duration_s, lap_time, trace_path FROM laps WHERE id = ?", (reference,)
        ).fetchone()
        if ref is None:
            raise HTTPException(404, "эталонный круг не найден")

        turns = _turns_of(conn, target["track_id"])

    lap_trace_data = read_trace(target["trace_path"])
    ref_trace_data = read_trace(ref["trace_path"])
    curve = lap_trace_data["t"] - ref_trace_data["t"]
    deltas = per_turn_delta(
        lap_trace_data, ref_trace_data, turns, target["duration_s"], ref["duration_s"]
    )

    return {
        "lap_id": target["id"],
        "reference_lap_id": ref["id"],
        "lap_time": target["lap_time"],
        "reference_time": ref["lap_time"],
        # Дельта считается от линии до линии. На первом круге гонки официальное
        # время включает ещё и старт с решётки, поэтому отдаём обе величины —
        # иначе разница чисел на экране не сойдётся с показанным отставанием.
        "lap_duration": target["duration_s"],
        "reference_duration": ref["duration_s"],
        "total_delta": target["duration_s"] - ref["duration_s"],
        "dist_pct": lap_trace_data["dist_pct"].tolist(),
        "delta": curve.tolist(),
        "per_turn": [
            {"turn_no": number, "delta_s": value} for number, value in sorted(deltas.items())
        ],
    }


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
