"""Сводка профиля пилота из накопленной базы.

Всё здесь выводится из реальных данных: идентичность — из последней сессии,
фавориты и лучшие круги — из `laps`/`sessions`. Скилл-оси считаются только те,
что честно выводятся из офлайн-телеметрии: Racecraft и Qualifying требуют данных
по соперникам, которых в .ibt нет, поэтому их здесь нет.

Скилл-оценки — эвристические композиты по собственной телеметрии пилота,
нормированные к 0–100, а не рейтинги iRacing. Формулы простые и намеренно
прозрачные; ось, под которую нет данных, просто не появляется.
"""

from __future__ import annotations

import json
import sqlite3
import statistics
from datetime import datetime

from .metrics import tyre_metrics
from .traces import read_trace

#: Сколько недавних чистых кругов читать для оси работы с шинами.
_TYRE_SAMPLE = 20


def _clamp(value: float) -> float:
    return max(0.0, min(100.0, value))


def format_lap_time(seconds: float | None) -> str:
    """Секунды -> «M:SS.mmm». Ноль/None -> прочерк."""
    if not seconds or seconds <= 0:
        return "—"
    minutes = int(seconds // 60)
    return f"{minutes}:{seconds - minutes * 60:06.3f}"


def format_date(iso: str) -> str:
    """ISO-дата старта -> «12 Jun 26». Пусто/битьё -> пусто."""
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso).strftime("%d %b %y")
    except ValueError:
        return ""


# -- идентичность ------------------------------------------------------------


def driver_identity(conn: sqlite3.Connection) -> dict:
    """Идентичность из самой свежей сессии, где она вообще есть."""
    row = conn.execute(
        "SELECT driver_name, driver_custid, irating, license FROM sessions"
        " WHERE driver_name != '' OR irating > 0 OR driver_custid > 0"
        " ORDER BY started_at DESC, id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        return {"name": "", "custid": 0, "irating": 0, "license": ""}
    return {
        "name": row["driver_name"],
        "custid": row["driver_custid"],
        "irating": row["irating"],
        "license": row["license"],
    }


# -- фавориты ----------------------------------------------------------------


def favorites(conn: sqlite3.Connection) -> dict:
    """Самая наезженная трасса и машина по числу кругов."""
    total = conn.execute("SELECT COUNT(*) AS n FROM laps").fetchone()["n"] or 0

    track_row = conn.execute(
        "SELECT t.id, t.display_name AS name, COUNT(l.id) AS laps"
        " FROM laps l JOIN sessions s ON s.id = l.session_id"
        " JOIN tracks t ON t.id = s.track_id"
        " GROUP BY t.id ORDER BY laps DESC, t.display_name LIMIT 1"
    ).fetchone()
    fav_track = None
    if track_row:
        races = conn.execute(
            "SELECT COUNT(*) AS n FROM sessions"
            " WHERE track_id = ? AND session_type LIKE 'Race%'",
            (track_row["id"],),
        ).fetchone()["n"]
        fav_track = {"name": track_row["name"], "laps": track_row["laps"], "races": races}

    car_row = conn.execute(
        "SELECT c.id, c.screen_name AS name, COUNT(l.id) AS laps"
        " FROM laps l JOIN sessions s ON s.id = l.session_id"
        " JOIN cars c ON c.id = s.car_id"
        " GROUP BY c.id ORDER BY laps DESC, c.screen_name LIMIT 1"
    ).fetchone()
    fav_car = None
    if car_row:
        fav_car = {
            "name": car_row["name"],
            "laps": car_row["laps"],
            "stint_pct": round(car_row["laps"] / total * 100) if total else 0,
        }

    return {"track": fav_track, "car": fav_car}


# -- лучшие круги ------------------------------------------------------------


def best_laps(conn: sqlite3.Connection, limit: int = 8) -> list[dict]:
    """Личный рекорд на каждой связке трасса+машина, лучшие сверху.

    Круги отсортированы по времени, поэтому первое вхождение каждой связки — её
    рекорд; заодно получаем сессию и её дату.
    """
    rows = conn.execute(
        "SELECT l.lap_time, l.id AS lap_id, s.id AS session_id, s.started_at,"
        " s.track_id, s.car_id, t.display_name AS track, c.screen_name AS car"
        " FROM laps l JOIN sessions s ON s.id = l.session_id"
        " JOIN tracks t ON t.id = s.track_id JOIN cars c ON c.id = s.car_id"
        " WHERE l.is_clean = 1 ORDER BY l.lap_time"
    ).fetchall()

    seen: set[tuple[int, int]] = set()
    out: list[dict] = []
    for row in rows:
        key = (row["track_id"], row["car_id"])
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "rank": len(out) + 1,
            "track": row["track"],
            "car": row["car"],
            "time_s": round(row["lap_time"], 3),
            "time": format_lap_time(row["lap_time"]),
            "date": format_date(row["started_at"]),
            "session_id": row["session_id"],
            "lap_id": row["lap_id"],
        })
        if len(out) >= limit:
            break
    return out


# -- скилл-оси (только измеримые) --------------------------------------------


