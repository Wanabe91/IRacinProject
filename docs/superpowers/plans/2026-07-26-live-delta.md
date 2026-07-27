# Непрерывная live-дельта к лучшему кругу — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** На `/live` вместо пунктирной заглушки идёт непрерывная дельта к эталонному кругу с трассы+машины, посчитанная сервером на каждом кадре, плюс прогноз времени круга.

**Architecture:** Движок спрашивает у источника идентичность (трасса+машина), провайдер грузит из базы кривую эталона (`dist_pct`, `t` из Parquet), новый модуль `delta.py` держит точку отсчёта круга и на каждом кадре считает `(session_time − t0) − interp(lap_dist_pct)`. Числа уезжают четырьмя новыми полями телеметрийного кадра, фронт только рисует.

**Tech Stack:** Python 3.14, numpy, sqlite3, pyarrow (через `traces.read_trace`), pytest, Vue 3 без сборки.

**Спека:** [docs/superpowers/specs/2026-07-25-live-delta-design.md](../specs/2026-07-25-live-delta-design.md)

## Global Constraints

- Менеджер пакетов — `uv`. Тесты: `uv run pytest`.
- Комментарии и сообщения — по-русски, как во всём проекте. Комментарий объясняет **почему**, а не что.
- `realtime/` **не импортирует `db.py`**: соединение приходит извне, как у `TextChannel(conn, …)`.
- `irsdk` импортируется **только лениво**, внутри методов `IrsdkSource`. Инвариант стережёт `tests/test_realtime_isolation.py`.
- Миграций схемы в этом плане нет: читаются существующие `refs` и `laps`. `db.SCHEMA_VERSION` и `MIGRATIONS` не трогаем вовсе.
- Широкий `except Exception` с `# noqa: BLE001` и объясняющим комментарием — идиома проекта для путей деградации (см. `engine._read_until_source_ends`, `webdata/auth.py`). Это не небрежность, а способ не ронять фоновый поток.
- Ни один отказ (нет эталона, битый Parquet, непригодная схема, сломанный session info) не имеет права уронить фоновый поток движка — все ведут в состояние `no_ref`.
- Приоритет состояний ровно такой: `no_ref` → `warmup` → `pit` → `ok`.
- Все новые числовые поля кадра — `None` во всех состояниях кроме `ok`, кроме `ref_lap_s`: оно заполнено всегда, когда эталон загружен.

## File Structure

| Файл | Ответственность |
|---|---|
| `iracing_coach/realtime/source.py` (изменить) | `Identity` и метод `identity()` у обоих источников |
| `iracing_coach/realtime/reference.py` (создать) | `Reference`, протокол провайдера, `NullReferences`, `SqliteReferences` |
| `iracing_coach/realtime/delta.py` (создать) | `DeltaTracker` — точка отсчёта круга, гейты, арифметика дельты |
| `iracing_coach/realtime/engine.py` (изменить) | проводка: загрузка эталона на заход, поля кадра |
| `iracing_coach/api.py` (изменить) | создание `SqliteReferences` на отдельном соединении |
| `web/live.html` (изменить) | заполнение слота `.delta-slot` |
| `tests/test_realtime_source.py` (изменить) | тесты `identity()` |
| `tests/test_realtime_reference.py` (создать) | тесты провайдера и замыкания кривой |
| `tests/test_realtime_delta.py` (создать) | тесты арифметики и гейтов |
| `tests/test_realtime_engine.py` (изменить) | тесты проводки |

---

### Task 1: Идентичность источника

**Files:**
- Modify: `iracing_coach/realtime/source.py`
- Test: `tests/test_realtime_source.py`

**Interfaces:**
- Consumes: `session_info.parse(text) -> SessionInfo`, `IbtFile.session_info` (property, отдаёт `SessionInfo`).
- Produces: `source.Identity(track_name: str, car_path: str)` — frozen dataclass; метод `identity(self) -> Identity | None` у `TelemetrySource`, `ReplaySource`, `IrsdkSource`.

- [ ] **Step 1: Написать падающие тесты**

Дописать в конец `tests/test_realtime_source.py`:

```python
def test_replay_identity_from_ibt_session_info(race_ibt):
    """Идентичность реплея — из session info самого файла: ровно те строки,
    по которым ingest завёл tracks.ir_name и cars.ir_path."""
    ident = source.ReplaySource(race_ibt).identity()
    assert ident == source.Identity(track_name="testtrack short", car_path="testcar")


def test_replay_identity_is_none_for_missing_file(tmp_path):
    """Файла нет — это не исключение в фоновом потоке, а «эталона не будет»."""
    assert source.ReplaySource(tmp_path / "нет.ibt").identity() is None


def test_irsdk_identity_parses_raw_session_info(monkeypatch):
    """Сырые блоки WeekendInfo и DriverInfo идут в НАШ регэксп-парсер: имя
    пилота с двоеточием и кавычками ломает строгий YAML, ровно из-за этого
    session_info.py и существует."""
    from conftest import SAMPLE_SESSION_INFO   # pythonpath включает tests/

    blocks = {
        "WeekendInfo": SAMPLE_SESSION_INFO.split("DriverInfo:")[0].encode("utf-8"),
        "DriverInfo": ("DriverInfo:" + SAMPLE_SESSION_INFO.split("DriverInfo:")[1]
                       .split("SessionInfo:")[0]).encode("utf-8"),
    }

    class _FakeIrsdk:
        is_session_info_utf8 = True

        def _get_session_info_binary(self, key):
            return blocks.get(key)

    fake_module = type("m", (), {"IRSDK": lambda self: _FakeIrsdk()})()
    monkeypatch.setitem(__import__("sys").modules, "irsdk", fake_module)
    assert source.IrsdkSource().identity() == source.Identity(
        track_name="testtrack short", car_path="testcar"
    )


def test_irsdk_identity_is_none_when_sdk_breaks(monkeypatch):
    """Приватный метод pyirsdk исчез после обновления — на экране честное
    «нет эталона», а не мёртвый /live."""

    class _FakeIrsdk:
        is_session_info_utf8 = True

        def _get_session_info_binary(self, key):
            raise AttributeError("метод переименовали")

    fake_module = type("m", (), {"IRSDK": lambda self: _FakeIrsdk()})()
    monkeypatch.setitem(__import__("sys").modules, "irsdk", fake_module)
    assert source.IrsdkSource().identity() is None
```

