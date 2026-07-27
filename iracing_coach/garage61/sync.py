"""Единый sync Garage61: профиль + community-эталоны + сетапы.

Фасад для фонового sync (как ``webdata.sync.sync`` для iRacing): связывает три
пишущих шага (``statistics``, ``references``, ``setups``) и глушит ошибки по
отдельным связкам — sync идёт до конца, частичный результат лучше молчания.

Внимание: это ``iracing_coach.garage61.sync``, **не** ``webdata.sync``. Имена
совпадают намеренно (оба — фасады онлайн-sync своих платформ), но модули живут
в разных пакетах.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass

from . import references, setups, statistics

log = logging.getLogger(__name__)


@dataclass
class SyncAllResult:
    """Итог фонового sync: что обновилось, сколько записей добавлено."""

    profile: bool = False
    references: int = 0
    setups: int = 0
    pairs: int = 0  #: число перебранных связок (для диагностики)


def _all_pairs(conn: sqlite3.Connection) -> list[tuple[int, int]]:
    """Все связки трасса+машина, по которым в БД есть сессии."""
    rows = conn.execute(
        "SELECT DISTINCT s.track_id, s.car_id FROM sessions s"
    ).fetchall()
    return [(int(r["track_id"]), int(r["car_id"])) for r in rows]


def sync_all(
    client: object,
    conn: sqlite3.Connection,
    *,
    only_track_id: int | None = None,
    only_car_id: int | None = None,
    refs_limit: int = 5,
    setups_limit: int = 3,
) -> SyncAllResult:
    """Единый sync Garage61: статистика + community-эталоны + сетапи.

    Перебирает связки трасса+машина из ``sessions`` (или только указанную через
    ``only_track_id``/``only_car_id`` — оба должны быть заданы вместе). Для
    каждой связки зовёт ``references.fetch_top_n`` и ``setups.fetch_setups``.
    Ошибки по связкам глушим (log.warning), sync продолжается.

    Профиль пилота тянем один раз до цикла по связкам — он от машины/трассы не
    зависит. ``conn`` пишущее, миграции уже применены вызывающим.
    """
    result = SyncAllResult()

    # Профиль — один снимок на sync, от связки не зависит. Мягкая деградация
    # встроена в fetch_profile (любая ошибка → {}).
    snapshot = statistics.fetch_profile(client)
    result.profile = statistics.store(conn, snapshot)
    if result.profile:
        conn.commit()

    # Связки для перебора.
    if only_track_id is not None and only_car_id is not None:
        pairs = [(only_track_id, only_car_id)]
    elif only_track_id is None and only_car_id is None:
        pairs = _all_pairs(conn)
    else:
        # Один из фильтров без другого — некорректный вызов; sync парно-связочный.
        log.warning(
            "garage61.sync: only_track_id и only_car_id надо задавать вместе"
            " (получено track=%s car=%s) — связки перебираются все",
            only_track_id, only_car_id,
        )
        pairs = _all_pairs(conn)
    result.pairs = len(pairs)

    for track_id, car_id in pairs:
        try:
            result.references += references.fetch_top_n(
                client, conn, track_id=track_id, car_id=car_id, n=refs_limit,
            )
        except Exception as exc:  # noqa: BLE001 — одна связка не роняет sync
            log.warning("garage61.sync: эталоны car=%s track=%s упали: %s",
                        car_id, track_id, exc)
        try:
            result.setups += setups.fetch_setups(
                client, conn, track_id=track_id, car_id=car_id, limit=setups_limit,
            )
        except Exception as exc:  # noqa: BLE001 — одна связка не роняет sync
            log.warning("garage61.sync: сетапы car=%s track=%s упали: %s",
                        car_id, track_id, exc)

    return result
