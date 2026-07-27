"""Единственный источник чисел для ИИ-слоя.

И `dossier.py`, и `tools.py` берут значения только отсюда — это Инвариант 2 из
спеки. Причина не в стиле: два независимых пути к одним данным неизбежно
разъезжаются, и модель начинает уверенно спорить сама с собой («в сводке 88 °C,
инструмент вернул 91 °C»), что снаружи выглядит как галлюцинация. Поэтому все
агрегаты считаются здесь один раз и кэшируются, а досье и инструменты читают
готовое.

`facts.py` — единственный модуль ИИ-слоя, которому позволено трогать SQLite и
Parquet напрямую.
"""

from __future__ import annotations

import json
import math
import sqlite3
import statistics
from functools import cached_property

import numpy as np

from ..metrics import balance_metrics, chassis_metrics, per_turn_delta, tyre_metrics, turn_metrics
from ..traces import read_trace
from ..turns import Turn

#: Нома́л поправки на топливо: насколько круг быстрее на литр меньшего запаса.
#: Точный коэффициент зависит от машины и в .ibt его нет — это оценка, чтобы
#: отделить деградацию машины от разлёта запаса топлива, а не физрасчёт.
FUEL_S_PER_L = 0.03

#: Сколько точек отдаёт инструмент trace: сырые 1000 съедают контекст модели.
TRACE_SAMPLES = 50

#: Нормировки для сопоставления условий community-сетапов (см.
#: ``conditions_distance``): температуры в °C делим на 50 (типичный диапазон
#: трассы 0–50 °C), влажность — на 100 (доля 0–1 или проценты).
_TEMP_SCALE = 50.0
_WETNESS_SCALE = 100.0


class FactsError(RuntimeError):
    """Сессии нет или в ней нет данных, на которых можно строить разбор."""


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(float(value), digits)


def _mean_over_laps(dicts: list[dict[str, float]]) -> dict[str, float]:
    """Среднее по кругам для каждой метрики, по тем кругам, где она есть."""
    keys = {key for d in dicts for key in d}
    out: dict[str, float] = {}
    for key in keys:
        values = [d[key] for d in dicts if key in d]
        if values:
            out[key] = float(np.mean(values))
    return out


def _extract_session_conditions(ctx: dict) -> dict[str, float | None]:
    """Условия сессии из ``context()`` для сопоставления с community-сетапами.

    Берёт ``track_temp_c``/``air_temp_c`` (если есть) и ``track_wetness``
    (если есть). Поля без данных — ``None``, и ``conditions_distance`` по ним
    просто не учитывается. Имена ключей — те же, что в условиях круга-источника
    community-сетапа (см. ``garage61._common.conditions_from_lap``), за вычетом
    ``fuel_level``: топливо круга-источника к условиям не относится, оно на
    скорость влияет, но не на сетап (ставят под погоду, а не под бак).
    """
    return {
        "track_temp": ctx.get("track_temp_c"),
        "air_temp": ctx.get("air_temp_c"),
        "track_wetness": ctx.get("track_wetness"),
    }


def conditions_distance(session: dict, ref: dict) -> float | None:
    """Евклидово расстояние между условиями сессии и сетапа-кандидата.

    Нормировка перед расчётом: температура трассы/воздуха — на ``_TEMP_SCALE``
    (°C), влажность — на ``_WETNESS_SCALE``. Если ни одного общего поля нет —
    ``None`` (сравнивать не с чем); если есть хотя бы одно — расстояние считается
    по доступным осям (пропуски в одном из двух не мешают).

    Возвращает нормированное расстояние (безразмерное, ~0.0–1.5 на типичных
    данных) — меньшее значит ближе. ``None`` — общих осей нет совсем.
    """
    diffs_sq: list[float] = []
    for key, scale in (
        ("track_temp", _TEMP_SCALE),
        ("air_temp", _TEMP_SCALE),
        ("track_wetness", _WETNESS_SCALE),
    ):
        a = session.get(key)
        b = ref.get(key)
        if a is None or b is None:
            continue
        try:
            d = (float(a) - float(b)) / scale
        except (TypeError, ValueError):
            continue
        diffs_sq.append(d * d)
    if not diffs_sq:
        return None
    return math.sqrt(sum(diffs_sq))


