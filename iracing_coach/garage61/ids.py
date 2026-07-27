"""Мост iRacing ID ↔ Garage61 ID для связки трасса+машина.

`garage61api` принимает в ``laps(cars=…, tracks=…)`` именно Garage61-ID, а
локальная база знает только ``ir_car_id``/``ir_track_id`` (как и каталоги
``webdata``). Мост — это статический бандл ``ids.json`` из SDK: в нём для каждой
трассы/машины iRacing указан её Garage61-ID. Бандл лежит рядом с модулем и
читается через ``importlib.resources`` (как ``catalog_seed.json`` в
``webdata.match``) — без сети.

Если ``ir_*_id == 0`` (нет живого ``sync`` либо трасса/машина не сопоставилась с
каталогом iRacing), мост по файлу ответа не даст, и тогда включается name-match
fallback через живого клиента Garage61 (``client.cars()``/``client.tracks()``):
имя локальной машины/трассы нормализуется (как ``match.normalize_path``) и ищется
в имени из каталога Garage61. Сетевая ошибка — мягкая деградация: ``(None, None)``
и фича спит, как и весь онлайн-слой без учётки/сети.
"""

from __future__ import annotations

import json
import sqlite3
from importlib.resources import files
from typing import Any

from ..webdata.match import normalize_path

_IDS_RESOURCE = "ids.json"


def _load_ids() -> dict[str, list[Any]]:
    """Читать bundled ``ids.json``. Отсутствие/битый файл — не ошибка, а пустой мост.

    Бандл лежит рядом с модулем (как ``catalog_seed.json`` рядом с ``match``),
    и читается через ``importlib.resources.files``: это работает и в
    установленном пакете (zipapp/колесо), где ``__file__`` ненадёжен.
    """
    try:
        text = files(__package__).joinpath(_IDS_RESOURCE).read_text(encoding="utf-8")
        data = json.loads(text)
    except (OSError, ValueError):
        return {"cars": [], "tracks": []}
    if not isinstance(data, dict):
        return {"cars": [], "tracks": []}
    cars = data.get("cars") if isinstance(data.get("cars"), list) else []
    tracks = data.get("tracks") if isinstance(data.get("tracks"), list) else []
    return {"cars": cars, "tracks": tracks}


def ir_to_g61(ir_id: int, kind: str) -> int | None:
    """iRacing-ID → Garage61-ID по бандлу. ``kind`` — ``"car"`` или ``"track"``.

    ``None``, если ID нет в бандле (трасса/машина вышла после сборки SDK) или
    ``ir_id`` нулевой/нечисловой. Бандл маленький, поэтому линейный поиск —
    часть секундного шага sync, и кэшировать индекс нет смысла.
    """
    if not ir_id:
        return None
    key = (kind + "s") if not kind.endswith("s") else kind
    if key not in ("cars", "tracks"):
        return None
    for row in _load_ids().get(key, []):
        if not isinstance(row, dict):
            continue
        try:
            if int(row.get("ir_id", -1)) == int(ir_id):
                g61 = row.get("g61_id")
                return int(g61) if g61 is not None else None
        except (TypeError, ValueError):
            continue
    return None


def g61_ids(
    conn: sqlite3.Connection, car_id: int, track_id: int
) -> tuple[int | None, int | None]:
    """Локальная связка → (g61_car_id, g61_track_id) через ``ir_*_id`` и бандл.

    ``None`` в любой позиции означает «моста нет»: ``ir_*_id == 0`` (связка с
    каталогом iRacing не проставлена) либо ID отсутствует в бандле. В этом случае
    вызывающий код может попробовать ``name_match`` через живого клиента.
    """
    car_row = conn.execute(
        "SELECT ir_car_id FROM cars WHERE id = ?", (car_id,)
    ).fetchone()
    track_row = conn.execute(
        "SELECT ir_track_id FROM tracks WHERE id = ?", (track_id,)
    ).fetchone()
    ir_car = int(car_row["ir_car_id"]) if car_row and car_row["ir_car_id"] else 0
    ir_track = int(track_row["ir_track_id"]) if track_row and track_row["ir_track_id"] else 0
    return ir_to_g61(ir_car, "car"), ir_to_g61(ir_track, "track")


