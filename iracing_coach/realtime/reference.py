"""Эталонный круг как данные для live-дельты.

Кривая эталона — две колонки из Parquet: `dist_pct` (сетка по дистанции) и `t`
(время от линии). Плюс длительность самого круга: на ней строится прогноз
«выйдет 1:32.4». Ничего пересчитывать не нужно — `ingest.analyse` уже выбрал
эталон на связку трасса+машина и положил его в `refs`.

`realtime/` не импортирует `db.py`: соединение приходит снаружи, как у
`TextChannel`. Дальше только сырой SQL и чтение Parquet.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import numpy as np

from ..traces import read_trace
from .source import Identity

log = logging.getLogger(__name__)


@dataclass(frozen=True, eq=False)
class Reference:
    """Кривая эталона и его время круга.

    `eq=False`: сгенерированный `__eq__` сравнил бы поля `np.ndarray` через
    `==`, а тот на массиве возвращает массив, а не bool — `ValueError:
    ambiguous truth value`. Заодно и `__hash__`, который `frozen=True` иначе
    вывел бы из полей, упал бы `TypeError` (массивы нехэшируемы). Сейчас
    `Reference` никто не сравнивает и не хеширует, но лучше явно запретить оба,
    чем оставить сгенерированные методы, которые падают при первой попытке.
    """

    dist_pct: np.ndarray
    t: np.ndarray
    lap_time_s: float


@runtime_checkable
class ReferenceProvider(Protocol):
    def load(self, identity: Identity) -> Reference | None: ...


class NullReferences:
    """Эталона нет и не будет: движок без базы (CLI-реплей) и тесты."""

    def load(self, identity: Identity) -> Reference | None:  # noqa: D401 — намеренно пусто
        return None


def build_reference(dist_pct: np.ndarray, t: np.ndarray, lap_time_s: float) -> Reference:
    """Собрать кривую, замкнув её точкой `(1.0, lap_time_s)`.

    Сетка `resample_lap` — `linspace(0, 1, 1000, endpoint=False)`, то есть
    последняя точка 0.999. Без замыкания `np.interp` зажала бы последний 0.1%
    круга к константе — ровно там, где пилот смотрит на дельту перед линией.
    """
    return Reference(
        dist_pct=np.append(np.asarray(dist_pct, dtype=np.float64), 1.0),
        t=np.append(np.asarray(t, dtype=np.float64), float(lap_time_s)),
        lap_time_s=float(lap_time_s),
    )


#: `laps.duration_s`, а не `lap_time`: это точная длительность от линии до линии,
#: посчитанная `resample_lap` в той же системе отсчёта, что и колонка `t`.
#: Смешивать их нельзя — прогноз круга получил бы постоянный сдвиг.
_SQL = (
    "SELECT r.trace_path AS trace_path, l.duration_s AS duration_s"
    " FROM refs r"
    " JOIN tracks t ON t.id = r.track_id"
    " JOIN cars c ON c.id = r.car_id"
    " JOIN laps l ON l.id = r.lap_id"
    " WHERE t.ir_name = ? AND c.ir_path = ? AND r.kind = 'best'"
)


class SqliteReferences:
    """Эталон из базы по связке трасса+машина.

    Соединение — собственное, не общее с `TextChannel`: то пишется из воркера
    LLM, и одно sqlite-соединение, используемое из двух потоков одновременно,
    рано или поздно даёт сбой. `load` зовётся только из цикла чтения движка,
    поэтому своего замка здесь не нужно.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def load(self, identity: Identity) -> Reference | None:
        try:
            row = self._conn.execute(
                _SQL, (identity.track_name, identity.car_path)
            ).fetchone()
        except sqlite3.Error:
            log.exception("эталон не запросить (база недоступна)")
            return None
        if row is None or not row["trace_path"]:
            return None
        try:
            trace = read_trace(row["trace_path"])
            return build_reference(trace["dist_pct"], trace["t"], float(row["duration_s"]))
        except Exception:  # noqa: BLE001 — трассировки нет или она битая
            log.exception("эталон не читается: %s", row["trace_path"])
            return None
