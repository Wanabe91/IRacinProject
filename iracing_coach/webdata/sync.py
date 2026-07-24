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
        try:
            conn.execute("ROLLBACK")
        except sqlite3.OperationalError:
            pass  # нет активной транзакции — откатывать нечего
        raise
    finally:
        conn.close()

    settings = app_settings.load(settings_path)
    settings.last_sync = datetime.now(timezone.utc).isoformat()
    app_settings.save(settings, settings_path)
    return result