def _match_by_name(rows: list[Any], names: tuple[str, ...]) -> int | None:
    """Найти в записях каталога Garage61 ту, чьё имя совпадает после нормализации.

    ``names`` — список кандидатов имени (например, ``screen_name`` и ``display_name``
    для машины): берём первый попавшийся, потому что Garage61 и iRacing называют
    трассы/машины похоже, но не идентично (``okayama full`` vs ``Okayama``).
    Возвращает ``g61_id`` (поле ``id`` записи) либо ``None``.
    """
    targets = {normalize_path(n) for n in names if n}
    for row in rows:
        if not isinstance(row, dict):
            continue
        for field in ("name", "display_name", "screen_name"):
            value = row.get(field)
            if value and normalize_path(str(value)) in targets:
                try:
                    return int(row.get("id"))
                except (TypeError, ValueError):
                    return None
    return None


def name_match(
    client: object,
    conn: sqlite3.Connection,
    car_id: int,
    track_id: int,
) -> tuple[int | None, int | None]:
    """Фолбэк по имени через живой каталог Garage61, когда ``ir_*_id == 0``.

    Использует ``client.cars()``/``client.tracks()`` (это сетевые вызовы к
    Garage61). Нормализация — общая с каталог-мостом iRacing
    (``match.normalize_path``): регистр и разделители путей не должны мешать
    совпадению ``Okayama`` ↔ ``okayama full``. Любая сетевая ошибка — мягкая
    деградация: ``(None, None)`` и фича спит.
    """
    car_row = conn.execute(
        "SELECT screen_name FROM cars WHERE id = ?", (car_id,)
    ).fetchone()
    track_row = conn.execute(
        "SELECT display_name, ir_name FROM tracks WHERE id = ?", (track_id,)
    ).fetchone()
    if not car_row or not track_row:
        return None, None
    car_name = str(car_row["screen_name"] or "")
    track_name = str(track_row["display_name"] or "")
    track_ir_name = str(track_row["ir_name"] or "")
    try:
        g61_car = _match_by_name(list(client.cars()), (car_name,))
        g61_track = _match_by_name(list(client.tracks()), (track_name, track_ir_name))
    except Exception:  # noqa: BLE001 — сеть/Pro/ошибка SDK: мост по имени молчит
        return None, None
    return g61_car, g61_track


def resolve(
    client: object,
    conn: sqlite3.Connection,
    car_id: int,
    track_id: int,
) -> tuple[int | None, int | None]:
    """Основной API моста: (g61_car_id, g61_track_id) под связку.

    Сначала ``g61_ids`` (по ``ir_*_id`` + бандл, без сети). Если хотя бы один
    ``None`` и ``ir_*_id == 0`` (мосту не из чего работать), добираем через
    ``name_match`` по живому каталогу Garage61. Если ``ir_*_id != 0``, но моста
    в бандле нет — name-match не запускаем: трасса/машина известна iRacing, но
    Garage61 её в бандле не имеет, и имя ничего нового не даст.
    """
    g61_car, g61_track = g61_ids(conn, car_id, track_id)
    car_row = conn.execute(
        "SELECT ir_car_id FROM cars WHERE id = ?", (car_id,)
    ).fetchone()
    track_row = conn.execute(
        "SELECT ir_track_id FROM tracks WHERE id = ?", (track_id,)
    ).fetchone()
    ir_car = int(car_row["ir_car_id"]) if car_row and car_row["ir_car_id"] else 0
    ir_track = int(track_row["ir_track_id"]) if track_row and track_row["ir_track_id"] else 0

    need_name = (g61_car is None and ir_car == 0) or (g61_track is None and ir_track == 0)
    if need_name:
        nm_car, nm_track = name_match(client, conn, car_id, track_id)
        return nm_car if g61_car is None and ir_car == 0 else g61_car, (
            nm_track if g61_track is None and ir_track == 0 else g61_track
        )
    return g61_car, g61_track
