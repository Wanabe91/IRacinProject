"""Экспорт троек «досье → совет → исход» для будущего обучения.

Долгосрочная цель — обучить собственную локальную модель на собственных данных.
Датасет задним числом не собрать, поэтому пишем с первого дня: `ai_threads` и
`ai_messages` уже хранят досье ровно в том виде, что видела модель, и полный ход
диалога.

Исход не вводится руками, а выводится: сетапы всех сессий лежат в `setups`,
поэтому следующая сессия на той же связке трасса+машина даёт и разницу сетапа, и
разницу медианы чистых кругов. Чисто читающий модуль — ничего не меняет.
"""

from __future__ import annotations

import json
import sqlite3
import statistics
from pathlib import Path


def _assistant_text(conn: sqlite3.Connection, thread_id: int) -> str:
    rows = conn.execute(
        "SELECT content FROM ai_messages WHERE thread_id = ? AND role = 'assistant'"
        " ORDER BY id",
        (thread_id,),
    )
    return "\n".join(r["content"] for r in rows if r["content"].strip())


def _median_clean(conn: sqlite3.Connection, session_id: int) -> float | None:
    times = [
        float(r["lap_time"])
        for r in conn.execute(
            "SELECT lap_time FROM laps WHERE session_id = ? AND is_clean = 1", (session_id,)
        )
    ]
    return statistics.median(times) if times else None


def _next_session(conn: sqlite3.Connection, session_id: int) -> int | None:
    meta = conn.execute(
        "SELECT track_id, car_id FROM sessions WHERE id = ?", (session_id,)
    ).fetchone()
    if meta is None:
        return None
    row = conn.execute(
        "SELECT id FROM sessions WHERE track_id = ? AND car_id = ? AND id > ?"
        " ORDER BY id ASC LIMIT 1",
        (meta["track_id"], meta["car_id"], session_id),
    ).fetchone()
    return int(row["id"]) if row else None


def _setup_changes(conn: sqlite3.Connection, from_id: int, to_id: int) -> list[dict]:
    """Что изменилось в сетапе от одной сессии к следующей."""
    before = {r["path"]: r for r in conn.execute(
        "SELECT path, raw, value FROM setups WHERE session_id = ?", (from_id,))}
    after = {r["path"]: r for r in conn.execute(
        "SELECT path, raw, value FROM setups WHERE session_id = ?", (to_id,))}
    changes = []
    for path in sorted(set(before) | set(after)):
        b, a = before.get(path), after.get(path)
        b_raw = b["raw"] if b else None
        a_raw = a["raw"] if a else None
        if b_raw == a_raw:
            continue
        delta = None
        if b and a and b["value"] is not None and a["value"] is not None:
            delta = round(a["value"] - b["value"], 3)
        changes.append({"path": path, "from": b_raw, "to": a_raw, "delta": delta})
    return changes


def _outcome(conn: sqlite3.Connection, session_id: int) -> dict | None:
    """Что дал следующий заезд на той же связке: изменения сетапа и сдвиг темпа.

    «Совет, за которым последовало именно предложенное изменение» пометить
    автоматически нельзя без разбора текста — это оставлено на потом. Здесь
    выводится объективная часть: что покрутили и как сместилась медиана.
    """
    next_id = _next_session(conn, session_id)
    if next_id is None:
        return None
    here, there = _median_clean(conn, session_id), _median_clean(conn, next_id)
    delta = round(there - here, 3) if here is not None and there is not None else None
    return {
        "next_session_id": next_id,
        "setup_changes": _setup_changes(conn, session_id, next_id),
        "median_clean_delta_s": delta,
    }


def export(conn: sqlite3.Connection, out_path: str | Path) -> int:
    """Записать по строке JSONL на каждый тред. Возвращает число строк."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    threads = conn.execute(
        "SELECT id, session_id, provider, model, dossier, created_at FROM ai_threads ORDER BY id"
    ).fetchall()

    written = 0
    with out_path.open("w", encoding="utf-8") as handle:
        for thread in threads:
            record = {
                "thread_id": int(thread["id"]),
                "session_id": int(thread["session_id"]),
                "provider": thread["provider"],
                "model": thread["model"],
                "created_at": thread["created_at"],
                "dossier": json.loads(thread["dossier"] or "{}"),
                "advice": _assistant_text(conn, int(thread["id"])),
                "outcome": _outcome(conn, int(thread["session_id"])),
            }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            written += 1
    return written
