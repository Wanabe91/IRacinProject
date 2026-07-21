"""Чтение и запись трассировок кругов в Parquet.

Приведённый к сетке круг — это два десятка колонок по 1000 float32, около 78 КБ.
Колоночный формат здесь уместнее строк в SQLite: круг всегда читается целиком,
а сравнение кругов — это операция над колонками.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

DEFAULT_TRACE_DIR = Path("data/laps")


def trace_path(session_id: int, lap_no: int, root: str | Path = DEFAULT_TRACE_DIR) -> Path:
    return Path(root) / str(session_id) / f"{lap_no:03d}.parquet"


def write_trace(path: str | Path, trace: dict[str, np.ndarray]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table({name: np.asarray(values) for name, values in trace.items()})
    pq.write_table(table, path, compression="zstd")
    return path


def read_trace(path: str | Path) -> dict[str, np.ndarray]:
    table = pq.read_table(path)
    return {name: table.column(name).to_numpy() for name in table.column_names}