- [ ] **Step 2: Убедиться, что тесты падают**

Run: `uv run pytest tests/test_realtime_source.py -v`
Expected: FAIL — `AttributeError: module 'iracing_coach.realtime.source' has no attribute 'Identity'`

- [ ] **Step 3: Реализовать**

В `iracing_coach/realtime/source.py` заменить строку импорта `from ..ibt import IbtFile` на:

```python
from .. import session_info
from ..ibt import IbtFile
```

Сразу после класса `Frame` добавить:

```python
@dataclass(frozen=True)
class Identity:
    """Кто едет и где — ключ, по которому ищется эталон.

    Поля названы по колонкам базы намеренно: `track_name` — это `tracks.ir_name`,
    `car_path` — `cars.ir_path`. Эталон размечен на связку трасса+машина, потому
    что и границы поворотов, и точка торможения зависят от машины.
    """

    track_name: str
    car_path: str
```

В протокол `TelemetrySource` дописать метод (после `frames`):

```python
    def identity(self) -> Identity | None: ...
```

и добавить абзац в его докстринг:

```
    `identity()` отдаёт связку трасса+машина либо None, если её нельзя прочитать.
    None — обычный ответ, а не сбой: без сима, на неполном session info и на
    чужом источнике эталона просто не будет.
```

В `ReplaySource`:

```python
    def identity(self) -> Identity | None:
        try:
            with IbtFile(self.path) as fh:
                info = fh.session_info
        except Exception:  # noqa: BLE001 — файла нет или он битый: эталона не будет
            return None
        return Identity(track_name=info.track_name, car_path=info.car_path)
```

В `IrsdkSource`:

```python
    #: Блоки session info, из которых собирается идентичность. WeekendInfo даёт
    #: трассу, DriverInfo — машину игрока (через DriverCarIdx).
    _IDENTITY_BLOCKS = ("WeekendInfo", "DriverInfo")

    def identity(self) -> Identity | None:
        """Связка трасса+машина из session info сима.

        Блоки берутся СЫРЫМИ и разбираются нашим `session_info.parse`, а не
        YAML-разбором внутри pyirsdk: DriverInfo несёт имена пилотов, а строгий
        парсер на них ломается — ровно поэтому `session_info.py` и написан
        регэкспами.

        `_get_session_info_binary` — приватный метод pyirsdk. Версия зафиксирована
        в lock-файле, а обёртка превращает её пропажу в «нет эталона» вместо
        падения цикла чтения.
        """
        ir = self._sdk()
        try:
            encoding = "utf-8" if ir.is_session_info_utf8 else "cp1252"
            blocks = []
            for key in self._IDENTITY_BLOCKS:
                raw = ir._get_session_info_binary(key)
                if raw is None:
                    return None
                blocks.append(bytes(raw).decode(encoding, errors="replace"))
            info = session_info.parse("\n".join(blocks))
        except Exception:  # noqa: BLE001 — сима нет или SDK сменил внутренности
            return None
        return Identity(track_name=info.track_name, car_path=info.car_path)
```

- [ ] **Step 4: Убедиться, что тесты проходят**

Run: `uv run pytest tests/test_realtime_source.py tests/test_realtime_isolation.py -v`
Expected: PASS, включая существующий тест ленивого импорта irsdk.

- [ ] **Step 5: Коммит**

```bash
git add iracing_coach/realtime/source.py tests/test_realtime_source.py
git commit -m "feat(realtime): идентичность источника — трасса и машина для поиска эталона"
```

---

### Task 2: Провайдер эталона

**Files:**
- Create: `iracing_coach/realtime/reference.py`
- Test: `tests/test_realtime_reference.py`

**Interfaces:**
- Consumes: `source.Identity` (Task 1), `traces.read_trace(path) -> dict[str, np.ndarray]`, `traces.write_trace(path, trace)`.
- Produces: `Reference(dist_pct: np.ndarray, t: np.ndarray, lap_time_s: float)`; протокол `ReferenceProvider.load(identity) -> Reference | None`; классы `NullReferences()`, `SqliteReferences(conn)`; функция `build_reference(dist_pct, t, lap_time_s) -> Reference`.

- [ ] **Step 1: Написать падающие тесты**

Создать `tests/test_realtime_reference.py`:

