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