class SessionFacts:
    """Факты одной сессии: контекст, сетап, круги, шины, шасси, баланс.

    Привязана к сессии, а не к кругу: сетап на сессии один, а деградация шин
    видна только на дистанции нескольких кругов.
    """

    def __init__(self, conn: sqlite3.Connection, session_id: int) -> None:
        self._conn = conn
        self.session_id = session_id
        row = conn.execute(
            "SELECT s.id, s.session_type, s.track_id, s.car_id,"
            " t.display_name AS track, t.length_m, t.num_turns,"
            " c.screen_name AS car"
            " FROM sessions s JOIN tracks t ON t.id = s.track_id"
            " JOIN cars c ON c.id = s.car_id WHERE s.id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            raise FactsError(f"сессия {session_id} не найдена")
        self._meta = row
        self.track_id = int(row["track_id"])
        self.car_id = int(row["car_id"])
        self.length_m = float(row["length_m"])

    # -- загрузка кругов ----------------------------------------------------

    @cached_property
    def _clean(self) -> list[sqlite3.Row]:
        rows = self._conn.execute(
            "SELECT id, lap_no, lap_time, duration_s, fuel_used, trace_path"
            " FROM laps WHERE session_id = ? AND is_clean = 1 ORDER BY lap_no",
            (self.session_id,),
        ).fetchall()
        if not rows:
            raise FactsError(
                f"в сессии {self.session_id} нет чистых кругов — разбирать нечего"
            )
        return rows

    @cached_property
    def _clean_traces(self) -> list[dict[str, np.ndarray]]:
        return [read_trace(row["trace_path"]) for row in self._clean]

    def _lap_row(self, lap_no: int) -> sqlite3.Row:
        row = self._conn.execute(
            "SELECT id, lap_no, lap_time, duration_s, is_clean, trace_path"
            " FROM laps WHERE session_id = ? AND lap_no = ?",
            (self.session_id, lap_no),
        ).fetchone()
        if row is None:
            raise FactsError(f"круга {lap_no} нет в сессии {self.session_id}")
        return row

    @cached_property
    def _turns(self) -> list[Turn]:
        return [
            Turn(r["turn_no"], r["start_pct"], r["apex_pct"], r["end_pct"],
                 r["direction"], r["radius_m"])
            for r in self._conn.execute(
                "SELECT * FROM turns WHERE track_id = ? AND car_id = ? ORDER BY turn_no",
                (self.track_id, self.car_id),
            )
        ]

    # -- контекст и сетап ---------------------------------------------------

    def _env(self, channel: str) -> float | None:
        """Условие заезда по трассировке лучшего круга (медиана за круг)."""
        trace = self._clean_traces[self._best_index]
        values = trace.get(channel)
        return None if values is None else float(np.median(values))

    def context(self) -> dict:
        return {
            "track": self._meta["track"],
            "car": self._meta["car"],
            "session_type": self._meta["session_type"] or "unknown",
            "clean_laps": len(self._clean),
            "air_temp_c": _round(self._env("AirTemp")),
            "track_temp_c": _round(self._env("TrackTemp")),
            "track_wetness": _round(self._env("TrackWetness")),
        }

    def setup(self) -> list[dict]:
        return [
            {"path": r["path"], "raw": r["raw"], "value": r["value"], "unit": r["unit"]}
            for r in self._conn.execute(
                "SELECT path, raw, value, unit FROM setups WHERE session_id = ? ORDER BY path",
                (self.session_id,),
            )
        ]

    # -- круги --------------------------------------------------------------

    @cached_property
    def _best_index(self) -> int:
        durations = [row["duration_s"] for row in self._clean]
        return int(min(range(len(durations)), key=durations.__getitem__))

    def lap_summary(self) -> dict:
        """Лучший, медиана, разброс и ход времени с поправкой на топливо.

        Поправка нормализует круги к самому лёгкому по запасу топлива: так
        деградация машины (растёт время при равном топливе) отделяется от эффекта
        выгорающего бака. Коэффициент — номинал, не точный расчёт.
        """
        rows = self._clean
        times = [float(r["lap_time"]) for r in rows]
        fuel_start = [float(t.get("FuelLevel", np.array([0.0]))[0]) for t in self._clean_traces]
        lightest = min(fuel_start) if fuel_start else 0.0

        laps = []
        for row, lap_time, fuel in zip(rows, times, fuel_start):
            corrected = lap_time - FUEL_S_PER_L * (fuel - lightest)
            laps.append({
                "lap_no": int(row["lap_no"]),
                "lap_time": _round(lap_time, 3),
                "fuel_start_l": _round(fuel, 1),
                "fuel_corrected_time": _round(corrected, 3),
            })

        return {
            "best_time": _round(min(times), 3),
            "median_time": _round(statistics.median(times), 3),
            "spread_s": _round(max(times) - min(times), 3),
            "laps": laps,
        }

    # -- агрегаты машины ----------------------------------------------------

    @cached_property
    def _tyres(self) -> dict[str, float]:
        return _mean_over_laps([tyre_metrics(t) for t in self._clean_traces])

    @cached_property
    def _chassis(self) -> dict[str, float]:
        return _mean_over_laps([
            chassis_metrics(t, float(r["duration_s"]))
            for t, r in zip(self._clean_traces, self._clean)
        ])

    @cached_property
    def _balance(self) -> dict[str, float]:
        return _mean_over_laps([
            balance_metrics(t, float(r["duration_s"]))
            for t, r in zip(self._clean_traces, self._clean)
        ])

    @staticmethod
    def _group_by_corner(flat: dict[str, float], head: str) -> dict[str, dict[str, float]]:
        """`{'tyre.LF.temp_spread': 3.1}` -> `{'LF': {'temp_spread': 3.1}}`."""
        grouped: dict[str, dict[str, float]] = {}
        for key, value in flat.items():
            parts = key.split(".")
            if len(parts) == 3 and parts[0] == head:
                grouped.setdefault(parts[1], {})[parts[2]] = _round(value)
        return grouped

    def tyres(self) -> dict[str, dict[str, float]]:
        return self._group_by_corner(self._tyres, "tyre")

    def dampers(self) -> dict[str, dict[str, float]]:
        grouped = self._group_by_corner(self._chassis, "damper")
        for corner, chassis in self._group_by_corner(self._chassis, "chassis").items():
            grouped.setdefault(corner, {}).update(chassis)
        return grouped

    def balance(self) -> dict[str, float]:
        return {key: _round(value) for key, value in self._balance.items()}

    def notes(self) -> list[dict]:
        return [
            {"turn_no": r["turn_no"], "note": r["note"]}
            for r in self._conn.execute(
                "SELECT tu.turn_no, n.note FROM turn_notes n"
                " JOIN turns tu ON tu.id = n.turn_id"
                " WHERE tu.track_id = ? AND tu.car_id = ? ORDER BY tu.turn_no, n.id",
                (self.track_id, self.car_id),
            )
        ]

    # -- инструменты (по требованию) ----------------------------------------

    def lap_list(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT lap_no, lap_time, duration_s, is_clean, is_out_lap, is_in_lap"
            " FROM laps WHERE session_id = ? ORDER BY lap_no",
            (self.session_id,),
        ).fetchall()
        return [
            {
                "lap_no": r["lap_no"], "lap_time": _round(r["lap_time"], 3),
                "clean": bool(r["is_clean"]),
                "out_lap": bool(r["is_out_lap"]), "in_lap": bool(r["is_in_lap"]),
            }
            for r in rows
        ]

    def turn_table(self, lap_no: int) -> list[dict]:
        row = self._lap_row(lap_no)
        trace = read_trace(row["trace_path"])
        duration = float(row["duration_s"])
        table = []
        for turn in self._turns:
            metrics = turn_metrics(trace, turn, duration, self.length_m)
            table.append({
                "turn_no": turn.number,
                "direction": turn.direction,
                **{key: _round(value, 3) for key, value in metrics.items()},
            })
        return table

    def tyre_detail(self, corner: str) -> dict:
        corner = corner.upper()
        detail = self.tyres().get(corner)
        if detail is None:
            raise FactsError(f"нет данных по углу {corner}")
        return detail

    def damper_detail(self, corner: str) -> dict:
        corner = corner.upper()
        detail = self.dampers().get(corner)
        if detail is None:
            raise FactsError(f"нет данных по углу {corner}")
        return detail

    def trace(
        self, lap_no: int, channels: list[str], from_pct: float = 0.0, to_pct: float = 1.0
    ) -> dict:
        """Прореженная выборка каналов на участке круга плюс экстремумы.

        Отдаёт порядка `TRACE_SAMPLES` точек, а не сырые 1000: один вызов на
        полной сетке съедает контекст, и модель слепнет ровно там, где полезла
        разбираться.
        """
        row = self._lap_row(lap_no)
        trace = read_trace(row["trace_path"])
        dist = trace["dist_pct"]
        lo, hi = max(0.0, from_pct), min(1.0, to_pct)
        mask = (dist >= lo) & (dist <= hi)
        idx = np.flatnonzero(mask)
        if idx.size == 0:
            raise FactsError(f"на участке {lo}–{hi} нет точек")

        pick = np.linspace(idx[0], idx[-1], min(TRACE_SAMPLES, idx.size)).round().astype(int)
        out: dict[str, object] = {"dist_pct": [_round(float(dist[i]), 4) for i in pick]}
        for name in channels:
            values = trace.get(name)
            if values is None:
                continue
            window = values[idx]
            out[name] = {
                "samples": [_round(float(values[i]), 3) for i in pick],
                "min": _round(float(window.min()), 3),
                "max": _round(float(window.max()), 3),
            }
        return out

    def compare_laps(self, lap_a: int, lap_b: int) -> dict:
        a, b = self._lap_row(lap_a), self._lap_row(lap_b)
        trace_a, trace_b = read_trace(a["trace_path"]), read_trace(b["trace_path"])
        deltas = per_turn_delta(
            trace_a, trace_b, self._turns, float(a["duration_s"]), float(b["duration_s"])
        )
        return {
            "lap_a": lap_a, "lap_b": lap_b,
            "total_delta_s": _round(float(a["duration_s"]) - float(b["duration_s"]), 3),
            "per_turn": [
                {"turn_no": n, "delta_s": _round(v, 3)} for n, v in sorted(deltas.items())
            ],
        }

    def setup_diff(self, other_session_id: int | None = None) -> dict:
        """Разница сетапа с другой сессией на той же связке трасса+машина.

        По умолчанию — с предыдущей сессией той же связки: собственная история
        пилота ценнее общих советов («поднял заднее давление на 10 кПа — вот что
        это дало»).
        """
        if other_session_id is None:
            prev = self._conn.execute(
                "SELECT id FROM sessions WHERE track_id = ? AND car_id = ? AND id < ?"
                " ORDER BY id DESC LIMIT 1",
                (self.track_id, self.car_id, self.session_id),
            ).fetchone()
            if prev is None:
                return {"other_session_id": None, "changes": []}
            other_session_id = int(prev["id"])

        mine = {r["path"]: r for r in self._conn.execute(
            "SELECT path, raw, value FROM setups WHERE session_id = ?", (self.session_id,))}
        theirs = {r["path"]: r for r in self._conn.execute(
            "SELECT path, raw, value FROM setups WHERE session_id = ?", (other_session_id,))}

        changes = []
        for path in sorted(set(mine) | set(theirs)):
            here, there = mine.get(path), theirs.get(path)
            here_raw = here["raw"] if here else None
            there_raw = there["raw"] if there else None
            if here_raw == there_raw:
                continue
            delta = None
            if here and there and here["value"] is not None and there["value"] is not None:
                delta = _round(here["value"] - there["value"], 3)
            changes.append({"path": path, "this": here_raw, "other": there_raw, "delta": delta})
        return {"other_session_id": other_session_id, "changes": changes}

    def community_setup_references(self) -> list[dict]:
        """Все community-сетапы связки с условиями и lap_time, ранжированные по
        близости условий к текущей сессии.

        Текущие условия — из ``context()`` (``track_temp_c``, ``track_wetness``,
        ``air_temp_c`` если есть). Возвращает список
        ``[{'driver_name', 'lap_time', 'setup', 'conditions', 'distance'}]``
        отсортированный по возрастанию ``distance``; ``distance=None`` (общих
        осей условий нет) — в конце списка, порядок среди них — по возрастанию
        lap_time (быстрее выше). Пустой список — нет community-сетапов.

        Поля ``setup``/``conditions`` — распарсенный JSON из ``community_setups``
        (сетап — плоский dict по path, условия — dict температура/влага/топливо,
        см. ``garage61._common.conditions_from_lap``). Битый JSON в БД — это
        данные, которые записали мы же, поэтому толерантно трактуем как пустые:
        одна битая строка не роняет весь список.
        """
        rows = self._conn.execute(
            "SELECT driver_name, lap_time, setup_json, conditions"
            " FROM community_setups WHERE track_id = ? AND car_id = ?",
            (self.track_id, self.car_id),
        ).fetchall()
        if not rows:
            return []
        ctx = self.context()
        session_conds = _extract_session_conditions(ctx)
        result: list[dict] = []
        for r in rows:
            try:
                setup = json.loads(r["setup_json"] or "{}")
                conds = json.loads(r["conditions"] or "{}")
            except (json.JSONDecodeError, TypeError):
                setup, conds = {}, {}
            distance = conditions_distance(session_conds, conds)
            try:
                lap_time = float(r["lap_time"])
            except (TypeError, ValueError):
                lap_time = 0.0
            result.append({
                "driver_name": r["driver_name"],
                "lap_time": _round(lap_time, 3),
                "setup": setup,
                "conditions": conds,
                "distance": _round(distance, 3) if distance is not None else None,
            })
        # Сортировка: с известным distance — по нему (меньше = ближе к текущей
        # сессии); без distance (общих осей нет) — в конце, по lap_time.
        result.sort(
            key=lambda x: (
                x["distance"] is None,
                x["distance"] if x["distance"] is not None else x["lap_time"] or 0.0,
            )
        )
        return result

    def past_engineer_summaries(self) -> list[dict]:
        """Разборы прошлых сессий той же машины и трассы."""
        rows = self._conn.execute(
            "SELECT s.id AS session_id, s.started_at, s.session_type, t.id AS thread_id"
            " FROM sessions s"
            " JOIN ai_threads t ON t.session_id = s.id"
            " WHERE s.track_id = ? AND s.car_id = ? AND s.id != ?"
            " ORDER BY s.started_at DESC, t.id DESC LIMIT 5",
            (self.track_id, self.car_id, self.session_id),
        ).fetchall()

        summaries = []
        for r in rows:
            msg = self._conn.execute(
                "SELECT content FROM ai_messages WHERE thread_id = ? AND role = 'assistant'"
                " AND content != '' ORDER BY id DESC LIMIT 1",
                (r["thread_id"],),
            ).fetchone()
            if msg and msg["content"].strip():
                text = msg["content"].strip()
                snippet = text[:300] + "…" if len(text) > 300 else text
                summaries.append({
                    "session_id": r["session_id"],
                    "started_at": r["started_at"],
                    "session_type": r["session_type"],
                    "summary": snippet,
                })
        return summaries