```python
"""Провайдер эталона: из refs+Parquet в две колонки для интерполяции."""

from __future__ import annotations

import numpy as np

from iracing_coach import db, traces
from iracing_coach.realtime.reference import (
    NullReferences,
    SqliteReferences,
    build_reference,
)
from iracing_coach.realtime.source import Identity


def _db_with_reference(tmp_path, *, duration_s: float = 60.0):
    """База с одним эталонным кругом и его трассировкой на диске."""
    conn = db.connect(tmp_path / "t.db")
    conn.execute("INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'testtrack short', 'T')")
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (1, 'testcar', 'C')")
    conn.execute(
        "INSERT INTO sessions (id, ibt_path, file_hash, track_id, car_id)"
        " VALUES (1, 'x.ibt', 'h', 1, 1)"
    )
    grid = np.linspace(0.0, 1.0, 1000, endpoint=False).astype(np.float32)
    path = tmp_path / "ref.parquet"
    traces.write_trace(path, {"dist_pct": grid, "t": (grid * duration_s).astype(np.float32)})
    conn.execute(
        "INSERT INTO laps (id, session_id, lap_no, lap_time, duration_s, trace_path)"
        " VALUES (1, 1, 3, ?, ?, ?)",
        (duration_s, duration_s, str(path)),
    )
    conn.execute(
        "INSERT INTO refs (track_id, car_id, kind, lap_id, trace_path)"
        " VALUES (1, 1, 'best', 1, ?)",
        (str(path),),
    )
    conn.commit()
    return conn


def test_loads_reference_for_track_and_car(tmp_path):
    conn = _db_with_reference(tmp_path)
    ref = SqliteReferences(conn).load(Identity("testtrack short", "testcar"))
    assert ref is not None
    assert ref.lap_time_s == 60.0
    assert len(ref.dist_pct) == len(ref.t)
    conn.close()


def test_curve_is_closed_with_full_lap_point(tmp_path):
    """Сетка resample_lap кончается на 0.999. Без замыкания np.interp зажала бы
    последний 0.1% круга к константе — прямо перед линией, где на дельту и
    смотрят."""
    conn = _db_with_reference(tmp_path)
    ref = SqliteReferences(conn).load(Identity("testtrack short", "testcar"))
    assert ref.dist_pct[-1] == 1.0
    assert ref.t[-1] == 60.0
    assert float(np.interp(0.9995, ref.dist_pct, ref.t)) > float(ref.t[-2])
    conn.close()


def test_unknown_pairing_gives_none(tmp_path):
    """Чужая машина на той же трассе — это другой эталон, а не тот же самый."""
    conn = _db_with_reference(tmp_path)
    provider = SqliteReferences(conn)
    assert provider.load(Identity("testtrack short", "othercar")) is None
    assert provider.load(Identity("othertrack", "testcar")) is None
    conn.close()


def test_missing_parquet_gives_none_not_exception(tmp_path):
    """Трассировку удалили руками — фоновый поток движка не должен об этом
    падать, слот просто скажет «нет эталона»."""
    conn = _db_with_reference(tmp_path)
    (tmp_path / "ref.parquet").unlink()
    assert SqliteReferences(conn).load(Identity("testtrack short", "testcar")) is None
    conn.close()


def test_null_provider_always_none():
    assert NullReferences().load(Identity("t", "c")) is None


def test_build_reference_appends_closing_point():
    ref = build_reference(np.array([0.0, 0.5]), np.array([0.0, 30.0]), 60.0)
    assert list(ref.dist_pct) == [0.0, 0.5, 1.0]
    assert list(ref.t) == [0.0, 30.0, 60.0]
    assert ref.lap_time_s == 60.0
```

- [ ] **Step 2: Убедиться, что тесты падают**

Run: `uv run pytest tests/test_realtime_reference.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iracing_coach.realtime.reference'`

- [ ] **Step 3: Реализовать**

Создать `iracing_coach/realtime/reference.py`:

```python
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


@dataclass(frozen=True)
class Reference:
    """Кривая эталона и его время круга."""

    dist_pct: np.ndarray
    t: np.ndarray
    lap_time_s: float


@runtime_checkable
class ReferenceProvider(Protocol):
    def load(self, identity: Identity) -> Reference | None: ...


class NullReferences:
    """Эталона нет и не будет: движок без базы (CLI-реплей) и тесты."""

    def load(self, identity: Identity) -> Reference | None:  # noqa: D401
        return None


def build_reference(dist_pct, t, lap_time_s: float) -> Reference:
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
```

- [ ] **Step 4: Убедиться, что тесты проходят**

Run: `uv run pytest tests/test_realtime_reference.py -v`
Expected: PASS (7 тестов)

- [ ] **Step 5: Коммит**

```bash
git add iracing_coach/realtime/reference.py tests/test_realtime_reference.py
git commit -m "feat(realtime): провайдер эталонного круга из refs и Parquet"
```

---

### Task 3: Арифметика дельты

**Files:**
- Create: `iracing_coach/realtime/delta.py`
- Test: `tests/test_realtime_delta.py`

**Interfaces:**
- Consumes: `Reference`, `build_reference` (Task 2), `source.Frame`.
- Produces: `DeltaFrame(state: str, delta_s: float | None, predicted_lap_s: float | None, ref_lap_s: float | None)`; класс `DeltaTracker` с методами `set_reference(reference | None)`, `update(frame)`, `snapshot() -> DeltaFrame`.

- [ ] **Step 1: Написать падающие тесты**

Создать `tests/test_realtime_delta.py`:

```python
"""DeltaTracker: точка отсчёта круга, гейты и само число дельты.

Эталон везде один и тот же и намеренно тривиальный — круг за 60 с с постоянной
скоростью, `t = pct * 60`. На такой кривой ожидаемую дельту можно посчитать в
уме, и тест проверяет арифметику, а не совпадение с самой собой.
"""

from __future__ import annotations

import numpy as np

from iracing_coach.realtime.delta import DeltaTracker
from iracing_coach.realtime.reference import build_reference
from iracing_coach.realtime.source import Frame

_GRID = np.linspace(0.0, 1.0, 1000, endpoint=False)
REF = build_reference(_GRID, _GRID * 60.0, 60.0)


def _frame(session_time: float, pct: float, *, on_pit_road: bool = False) -> Frame:
    return Frame(
        session_time=session_time,
        lap=1,
        lap_dist_pct=pct,
        lap_completed=1,
        fuel_level=40.0,
        speed=50.0,
        on_pit_road=on_pit_road,
        track_surface=3,
        session_flags=0x0004,
        session_laps_remain=5,
        session_time_remain=300.0,
        lap_last_time=60.0,
        lap_best_time=60.0,
    )


def _tracker(reference=REF) -> DeltaTracker:
    tr = DeltaTracker()
    tr.set_reference(reference)
    return tr


def _cross_line(tr: DeltaTracker, at: float = 100.0) -> None:
    """Провести трекер через линию: кадр до неё и кадр после."""
    tr.update(_frame(at, 0.99))
    tr.update(_frame(at + 1.0 / 60, 0.0))


def test_no_reference_reports_no_ref():
    tr = _tracker(None)
    tr.update(_frame(0.0, 0.5))
    assert tr.snapshot().state == "no_ref"


def test_before_the_line_reports_warmup():
    """Пока линию не пересекли, честного нуля отсчёта нет: показывать нечего."""
    tr = _tracker()
    tr.update(_frame(0.0, 0.4))
    snap = tr.snapshot()
    assert snap.state == "warmup"
    assert snap.delta_s is None
    assert snap.ref_lap_s == 60.0     # подпись «эталон 1:00.0» осмысленна и тут


def test_on_pace_gives_zero_delta():
    tr = _tracker()
    _cross_line(tr, at=100.0)
    # Ровно эталонный темп: половина круга за 30 с.
    tr.update(_frame(130.0, 0.5))
    snap = tr.snapshot()
    assert snap.state == "ok"
    assert abs(snap.delta_s) < 0.02


def test_slower_than_reference_is_positive():
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(131.5, 0.5))     # половина круга за 31.5 с вместо 30
    assert abs(tr.snapshot().delta_s - 1.5) < 0.02


def test_faster_than_reference_is_negative():
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(129.4, 0.5))
    assert abs(tr.snapshot().delta_s + 0.6) < 0.02


def test_predicted_lap_is_reference_plus_delta():
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(131.5, 0.5))
    snap = tr.snapshot()
    assert abs(snap.predicted_lap_s - (60.0 + snap.delta_s)) < 1e-6


def test_line_time_is_interpolated_between_frames():
    """Кадр на 60 Гц — это метры пути, а число показывается до сотых. Линия
    между двумя кадрами обязана попадать не в кадр, а между ними."""
    tr = _tracker()
    # Линия ровно посередине между кадрами: 0.995 -> 0.005, шаг 0.01 круга.
    tr.update(_frame(100.0, 0.995))
    tr.update(_frame(100.6, 0.005))   # 0.6 с на 1% круга
    # t0 = 100.3, значит на 0.5 круга при эталонном темпе ждём 130.3.
    tr.update(_frame(130.3, 0.5))
    assert abs(tr.snapshot().delta_s) < 0.02


def test_rollback_to_pits_is_not_a_new_lap():
    """Откат процента (tow, телепорт в боксы) роняет lap_dist_pct, но кругом не
    является: порог 0.9/0.1 отличает настоящий разворот от отката."""
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(130.0, 0.5))
    before = tr.snapshot().delta_s
    tr.update(_frame(131.0, 0.3))     # процент упал, но не через линию
    tr.update(_frame(161.0, 0.5))     # снова та же точка, спустя 31 с
    assert tr.snapshot().delta_s > before + 25   # отсчёт НЕ перезапускался


def test_pit_road_gates_the_whole_lap():
    """Пит где угодно в круге гасит число до следующего пересечения линии —
    и на круге заезда, и на круге выезда."""
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(120.0, 0.3, on_pit_road=True))
    tr.update(_frame(130.0, 0.5))     # уже не на пит-лейне, но круг испорчен
    assert tr.snapshot().state == "pit"


def test_pit_gate_clears_on_next_line():
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(120.0, 0.3, on_pit_road=True))
    _cross_line(tr, at=160.0)
    tr.update(_frame(190.0, 0.5))
    assert tr.snapshot().state == "ok"


def test_pit_exit_after_the_line_keeps_gate_raised():
    """Выезд с питов часто заканчивается уже ЗА линией: кадр сразу после неё
    всё ещё на пит-лейне, и круг выезда обязан остаться закрытым."""
    tr = _tracker()
    tr.update(_frame(100.0, 0.99, on_pit_road=True))
    tr.update(_frame(100.02, 0.0, on_pit_road=True))
    tr.update(_frame(130.0, 0.5))
    assert tr.snapshot().state == "pit"


def test_set_reference_forgets_the_lap():
    """Новый заход в источник — за обрывом почти всегда новая сессия: и эталон,
    и точка отсчёта обязаны начаться заново."""
    tr = _tracker()
    _cross_line(tr, at=100.0)
    tr.update(_frame(130.0, 0.5))
    assert tr.snapshot().state == "ok"
    tr.set_reference(REF)
    tr.update(_frame(200.0, 0.5))
    assert tr.snapshot().state == "warmup"
```

- [ ] **Step 2: Убедиться, что тесты падают**

Run: `uv run pytest tests/test_realtime_delta.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iracing_coach.realtime.delta'`

- [ ] **Step 3: Реализовать**

Создать `iracing_coach/realtime/delta.py`:

```python
"""Непрерывная дельта к эталонному кругу.

Сколько секунд набрано или потеряно относительно эталона В ЭТОЙ ЖЕ точке
трассы. Ось сравнения — `lap_dist_pct`, та же, что у офлайн-анализа: сравнивать
круги по времени бессмысленно, один и тот же поворот проезжается в разные
моменты.

Модуль знает только про `Frame` и `Reference` — ни про сим, ни про базу, ни про
HTTP. Поэтому и проверяется на голых числах.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .reference import Reference
from .source import Frame

#: Пороги настоящего разворота процента на линии. Простого падения значения
#: мало: откат в боксы (tow, телепорт) тоже роняет lap_dist_pct, но кругом не
#: является — а ложный отсчёт испортил бы дельту до конца стинта.
_WRAP_BEFORE = 0.9
_WRAP_AFTER = 0.1


@dataclass(frozen=True)
class DeltaFrame:
    """То, что уезжает в телеметрийный кадр.

    Числа заполнены только в состоянии `ok`; `ref_lap_s` — всегда, когда эталон
    загружен, потому что подпись «эталон 1:32.1» осмысленна и до первого
    пересечения линии.
    """

    state: str
    delta_s: float | None = None
    predicted_lap_s: float | None = None
    ref_lap_s: float | None = None


class DeltaTracker:
    """Состояние текущего круга: кривая эталона, точка отсчёта, флаг пита."""

    def __init__(self) -> None:
        self._ref: Reference | None = None
        self._t0: float | None = None
        self._pit_this_lap = False
        self._prev_pct: float | None = None
        self._prev_time: float | None = None

    def set_reference(self, reference: Reference | None) -> None:
        """Новый заход в источник: другой эталон и круг с чистого листа."""
        self._ref = reference
        self._t0 = None
        self._pit_this_lap = False
        self._prev_pct = None
        self._prev_time = None

    def update(self, frame: Frame) -> None:
        """Один кадр источника: ловит линию и держит флаг пита.

        Зовётся на КАЖДОМ кадре (60 Гц), в отличие от `snapshot` — линию нельзя
        пропустить через прорежение до 20 Гц.
        """
        pct = float(frame.lap_dist_pct)
        now = float(frame.session_time)

        if (
            self._prev_pct is not None
            and self._prev_time is not None
            and self._prev_pct > _WRAP_BEFORE
            and pct < _WRAP_AFTER
        ):
            self._t0 = _line_time(self._prev_pct, self._prev_time, pct, now)
            self._pit_this_lap = False

        # ПОСЛЕ сброса на линии: выезд с питов часто заканчивается уже за ней,
        # и круг выезда обязан остаться закрытым.
        if frame.on_pit_road:
            self._pit_this_lap = True

        self._prev_pct = pct
        self._prev_time = now

    def snapshot(self) -> DeltaFrame:
        """Числа по последнему увиденному кадру. Приоритет состояний:
        `no_ref` → `warmup` → `pit` → `ok`."""
        ref = self._ref
        if ref is None:
            return DeltaFrame(state="no_ref")
        if self._t0 is None or self._prev_pct is None or self._prev_time is None:
            return DeltaFrame(state="warmup", ref_lap_s=ref.lap_time_s)
        if self._pit_this_lap:
            return DeltaFrame(state="pit", ref_lap_s=ref.lap_time_s)

        elapsed = self._prev_time - self._t0
        delta = elapsed - float(np.interp(self._prev_pct, ref.dist_pct, ref.t))
        return DeltaFrame(
            state="ok",
            delta_s=round(delta, 3),
            predicted_lap_s=round(ref.lap_time_s + delta, 3),
            ref_lap_s=ref.lap_time_s,
        )


def _line_time(prev_pct: float, prev_time: float, pct: float, now: float) -> float:
    """Момент пересечения линии между двумя кадрами.

    Кадр на 60 Гц — это несколько метров пути, а дельта показывается с точностью
    до сотых. Без интерполяции точка отсчёта гуляла бы в последнем разряде на
    каждом круге, и число дёргалось бы там, где пилот ехал ровно.
    """
    span = (1.0 - prev_pct) + pct
    if span <= 0:
        return now
    return prev_time + (1.0 - prev_pct) / span * (now - prev_time)
```

- [ ] **Step 4: Убедиться, что тесты проходят**

Run: `uv run pytest tests/test_realtime_delta.py -v`
Expected: PASS (12 тестов)

- [ ] **Step 5: Коммит**

```bash
git add iracing_coach/realtime/delta.py tests/test_realtime_delta.py
git commit -m "feat(realtime): непрерывная дельта к эталону по дистанции круга"
```

---

### Task 4: Проводка в движке

**Files:**
- Modify: `iracing_coach/realtime/engine.py`
- Test: `tests/test_realtime_engine.py`

**Interfaces:**
- Consumes: `DeltaTracker` (Task 3), `ReferenceProvider`, `NullReferences` (Task 2), `source.identity()` (Task 1).
- Produces: `Engine(..., references: ReferenceProvider | None = None)`; поля телеметрийного кадра `delta_s`, `predicted_lap_s`, `ref_lap_s`, `delta_state`; атрибут `Engine.delta` (экземпляр `DeltaTracker`).

- [ ] **Step 1: Написать падающие тесты**

Дописать в конец `tests/test_realtime_engine.py`:

```python
def test_telemetry_frame_carries_delta_fields(race_ibt):
    """Без провайдера эталона кадр всё равно несёт поля дельты — фронт не
    должен угадывать, есть они в этой версии сервера или нет."""
    eng = Engine(source.ReplaySource(race_ibt, interval_s=0.0), telemetry_hz=10.0)
    sub = eng.subscribe()
    eng.start()
    telemetry = [f for f in _drain(sub) if f["type"] == "telemetry"]
    assert telemetry[0]["delta_state"] == "no_ref"
    assert telemetry[0]["delta_s"] is None
    assert "predicted_lap_s" in telemetry[0]
    assert "ref_lap_s" in telemetry[0]


def test_engine_computes_delta_against_provided_reference(race_ibt):
    """Синтетический круг — 30 с ровного темпа. Эталон на 30 с даёт дельту
    около нуля, эталон на 31 с — уверенный минус: пилот быстрее эталона."""
    import numpy as np

    from iracing_coach.realtime.reference import build_reference

    grid = np.linspace(0.0, 1.0, 1000, endpoint=False)

    class _Refs:
        def __init__(self, lap_time):
            self._ref = build_reference(grid, grid * lap_time, lap_time)

        def load(self, identity):
            assert identity.track_name == "testtrack short"
            assert identity.car_path == "testcar"
            return self._ref

    def _deltas(lap_time):
        eng = Engine(
            source.ReplaySource(race_ibt, interval_s=0.0),
            telemetry_hz=10.0,
            references=_Refs(lap_time),
        )
        sub = eng.subscribe()
        eng.start()
        frames = [f for f in _drain(sub) if f["type"] == "telemetry"]
        return [f["delta_s"] for f in frames if f["delta_state"] == "ok"]

    on_pace = _deltas(30.0)
    assert on_pace and max(abs(d) for d in on_pace) < 0.2

    slow_reference = _deltas(31.0)
    assert min(slow_reference) < -0.5


def test_source_without_identity_degrades_to_no_ref(race_ibt):
    """Чужой источник (тестовый дублёр) может не знать про identity(). Это
    «нет эталона», а не падение цикла чтения."""

    class _Bare:
        reconnects = False

        def connected(self):
            return True

        def frames(self):
            yield from source.ReplaySource(race_ibt, interval_s=0.0).frames()

    class _Refs:
        def load(self, identity):
            raise AssertionError("не должно вызываться без identity()")

    eng = Engine(_Bare(), telemetry_hz=10.0, references=_Refs())
    sub = eng.subscribe()
    eng.start()
    telemetry = [f for f in _drain(sub) if f["type"] == "telemetry"]
    assert telemetry and all(f["delta_state"] == "no_ref" for f in telemetry)


def test_broken_reference_provider_does_not_kill_the_loop(race_ibt):
    """Провайдер бросил — поток кадров обязан идти дальше."""

    class _Broken:
        def load(self, identity):
            raise RuntimeError("база отвалилась")

    eng = Engine(
        source.ReplaySource(race_ibt, interval_s=0.0),
        telemetry_hz=10.0,
        references=_Broken(),
    )
    sub = eng.subscribe()
    eng.start()
    frames = _drain(sub)
    telemetry = [f for f in frames if f["type"] == "telemetry"]
    assert telemetry and all(f["delta_state"] == "no_ref" for f in telemetry)
    assert frames[-1]["phase"] == "finished"
```