def _consistency_score(conn: sqlite3.Connection) -> float | None:
    """Разброс времени по чистым кругам внутри связки, усреднённый по связкам."""
    rows = conn.execute(
        "SELECT s.track_id, s.car_id, l.lap_time FROM laps l"
        " JOIN sessions s ON s.id = l.session_id WHERE l.is_clean = 1"
    ).fetchall()
    groups: dict[tuple[int, int], list[float]] = {}
    for row in rows:
        groups.setdefault((row["track_id"], row["car_id"]), []).append(row["lap_time"])
    cvs = [
        statistics.pstdev(times) / statistics.fmean(times)
        for times in groups.values()
        if len(times) >= 3 and statistics.fmean(times) > 0
    ]
    if not cvs:
        return None
    # CV 0.5% -> ~92, 1% -> ~85, 2% -> ~70.
    return _clamp(100 - statistics.fmean(cvs) * 100 * 15)


def _braking_score(conn: sqlite3.Connection) -> float | None:
    """Средняя доводка тормоза в поворот — сигнал техники торможения."""
    row = conn.execute(
        "SELECT AVG(value) AS v, COUNT(*) AS n FROM turn_metrics WHERE key = 'trail_brake_index'"
    ).fetchone()
    if not row["n"]:
        return None
    return _clamp(40 + 60 * row["v"])


def _cornering_score(conn: sqlite3.Connection) -> float | None:
    """Согласованность скорости в апексе по каждому повороту."""
    rows = conn.execute(
        "SELECT turn_id, value FROM turn_metrics WHERE key = 'apex_speed_kph'"
    ).fetchall()
    groups: dict[int, list[float]] = {}
    for row in rows:
        groups.setdefault(row["turn_id"], []).append(row["value"])
    cvs = [
        statistics.pstdev(vals) / statistics.fmean(vals)
        for vals in groups.values()
        if len(vals) >= 3 and statistics.fmean(vals) > 0
    ]
    if not cvs:
        return None
    return _clamp(100 - statistics.fmean(cvs) * 100 * 12)


def _tyre_score(conn: sqlite3.Connection) -> float | None:
    """По выборке недавних чистых кругов: чем ровнее температура по ширине
    протектора, тем аккуратнее работа с шинами. Нет каналов шин (сессии до
    reparse) — оси просто нет."""
    rows = conn.execute(
        "SELECT l.trace_path FROM laps l JOIN sessions s ON s.id = l.session_id"
        " WHERE l.is_clean = 1 ORDER BY s.started_at DESC, l.id DESC LIMIT ?",
        (_TYRE_SAMPLE,),
    ).fetchall()
    spreads: list[float] = []
    for row in rows:
        metrics = tyre_metrics(read_trace(row["trace_path"]))
        corner_spreads = [abs(v) for k, v in metrics.items() if k.endswith(".temp_spread")]
        if corner_spreads:
            spreads.append(statistics.fmean(corner_spreads))
    if not spreads:
        return None
    # Перекос 3°C -> ~85, 8°C -> ~60, 15°C -> ~25.
    return _clamp(100 - statistics.fmean(spreads) * 5)


def skills(conn: sqlite3.Connection) -> list[dict]:
    """Измеримые скилл-оси. Ось без данных не появляется."""
    axes = [
        ("Consistency", _consistency_score(conn)),
        ("Braking", _braking_score(conn)),
        ("Cornering", _cornering_score(conn)),
        ("Tyre Mgmt", _tyre_score(conn)),
    ]
    return [{"name": name, "value": round(value)} for name, value in axes if value is not None]


# -- онлайн-карьера ----------------------------------------------------------


def career_snapshot(conn: sqlite3.Connection) -> dict | None:
    """Онлайн-снимок карьеры из member_profile (самый свежий). None — нет данных.

    Слияние офлайн+онлайн — на бэкенде: страница получает единый объект.
    """
    row = conn.execute(
        "SELECT snapshot FROM member_profile ORDER BY fetched_at DESC LIMIT 1"
    ).fetchone()
    if row is None or not row["snapshot"]:
        return None
    try:
        return json.loads(row["snapshot"])
    except (json.JSONDecodeError, TypeError):
        return None


def garage61_section(conn: sqlite3.Connection) -> dict | None:
    """Снимок статистики Garage61 из ``garage61_profile`` (синглтон id=1).

    ``None`` — снимка нет (sync не запускали или Garage61 недоступен). Снимок
    может быть пустым объектом после мягкой деградации ``fetch_profile``: тогда
    вернётся dict, и фронт сам решит, показывать его или нет. Битый JSON (между
    sync'ом и чтением файл подправили) — тоже None: лучше молчать, чем уронить
    весь профиль.
    """
    row = conn.execute(
        "SELECT snapshot FROM garage61_profile WHERE id = 1"
    ).fetchone()
    if row is None or not row["snapshot"]:
        return None
    try:
        return json.loads(row["snapshot"])
    except (json.JSONDecodeError, TypeError):
        return None


def build(conn: sqlite3.Connection) -> dict:
    """Полный профиль для страницы: офлайн-скиллы плюс онлайн-карьера, если есть."""
    return {
        "driver": driver_identity(conn),
        "favorites": favorites(conn),
        "skills": skills(conn),
        "best_laps": best_laps(conn),
        "career": career_snapshot(conn),
        "garage61": garage61_section(conn),
    }
