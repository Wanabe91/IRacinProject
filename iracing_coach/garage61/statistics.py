"""JSON-снимок ``me/statistics`` Garage61 как дополнение к iRacing-профилю.

Снимок хранится одним JSON в ``garage61_profile`` (синглтон ``id=1``), как и
``member_profile.snapshot`` для iRacing: набор полей статистики будет расти, и
гонять миграцию схемы под каждое — та же боль, из-за которой метрики в длинном
формате. Фронт читает снимок через секцию ``/api/profile.garage61``.

Мягкая деградация: нет Pro / нет сети / SDK бросает — ``fetch_profile`` отдаёт
пустой dict и не бросает, как весь онлайн-слой без учётки.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, timezone

log = logging.getLogger(__name__)


def fetch_profile(client: object) -> dict:
    """``me/statistics`` одним снимком (только iRacing-платформа).

    Возвращает dict-снимок ``{"drivingStatistics": [...], "fetched_at": <iso>}``;
    при ошибке/отсутствии Pro — пустой dict ``{}``. Фильтр по платформе iRacing:
    SDK не даёт фильтр по ``platform``, поэтому фильтруем на стороне клиента
    (поле ``platform`` в каждой записи). Записи без ``platform`` трактуем как
    iRacing (исторически был один источник) — иначе пара старых записей без поля
    стирает весь снимок.
    """
    try:
        rows = client.me_statistics()
    except Exception as exc:  # noqa: BLE001 — сеть/Pro/SDK: мягкая деградация
        log.warning("garage61: me_statistics() упал: %s", exc)
        return {}
    if not rows:
        return {}
    iracing = [r for r in rows if r.get("platform") in (None, "iracing", 1)]
    return {
        "drivingStatistics": iracing or rows,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def store(conn: sqlite3.Connection, snapshot: dict) -> bool:
    """Сохранить снимок в ``garage61_profile`` (синглтон ``id=1``, INSERT OR REPLACE).

    ``True`` даже для пустого снимка: «свежего ничего нет» — это тоже состояние,
    которое стоит зафиксировать (иначе ``fetched_at`` висит с прошлой недели).
    Возвращает ``False`` только если ничего не передали — тогда и писать нечего.
    """
    if not snapshot:
        return False
    conn.execute(
        "INSERT OR REPLACE INTO garage61_profile (id, snapshot, fetched_at)"
        " VALUES (1, ?, ?)",
        (
            json.dumps(snapshot, ensure_ascii=False),
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    return True
