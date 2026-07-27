"""Скачивание community-кругов Garage61 под связку трасса+машина.

Community-круги — чужие круги тех, на кого подписан пилот (``drivers='following'``)
и/или тимейты. Локальный best уже есть в ``laps``; чужие быстрее меня — материал
для идеального круга и одиночного community-эталона (``refs kind='community'``).

Пишущий путь: открывает своё соединение, кладёт каждый скачанный круг в
``data/laps/garage61/<g61_lap_id>.parquet`` и регистрирует строку в
``community_laps``. Самый быстрый из топ-N становится ``refs kind='community'`` с
``lap_id=NULL`` (в ``laps`` его нет) и ``trace_path``/``lap_time``/``duration_s``.

Мягкая деградация: нет Pro / нет сети / нет following под условия / мост ID не
сработал — ``fetch_top_n`` возвращает ``0`` и не бросает. Фича молчит, как весь
онлайн-слой без учётки.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from ..traces import DEFAULT_TRACE_DIR, write_trace
from . import csv as g61_csv
from . import ids
from ._common import (
    conditions_filter as _conditions_filter,
    conditions_from_lap as _conditions_from_lap,
    driver_name as _driver_name,
    drivers_filter as _drivers_filter,
    teams_filter as _teams_filter,
)

log = logging.getLogger(__name__)

#: Папка для community-трассировок. Отдельная от ``<session_id>/<lap_no>.parquet``
#: — чужие круги не привязаны к локальной сессии.
COMMUNITY_TRACE_DIR = Path(DEFAULT_TRACE_DIR) / "garage61"


@dataclass
class SyncResult:
    """Совместим по форме с ``webdata.sync.SyncResult`` для единого вывода."""

    cars: int = 0
    tracks: int = 0
    community_laps: int = 0
    refs_updated: int = 0


def _track_length(conn: sqlite3.Connection, track_id: int) -> float | None:
    row = conn.execute("SELECT length_m FROM tracks WHERE id = ?", (track_id,)).fetchone()
    if not row:
        return None
    value = row["length_m"]
    return float(value) if value else None


def _write_community_lap(
    conn: sqlite3.Connection,
    *,
    track_id: int,
    car_id: int,
    lap: dict,
    trace_path: Path,
    duration: float,
) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO community_laps"
        " (track_id, car_id, g61_lap_id, driver_name, lap_time, duration_s,"
        "  trace_path, conditions) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            track_id,
            car_id,
            str(lap["id"]),
            _driver_name(lap),
            float(lap.get("lapTime") or lap.get("lap_time") or 0.0),
            float(duration),
            str(trace_path),
            _conditions_from_lap(lap),
        ),
    )


def _write_community_ref(
    conn: sqlite3.Connection,
    *,
    track_id: int,
    car_id: int,
    lap: dict,
    trace_path: Path,
    duration: float,
) -> None:
    """Самый быстрый community-круг → refs kind='community' (lap_id=NULL).

    ``lap_time``/``duration_s`` — новые колонки v7: унификация пути чтения эталона
    (R6, Этап 3). ``lap_id`` остаётся NULL, потому что чужой круг не лежит в
    ``laps`` и не имеет локального id.
    """
    conn.execute(
        "INSERT OR REPLACE INTO refs"
        " (track_id, car_id, kind, lap_id, trace_path, lap_time, duration_s)"
        " VALUES (?, ?, 'community', NULL, ?, ?, ?)",
        (
            track_id,
            car_id,
            str(trace_path),
            float(lap.get("lapTime") or lap.get("lap_time") or 0.0),
            float(duration),
        ),
    )


def fetch_top_n(
    client: object,
    conn: sqlite3.Connection,
    track_id: int,
    car_id: int,
    *,
    n: int = 5,
    conditions: dict | None = None,
    trace_root: Path | None = None,
) -> int:
    """Скачать топ-N чужих кругов под связку и условия, сохранить в БД.

    Возвращает число скачанных кругов (0 при мягкой деградации). Шаги — см.
    модульный docstring. ``trace_root`` — для тестов (по умолчанию
    ``data/laps/garage61``); ``conn`` пишущее, миграции уже применены.
    """
    # 1. Мост ID: без него запрос к Garage61 бессмысленен (cars/tracks — g61_id).
    try:
        g61_car, g61_track = ids.resolve(client, conn, car_id, track_id)
    except Exception:  # noqa: BLE001 — мост молчит на любой сбой (сеть/Pro/бандл)
        log.warning("garage61: мост ID для car=%s track=%s не сработал", car_id, track_id)
        return 0
    if g61_car is None or g61_track is None:
        log.info(
            "garage61: нет моста ID для car=%s track=%s — community-эталон пропущен",
            car_id, track_id,
        )
        return 0

    drivers = _drivers_filter()
    teams = _teams_filter()
    if not drivers and not teams:
        # following выключен и тимейтов нет — фича спит (см. _drivers_filter).
        return 0

    cond_filter = _conditions_filter(conditions)
    track_length_m = _track_length(conn, track_id)

    # 2. Запрос топ-N. Любой сетевой сбой → фича молчит.
    try:
        laps = client.laps(
            cars=g61_car,
            tracks=g61_track,
            drivers=drivers,
            teams=teams or None,
            lap_types=[1],
            include_unclean=False,
            group="driver-car",
            limit=n,
            telemetry_required=True,
            **cond_filter,
        )
    except Exception as exc:  # noqa: BLE001 — сеть/Pro/SDK: мягкая деградация
        log.warning("garage61: laps() для car=%s track=%s упал: %s", car_id, track_id, exc)
        return 0
    if not laps:
        log.info(
            "garage61: нет community-кругов под условия для car=%s track=%s",
            car_id, track_id,
        )
        return 0

    root = Path(trace_root) if trace_root is not None else COMMUNITY_TRACE_DIR
    downloaded: list[tuple[dict, Path, float]] = []

    # 3. Каждый круг: CSV → ресемплинг → trace → community_laps.
    for lap in laps:
        lap_id = lap.get("id")
        if not lap_id:
            continue
        try:
            csv_text = client.lap_csv(str(lap_id))
            parsed = g61_csv.parse(csv_text)
            trace, duration = g61_csv.resample(parsed, track_length_m=track_length_m)
        except Exception as exc:  # noqa: BLE001 — один битый круг не роняет sync
            log.warning("garage61: круг %s пропущен (CSV/ресемплинг): %s", lap_id, exc)
            continue
        trace_path = root / f"{lap_id}.parquet"
        write_trace(trace_path, trace)
        _write_community_lap(
            conn,
            track_id=track_id,
            car_id=car_id,
            lap=lap,
            trace_path=trace_path,
            duration=duration,
        )
        downloaded.append((lap, trace_path, duration))

    if not downloaded:
        return 0

    # 4. Самый быстрый → refs kind='community'.
    def _lap_time(item: tuple[dict, Path, float]) -> float:
        lap = item[0]
        return float(lap.get("lapTime") or lap.get("lap_time") or float("inf"))

    fastest = min(downloaded, key=_lap_time)
    _write_community_ref(
        conn,
        track_id=track_id,
        car_id=car_id,
        lap=fastest[0],
        trace_path=fastest[1],
        duration=fastest[2],
    )
    conn.commit()
    return len(downloaded)