- [ ] **Step 2: Убедиться, что тесты падают**

Run: `uv run pytest tests/test_realtime_engine.py -v`
Expected: FAIL — `KeyError: 'delta_state'` и `TypeError: unexpected keyword argument 'references'`

- [ ] **Step 3: Реализовать**

В `iracing_coach/realtime/engine.py` добавить импорты рядом с существующими:

```python
from .delta import DeltaTracker
from .reference import NullReferences, ReferenceProvider
```

В `__init__` добавить параметр (после `advisor`) и два поля:

```python
        references: ReferenceProvider | None = None,
```

```python
        self.references: ReferenceProvider = (
            references if references is not None else NullReferences()
        )
        self.delta = DeltaTracker()
```

В `_read_until_source_ends`, первой строкой тела `try` (до цикла `for frame in ...`), поставить загрузку эталона — и добавить сам метод:

```python
    def _load_reference(self) -> None:
        """Эталон под текущую связку трасса+машина, на каждый заход в источник.

        Именно на заход, а не на создание движка: за обрывом почти всегда новая
        сессия, а с ней потенциально другая трасса. Идентичность, прочитанная
        однажды при старте процесса, после первого же реконнекта считала бы
        дельту к эталону с прошлой трассы.

        `identity` берётся через `getattr`: протокол источника уже трактуется
        защитно (см. `reconnects`), и дублёр без этого метода обязан дать «нет
        эталона», а не уронить цикл чтения.
        """
        reference = None
        identity_fn = getattr(self.source, "identity", None)
        if identity_fn is not None:
            try:
                identity = identity_fn()
                if identity is not None:
                    reference = self.references.load(identity)
            except Exception:  # noqa: BLE001 — сессия/база недоступны: едем без эталона
                log.exception("эталон для live-дельты не загружен")
                reference = None
        self.delta.set_reference(reference)
```

Вызов — в начале `_read_until_source_ends`:

```python
    def _read_until_source_ends(self) -> None:
        """Один заход в источник. Исключение здесь — обрыв, а не смерть движка."""
        last_push = -1.0
        interval = 1.0 / self.telemetry_hz if self.telemetry_hz > 0 else 0.0
        self._load_reference()
        try:
            for frame in self.source.frames():
                if self._stop.is_set():
                    return
                self.state.update(frame)
                self.delta.update(frame)
                ...
```

В `_telemetry_frame` добавить четыре поля (перед `session_time_remain`):

```python
        delta = self.delta.snapshot()
```

```python
            # Дельта к эталону: единственное число на странице, которое говорит
            # о потере ВО ВРЕМЯ круга, а не после него.
            "delta_s": delta.delta_s,
            "predicted_lap_s": delta.predicted_lap_s,
            "ref_lap_s": delta.ref_lap_s,
            "delta_state": delta.state,
```

Дописать в докстринг модуля к списку рассылаемых кадров: `telemetry` теперь несёт и дельту к эталону.

- [ ] **Step 4: Убедиться, что тесты проходят**

Run: `uv run pytest tests/test_realtime_engine.py tests/test_realtime_delta.py -v`
Expected: PASS

- [ ] **Step 5: Прогнать весь realtime и live-API**

Run: `uv run pytest tests/test_realtime_*.py tests/test_live_api.py tests/test_cli_live.py -v`
Expected: PASS — существующие тесты не сломаны.

- [ ] **Step 6: Коммит**

```bash
git add iracing_coach/realtime/engine.py tests/test_realtime_engine.py
git commit -m "feat(realtime): движок грузит эталон на заход и шлёт дельту в кадре"
```

---

### Task 5: Подключение провайдера в HTTP-слое

**Files:**
- Modify: `iracing_coach/api.py` — функция `_get_live_engine` (около строки 789)
- Test: `tests/test_live_api.py`

**Interfaces:**
- Consumes: `SqliteReferences`, `NullReferences` (Task 2); `Engine(..., references=…)` (Task 4).
- Produces: живой движок процесса с провайдером эталона на собственном соединении.

- [ ] **Step 1: Написать падающие тесты**

Дописать в конец `tests/test_live_api.py`:

```python
def test_live_engine_gets_reference_provider(tmp_path, monkeypatch):
    """Живой движок обязан уметь грузить эталон — иначе слот дельты навсегда
    останется пустым, и это будет выглядеть как баг фронта."""
    from iracing_coach import db
    from iracing_coach.realtime.reference import SqliteReferences

    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "live.db")
    db.connect(tmp_path / "live.db").close()          # свежая база актуальной версии
    api.reset_live_engine()
    eng = api._get_live_engine()
    assert isinstance(eng.references, SqliteReferences)
    api.reset_live_engine()


def test_live_engine_survives_unusable_schema(tmp_path, monkeypatch):
    """Непригодная схема — это «нет эталона», а не мёртвая живая страница:
    поток телеметрии от базы не зависит."""
    from iracing_coach import db
    from iracing_coach.realtime.reference import NullReferences

    stale = tmp_path / "stale.db"
    conn = db.connect(stale)
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION - 1}")
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", stale)
    api.reset_live_engine()
    eng = api._get_live_engine()
    assert isinstance(eng.references, NullReferences)
    api.reset_live_engine()
```

