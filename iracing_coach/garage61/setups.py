"""Скачивание community-сетапов Garage61 под связку трасса+машина.

Community-сетапы — сетапы чужих кругов тех, на кого подписан пилот
(``drivers='following'``) и/или тимейтов. Локальные сетапы сессий уже в
``setups``; чужие — материал для инженера: что ставить под похожие условия.

Хранится **топ-N с условиями** (см. решение в проектной сессии): сетап зависит
от температуры трассы и влажности, поэтому инженер сам выбирает ближайший по
условиям к текущей сессии (``ai/facts.community_setup_references``), а не
получает один «самый быстрый», который мог быть установлен при 15 °C.

Пишущий путь: для каждого круга с ``setup_required=True`` извлекается сетап
(поле ``setup`` в ответе ``/laps``, толерантный парсинг) + условия (как в
``references``), и пишется в ``community_setups``.

Мягкая деградация: нет Pro / нет following / мост ID не сработал / сеть —
``fetch_setups`` возвращает ``0`` и не бросает. Фича молчит, как весь онлайн-слой
без учётки. Идемпотентность: ``UNIQUE (track_id, car_id, g61_lap_id)`` +
``INSERT OR REPLACE``.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any

from . import ids
from ._common import (
    conditions_filter as _conditions_filter,
    conditions_from_lap as _conditions_from_lap,
    driver_name as _driver_name,
    drivers_filter as _drivers_filter,
    teams_filter as _teams_filter,
)

log = logging.getLogger(__name__)


def _setup_from_lap(lap: dict) -> dict:
    """Толерантный парсинг сетапа из ответа ``/laps``.

    Точная структура сетапа в ответе Garage61 не зафиксирована публично (R3):
    поэтому пробуем несколько форм и отдаём что нашли.

    - ``dict`` вида ``{path: {"raw": ..., "value": ..., "unit": ...}}`` — плоский
      JSON-сетап, как локальный ``setups``.
    - ``dict`` вида ``{path: <число или строка>}`` — каждая запись это просто
      значение; ``raw`` совпадает со значением.
    - ``list[{"path": ..., "raw": ..., "value": ..., "unit": ...}]`` — массив
      параметров, приводим к тому же dict по ``path``.
    - любой другой — пустой dict (сетапа нет, но круг остаётся в выборке).

    Возвращает плоский dict ``{path: {"raw", "value", "unit"}}`` для хранения в
    ``setup_json``.
    """
    raw = lap.get("setup")
    if raw is None:
        # Альтернативные имена поля, которые встречаются в SDK/доке.
        raw = lap.get("seeSetup") or lap.get("carSetup") or lap.get("car_setup")
    if isinstance(raw, list):
        out: dict[str, dict[str, Any]] = {}
        for item in raw:
            if not isinstance(item, dict):
                continue
            path = item.get("path") or item.get("name")
            if not path:
                continue
            out[str(path)] = {
                "raw": item.get("raw", item.get("value")),
                "value": item.get("value"),
                "unit": item.get("unit", ""),
            }
        return out
    if isinstance(raw, dict):
        out = {}
        for path, entry in raw.items():
            if isinstance(entry, dict):
                out[str(path)] = {
                    "raw": entry.get("raw", entry.get("value")),
                    "value": entry.get("value"),
                    "unit": entry.get("unit", ""),
                }
            else:
                # {path: value} — единственное значение, без raw/unit.
                out[str(path)] = {"raw": entry, "value": _as_float(entry), "unit": ""}
        return out
    return {}


def _as_float(value: Any) -> float | None:
    """Попытаться прочитать значение как float; иначе None (сетап бывает текстом)."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _write_community_setup(
    conn: sqlite3.Connection,
    *,
    track_id: int,
    car_id: int,
    lap: dict,
) -> None:
    setup_json = json.dumps(_setup_from_lap(lap), ensure_ascii=False)
    conn.execute(
        "INSERT OR REPLACE INTO community_setups"
        " (track_id, car_id, g61_lap_id, driver_name, lap_time, setup_json, conditions)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            track_id,
            car_id,
            str(lap["id"]),
            _driver_name(lap),
            float(lap.get("lapTime") or lap.get("lap_time") or 0.0),
            setup_json,
            _conditions_from_lap(lap),
        ),
    )


def fetch_setups(
    client: object,
    conn: sqlite3.Connection,
    track_id: int,
    car_id: int,
    *,
    limit: int = 3,
) -> int:
    """Скачать топ-N чужих сетапов под связку, сохранить в ``community_setups``.

    Возвращает число сохранённых сетапов. ``0`` при мягкой деградации (нет Pro,
    нет following, мост ID не сработал, сеть). Шаги — зеркало
    ``references.fetch_top_n``, но для сетапов.

    Имя параметра SDK — ``setup_required`` (маппится в HTTP ``seeSetup``).
    ``telemetry_required`` НЕ ставим: сетап виден и без телеметрии (Pro даёт
    именно сетап, а не CSV), поэтому ради сетапа требовать телеметрию — сужать
    выборку без причины.
    """
    # 1. Мост ID: без него запрос к Garage61 бессмысленен (cars/tracks — g61_id).
    try:
        g61_car, g61_track = ids.resolve(client, conn, car_id, track_id)
    except Exception:  # noqa: BLE001 — мост молчит на любой сбой (сеть/Pro/бандл)
        log.warning("garage61: мост ID для car=%s track=%s не сработал", car_id, track_id)
        return 0
    if g61_car is None or g61_track is None:
        log.info(
            "garage61: нет моста ID для car=%s track=%s — community-сетапы пропущены",
            car_id, track_id,
        )
        return 0

    drivers = _drivers_filter()
    teams = _teams_filter()
    if not drivers and not teams:
        # following выключен и тимейтов нет — источников нет, фича спит.
        return 0

    cond_filter = _conditions_filter(None)

    # 2. Запрос топ-N сетапов. ``setup_required=True`` → SDK шлёт seeSetup=True.
    try:
        laps = client.laps(
            cars=g61_car,
            tracks=g61_track,
            drivers=drivers,
            teams=teams or None,
            setup_required=True,
            lap_types=[1],
            include_unclean=False,
            group="driver-car",
            limit=limit,
            **cond_filter,
        )
    except Exception as exc:  # noqa: BLE001 — сеть/Pro/SDK: мягкая деградация
        log.warning("garage61: laps(setup_required) для car=%s track=%s упал: %s",
                    car_id, track_id, exc)
        return 0
    if not laps:
        log.info(
            "garage61: нет community-сетапов под условия для car=%s track=%s",
            car_id, track_id,
        )
        return 0

    # 3. Каждый круг: вытащить сетап + условия → community_setups.
    saved = 0
    for lap in laps:
        lap_id = lap.get("id")
        if not lap_id:
            continue
        try:
            _write_community_setup(
                conn, track_id=track_id, car_id=car_id, lap=lap,
            )
            saved += 1
        except Exception as exc:  # noqa: BLE001 — один битый круг не роняет sync
            log.warning("garage61: сетап круга %s пропущен: %s", lap_id, exc)
            continue

    if saved:
        conn.commit()
    return saved
