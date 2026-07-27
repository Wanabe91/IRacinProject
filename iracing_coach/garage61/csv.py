"""Парсинг и ресемплинг CSV телеметрии круга из Garage61.

Garage61 отдаёт круг CSV-текстом (``client.lap_csv(lap_id)``). Точные имена
колонок и единицы публично не описаны (риск R3 плана), поэтому ``parse``
толерантен: нормализует заголовки (регистр/пробелы/подчёркивания) и сводит
известные алиасы к каноничным iRacing-именам, чтобы дальнейший ресемплинг и
метрики работали на тех же полях, что и локальная телеметрия.

``resample`` — зеркало ``laps.resample_lap``, но без Lap-объекта и контекста
соседних кругов: CSV уже обрезан до одного круга от линии до линии, поэтому
края подмешивать не нужно. Нормирование дистанции — на собственный максимум
``LapDist.max()``, а не на ``track_length_m`` из БД (риск R5): эффективная длина
круга и длина из каталога расходятся на пару метров, и это смещает ``dist_pct``.
"""

from __future__ import annotations

import csv as _csv
import io

import numpy as np

from ..laps import GRID_POINTS, _monotonic

#: Алиасы имён колонок Garage61 → каноничные имена iRacing. Ключи —
#: нормализованная форма (``_normalize_name``). Матчинг по «startsWith»/
#: «contains» не делаем: путь к багам через ложные совпадения.
_ALIASES: dict[str, str] = {
    # Дистанция круга в метрах.
    "lapdist": "LapDist",
    "distance": "LapDist",
    "lapdistance": "LapDist",
    "lapdistm": "LapDist",
    # Сессионное время в секундах.
    "sessiontime": "SessionTime",
    "time": "SessionTime",
    "sessiontimesec": "SessionTime",
    # Скорость.
    "speed": "Speed",
    "velocity": "Speed",
    # Служебные каналы пилотажа — приводим к тем же именам, что в TRACE_CHANNELS.
    "throttle": "Throttle",
    "brake": "Brake",
    "clutch": "Clutch",
    "gear": "Gear",
    "rpm": "RPM",
    "steeringwheelangle": "SteeringWheelAngle",
    "lataccel": "LatAccel",
    "longaccel": "LongAccel",
    "yawrate": "YawRate",
    "fuellevel": "FuelLevel",
}


def _normalize_name(name: str) -> str:
    """Каноничная форма имени колонки: нижний регистр, без пробелов/подчёркиваний."""
    return name.strip().lower().replace(" ", "").replace("_", "")


def _canonical(name: str) -> str:
    """Свести алиас к каноничному имени. Незнакомое имя пропускаем как есть."""
    return _ALIASES.get(_normalize_name(name), name.strip())


def parse(csv_text: str) -> dict[str, np.ndarray]:
    """Распарсить CSV телеметрии в словарь каноничных каналов.

    Каждый канал — ``np.ndarray`` ``float64`` одной длины. Имена колонок
    сводятся к каноничным через ``_ALIASES`` (``Distance`` → ``LapDist`` и т.п.).
    Пустые значения и нечисловые токены превращаются в ``NaN`` (как
    ``numpy.genfromtxt`` с ``invalid_raise=False``): единичный пропуск в CSV не
    должен ронять весь круг.
    """
    reader = _csv.reader(io.StringIO(csv_text))
    rows = list(reader)
    if not rows:
        return {}
    header = [_canonical(col) for col in rows[0]]
    data_rows = rows[1:]

    columns: dict[str, list[float]] = {name: [] for name in header}
    for row in data_rows:
        if not row or all(cell == "" for cell in row):
            continue
        for index, name in enumerate(header):
            value = row[index] if index < len(row) else ""
            try:
                columns[name].append(float(value))
            except ValueError:
                columns[name].append(float("nan"))

    parsed: dict[str, np.ndarray] = {}
    for name, values in columns.items():
        if not values:
            continue
        parsed[name] = np.asarray(values, dtype=np.float64)
    return parsed


def resample(
    parsed: dict[str, np.ndarray],
    track_length_m: float | None = None,
) -> tuple[dict[str, np.ndarray], float]:
    """Привести круг из CSV к сетке 1000 точек по дистанции.

    Зеркало ``laps.resample_lap``, но без Lap-объекта и без контекста соседних
    кругов: CSV уже обрезан до круга, края подмешивать не нужно. Возвращает
    ``(trace, duration)``: ``trace`` содержит ``dist_pct`` (сетка), ``t`` (время
    от линии) и все каналы из ``parsed``, кроме ``LapDist``/``SessionTime``.
    ``duration`` — время от линии до линии по интерполяции ``SessionTime``.

    ``LapDist`` и ``SessionTime`` обязательны; их отсутствие — ``ValueError``.
    Отсутствие ``YawRate``/``Speed`` и т.п. — НЕ ошибка, их просто не будет в
    trace (как в ``resample_lap``).
    """
    if "LapDist" not in parsed:
        raise ValueError("CSV не содержит колонку дистанции (LapDist/Distance)")
    if "SessionTime" not in parsed:
        raise ValueError("CSV не содержит колонку времени (SessionTime/Time)")

    dist_m = parsed["LapDist"].astype(np.float64)
    dist_max = float(dist_m.max()) if dist_m.size else 0.0
    # Нормируем на собственный максимум (R5), а не на track_length_m из БД:
    # эффективная длина круга и длина из каталога расходятся на пару метров.
    # track_length_m — фолбэк только для вырожденного нулевого дистанции.
    if dist_max > 0:
        dist_pct_raw = dist_m / dist_max
    elif track_length_m and track_length_m > 0:
        dist_pct_raw = dist_m / float(track_length_m)
    else:
        dist_pct_raw = dist_m * 0.0

    axis = _monotonic(dist_pct_raw)
    grid = np.linspace(0.0, 1.0, GRID_POINTS, endpoint=False)

    session_time = parsed["SessionTime"].astype(np.float64)
    at_line = float(np.interp(0.0, axis, session_time))
    duration = float(np.interp(1.0, axis, session_time)) - at_line

    out: dict[str, np.ndarray] = {
        "dist_pct": grid.astype(np.float32),
        "t": (np.interp(grid, axis, session_time) - at_line).astype(np.float32),
    }
    for name, values in parsed.items():
        if name in ("LapDist", "SessionTime"):
            continue
        out[name] = np.interp(grid, axis, values.astype(np.float64)).astype(np.float32)
    return out, duration