- [ ] **Step 2: Убедиться, что тесты падают**

Run: `uv run pytest tests/test_live_api.py -v -k "reference or schema"`
Expected: FAIL — `AttributeError: 'Engine' object has no attribute 'references'` либо `NullReferences` вместо `SqliteReferences`.

- [ ] **Step 3: Реализовать**

В `iracing_coach/api.py`, внутри `_get_live_engine`, после блока с `channel` и до `cfg_s = app_settings.load()` вставить:

```python
            # Соединение под эталон — СВОЁ, не общее с TextChannel: тот пишется
            # ещё и из воркера LLM, а одно sqlite-соединение, используемое двумя
            # потоками разом, рано или поздно даёт сбой.
            from .realtime.reference import NullReferences, SqliteReferences

            references = NullReferences()
            ref_conn = None
            try:
                ref_conn = db.connect(
                    db.DEFAULT_DB_PATH, ensure_schema=False, check_same_thread=False
                )
                db.check_version(ref_conn)
                references = SqliteReferences(ref_conn)
            except (db.SchemaError, sqlite3.Error) as exc:
                # Живая дельта — не причина ронять /live: без эталона слот честно
                # скажет «нет эталона», а поток телеметрии пойдёт как шёл.
                log.error("live-дельта без эталона (база недоступна): %s", exc)
                if ref_conn is not None:
                    ref_conn.close()
```

и передать в конструктор `Engine` (рядом с `channel=channel`):

```python
                references=references,
```

- [ ] **Step 4: Убедиться, что тесты проходят**

Run: `uv run pytest tests/test_live_api.py tests/test_live_api_advisor.py -v`
Expected: PASS

- [ ] **Step 5: Коммит**

```bash
git add iracing_coach/api.py tests/test_live_api.py
git commit -m "feat(api): живой движок получает эталон на отдельном соединении"
```

---

### Task 6: Слот дельты на странице

**Files:**
- Modify: `web/live.html` (CSS `.delta-slot` ~строки 124-146, разметка ~277-282, `data()` ~386-401, `computed` ~404-514, `applyFrame` ~555-617)
- Test: ручная проверка + `tests/test_api.py` (существующий `test_pages_are_revalidated_by_browser`)

**Interfaces:**
- Consumes: поля кадра `delta_s`, `predicted_lap_s`, `ref_lap_s`, `delta_state` (Task 4).
- Produces: пользовательский интерфейс; наружу ничего не отдаёт.

- [ ] **Step 1: Заменить CSS слота**

В `web/live.html` заменить блок `/* ── слот live-дельты (резерв под Spec 2) ── */` целиком на:

```css
  /* ── слот live-дельты ────────────────────────────────────────────── */

  /* Пунктир остаётся идиомой «здесь пока пусто», но теперь включается по
     состоянию: без эталона, до линии старт-финиша и в пит-круге показывать
     действительно нечего. Живая дельта получает сплошную рамку. */
  .delta-slot {
    display: flex; align-items: center; flex-wrap: wrap; gap: 14px;
    padding: 12px 14px; border-radius: 12px;
    border: 1px dashed rgba(255, 255, 255, .18);
    background: linear-gradient(135deg, rgba(255, 255, 255, .025), rgba(255, 255, 255, .008));
  }
  .delta-slot.live { border-style: solid; border-color: rgba(255, 255, 255, .10); }
  .delta-slot .lbl {
    font-family: var(--display); font-weight: 600; font-size: 12px;
    letter-spacing: 3px; color: #8a8a8a; text-transform: uppercase;
  }
  /* tabular-nums и фиксированная ширина обязательны: число меняется 20 раз в
     секунду, и на пропорциональных цифрах оно дёргало бы всю строку. */
  .delta-slot .val {
    font-family: var(--display); font-weight: 700; font-size: 34px; line-height: 1;
    font-variant-numeric: tabular-nums; min-width: 116px; text-align: right;
  }
  .delta-slot .val.ok { color: var(--ok); }
  .delta-slot .val.bad { color: var(--accent); }
  .delta-slot .val.dim { color: #5a5a5a; }
  .delta-slot .bar {
    flex: 1; min-width: 140px; position: relative;
    height: 12px; border-radius: 6px; background: rgba(255, 255, 255, .05);
  }
  .delta-slot .bar::before {
    content: ''; position: absolute; left: 50%; top: -3px;
    width: 1px; height: 18px; background: rgba(255, 255, 255, .2);
  }
  .delta-slot .fill {
    position: absolute; top: 0; bottom: 0; border-radius: 6px;
    transition: left .1s linear, width .1s linear;
  }
  .delta-slot .fill.ok { background: var(--ok); }
  .delta-slot .fill.bad { background: var(--accent); }
  .delta-slot .soon { font-size: 12px; color: #6f6f6f; }
```

- [ ] **Step 2: Заменить разметку слота**

Заменить блок `<!-- СЛОТ LIVE-ДЕЛЬТЫ — резерв под Spec 2 -->` целиком на:

```html
    <!-- LIVE-ДЕЛЬТА: единственное число на странице, которое говорит о потере
         ВО ВРЕМЯ круга, а не после него. -->
    <div class="delta-slot" :class="{ live: deltaLive }">
      <span class="lbl">Δ к лучшему кругу</span>
      <span class="val" :class="deltaClass">{{ deltaValue }}</span>
      <span class="bar"><i class="fill" :class="deltaClass" :style="deltaFill"></i></span>
      <span class="soon">{{ deltaNote }}</span>
    </div>
```

- [ ] **Step 3: Добавить состояние и computed**

В `data()` после строки `fuelToFinish: null, lastLap: null, paceDelta: null,` добавить:

```js
        // live-дельта
        deltaS: null, predictedLap: null, refLap: null, deltaState: 'no_ref',
```

