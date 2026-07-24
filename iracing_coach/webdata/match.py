"""Сопоставление локальных машин/трасс с каталогом /data.

`.ibt` даёт `CarPath` (`rt2000`) и `TrackName` (`okayama full`); каталог — свои
`dirpath` (`okayama\\full`). Совпадение обычно точное после нормализации
разделителей и регистра. Несопоставленное молча остаётся с `ir_*_id = 0`:
онлайн-блоки для него просто не появятся, локальный анализ не страдает.

Когда `catalog_cars`/`catalog_tracks` пусты (нет живого `sync`, например при
заморозке регистрации OAuth-приложений), индекс для соответствующей таблицы
строится из статического `catalog_seed.json` рядом с этим модулем — по
таблице независимо: если БД уже что-то знает, seed для неё игнорируется.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

_SEP = re.compile(r"[\\/\s]+")

_SEED_PATH = Path(__file__).parent / "catalog_seed.json"


def normalize_path(value: str) -> str:
    """Канон пути: нижний регистр, `\\`/`/`/пробелы → один пробел, схлопнуто."""
    return _SEP.sub(" ", value.strip()).lower()


def _load_seed() -> dict[str, list[Any]]:
    """Читает `catalog_seed.json`. Отсутствие/битый файл — не ошибка, а пустой seed."""
    try:
        with _SEED_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"cars": [], "tracks": []}
    if not isinstance(data, dict):
        return {"cars": [], "tracks": []}
    return data


def _seed_index(rows: Any, id_key: str) -> dict[str, int]:
    """Строит индекс `normalize_path(dirpath) -> id` из списка записей seed'а.

    Любая запись плохой формы (не dict, нет id, id не число) молча
    пропускается — один сломанный элемент не должен обнулять весь seed.
    """
    index: dict[str, int] = {}
    if not isinstance(rows, list):
        return index
    for row in rows:
        if not isinstance(row, dict):
            continue
        dirpath = row.get("dirpath")
        if not dirpath:
            continue
        try:
            row_id = int(row.get(id_key))
        except (TypeError, ValueError):
            continue
        index[normalize_path(str(dirpath))] = row_id
    return index


def match_catalog(conn: sqlite3.Connection) -> tuple[int, int]:
    """Проставить `cars.ir_car_id` и `tracks.ir_track_id` по каталогу.

    Возвращает (сопоставлено машин, сопоставлено трасс). Идемпотентна: гоняется
    после каждой выгрузки каталогов в `sync`. Если `catalog_cars`/
    `catalog_tracks` пусты (нет живого sync), соответствующий индекс строится
    из `catalog_seed.json` — БД остаётся приоритетнее seed'а per-table.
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

    if not car_index or not track_index:
        seed = _load_seed()
        if not car_index:
            car_index = _seed_index(seed.get("cars"), "ir_car_id")
        if not track_index:
            track_index = _seed_index(seed.get("tracks"), "ir_track_id")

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