В `computed`, после `paceHeroClass()`, добавить:

```js
      // Живая дельта показывается только когда сервер сказал `ok` И поток идёт:
      // после обрыва последнее число мгновенно устаревает, а выглядит свежим.
      deltaLive() { return this.deltaState === 'ok' && this.deltaS !== null && this.streaming; },
      deltaValue() { return this.deltaLive ? this.signed(this.deltaS, 2) : '—'; },
      deltaClass() {
        if (!this.deltaLive) return 'dim';
        return this.deltaS <= 0 ? 'ok' : 'bad';
      },
      // Полоса от центральной риски, шкала ±1 с. За пределом полоса упирается,
      // а число продолжает расти: шкала для периферийного зрения, число для
      // точного.
      deltaFill() {
        if (!this.deltaLive) return { left: '50%', width: '0%' };
        const clamped = Math.max(-1, Math.min(1, this.deltaS));
        const half = Math.abs(clamped) * 50;
        return clamped <= 0
          ? { left: `${50 - half}%`, width: `${half}%` }
          : { left: '50%', width: `${half}%` };
      },
      deltaNote() {
        if (!this.streaming) return 'ждём поток';
        if (this.deltaState === 'no_ref') return 'нет эталона: импортируйте заезд на этой трассе и машине';
        if (this.deltaState === 'warmup') return 'ждём линию старт-финиша';
        if (this.deltaState === 'pit') return 'пит-круг';
        const parts = [];
        if (this.predictedLap !== null) parts.push(`выйдет ${this.lapTime(this.predictedLap)}`);
        if (this.refLap !== null) parts.push(`эталон ${this.lapTime(this.refLap)}`);
        return parts.join(' · ');
      },
```

- [ ] **Step 4: Принять поля из кадра**

В `applyFrame`, в ветке `f.type === 'telemetry'`, после строки `this.paceDelta = f.pace_delta ?? null;` добавить:

```js
          this.deltaS = f.delta_s ?? null;
          this.predictedLap = f.predicted_lap_s ?? null;
          this.refLap = f.ref_lap_s ?? null;
          this.deltaState = f.delta_state ?? 'no_ref';
```

- [ ] **Step 5: Проверить, что серверные тесты зелёные**

Run: `uv run pytest tests/test_api.py -k pages -v`
Expected: PASS — `test_pages_are_revalidated_by_browser` не сломан.

- [ ] **Step 6: Ручная проверка на реплее**

Нужен `.ibt` по трассе и машине, для которых в базе уже есть эталон (то есть заезд импортирован). Запусти сервер с реплеем вместо сима:

```bash
uv run python -c "
import uvicorn
from iracing_coach import api, db
from iracing_coach.realtime import source
from iracing_coach.realtime.engine import Engine
from iracing_coach.realtime.reference import SqliteReferences
conn = db.connect(db.DEFAULT_DB_PATH, ensure_schema=False, check_same_thread=False)
api._live = Engine(
    source.ReplaySource(r'C:/путь/к/файлу.ibt', interval_s=1/60),
    telemetry_hz=20.0,
    references=SqliteReferences(conn),
)
uvicorn.run(api.app, port=8712)
"
```

Открой `http://127.0.0.1:8712/live` и проверь по списку:

- до первого пересечения линии слот пунктирный, надпись «ждём линию старт-финиша»;
- после линии рамка становится сплошной, число живое, полоса ходит от центра;
- знак: опережение зелёное с «−», отставание красное с «+»;
- строка справа показывает «выйдет … · эталон …»;
- ширина числа не прыгает при смене цифр;
- на круге с боксами — «пит-круг», число погашено;
- после конца файла (кадры кончились) — «ждём поток».

Отдельно открой `/live` **без** запущенного сервера-реплея (обычный `uv run uvicorn iracing_coach.api:app --port 8712`, сим не запущен) и убедись, что слот пунктирный и не врёт числом.

- [ ] **Step 7: Коммит**

```bash
git add web/live.html
git commit -m "feat(live): слот дельты к лучшему кругу вместо заглушки"
```

---

### Task 7: Документация и финальный прогон

**Files:**
- Modify: `CLAUDE.md` (раздел «Онлайн-слой» соседствует с realtime — дописать абзац о дельте после описания realtime-слоя)
- Modify: `README.md` (если в нём описан состав страницы `/live`)

- [ ] **Step 1: Прогнать все тесты**

Run: `uv run pytest`
Expected: PASS целиком. Если что-то красное — чинить, а не двигаться дальше.

- [ ] **Step 2: Дописать в CLAUDE.md**

В раздел про realtime добавить абзац:

```markdown
**Live-дельта** (`realtime/delta.py`, `realtime/reference.py`). Эталон берётся
из `refs` по связке трасса+машина — той же, на которой размечены повороты.
Идентичность спрашивается у источника **на каждый заход** в него, а не один раз
при старте процесса: за обрывом почти всегда новая сессия, а с ней другая
трасса, и однажды прочитанная идентичность считала бы дельту к чужому эталону.
Кривая эталона замыкается точкой `(1.0, duration_s)`: сетка `resample_lap`
кончается на 0.999, и без замыкания `np.interp` зажала бы последний 0.1% круга
к константе — ровно там, где на дельту и смотрят. Провайдер работает на
**отдельном** sqlite-соединении: то, что у `TextChannel`, пишется ещё и из
воркера LLM. Любой отказ (нет эталона, битый Parquet, непригодная схема,
сломанный session info) — это состояние `no_ref` на экране, а не упавший
фоновый поток.
```

- [ ] **Step 3: Проверить README**

Run: `grep -n "live" README.md | head -30`

Если в README перечислен состав страницы `/live` и там сказано, что дельта — заглушка, поправить формулировку. Если такого текста нет — ничего не менять.

- [ ] **Step 4: Коммит**

```bash
git add CLAUDE.md README.md
git commit -m "docs: live-дельта к лучшему кругу в архитектурных заметках"
```
