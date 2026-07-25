# Realtime-слой и топливный стратег (B+C) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Построить надстроечный пакет `realtime/`, который читает живой поток телеметрии iRacing (или проигрывает `.ibt`), детерминированно считает топливо/темп, событийно озвучивает подсказки через существующий LLM-провайдер и отдаёт всё браузеру по SSE и в CLI.

**Architecture:** HTTP-агностичный движок (`engine.py`) крутит цикл чтения из `TelemetrySource` в фоновом потоке, копит `StintState`, гоняет эджевые детекторы и рассылает прорежённые кадры подписчикам (SSE) плюс подсказки (шаблон в M2, LLM в M3). FastAPI и CLI — два драйвера движка. Пакет строго надстроечный, как `ai/` и `webdata/`: ядро (`ingest`/`ibt`) его не импортирует, `pyirsdk` подгружается лениво, LLM идёт через `ai/provider.py` + `ai/config.build_provider` без дубля.

**Tech Stack:** Python ≥3.14, FastAPI + StreamingResponse (SSE), `pyirsdk` (ленивый импорт), numpy, SQLite (длинный лог), Vue 3 без сборки. Тесты — `pytest`, `ReplaySource(synth .ibt)` + `FakeProvider`, без сима и сети.

## Global Constraints

Эти правила действуют во **всех** задачах — копировать в каждую не будем, но нарушать нельзя:

- Python `>=3.14`, менеджер `uv`; новые зависимости идут в `pyproject.toml` + `uv sync` (обновляет `uv.lock`).
- **Инвариант надстроечности:** ядро `iracing_coach.ingest` и `iracing_coach.ibt` не импортируют `realtime`. Проверяется `tests/test_realtime_isolation.py`.
- **Ленивый `pyirsdk`:** модуль `irsdk` импортируется только внутри тела методов `IrsdkSource` (не на импорте `source.py`/пакета). `import iracing_coach.realtime` и `import iracing_coach.api` обязаны проходить **без установленного pyirsdk**.
- **LLM без дубля:** только через `iracing_coach.ai.provider` + `iracing_coach.ai.config.build_provider`. Никаких новых клиентов SDK.
- **C только читает и только советует:** никаких broadcast-команд симу. SDK — на чтение.
- **Числа считает `strategy.py`, LLM их только озвучивает** (аналог `facts.py` vs модель в подсистеме A).
- **Дисциплина миграций (CLAUDE.md):** новая таблица/колонка = новый шаг в `MIGRATIONS` **и** `SCHEMA_VERSION += 1`. Снимок формы внутри шага копируется, а не собирается из `SCHEMA`. Стережёт `test_migrations_end_at_schema_version`.
- **Читающие HTTP-ручки** зовут `db.connect(..., ensure_schema=False)` и `db.check_version` (см. `_conn`/`_open_reading_conn` в `api.py`); схему не создают.
- **Windows:** новые CLI-команды зовут `_use_utf8()` (уже вызывается в `main()`), сообщения по-русски.
- **SSE-кадр:** `data: {json}\n\n`, `json.dumps(..., ensure_ascii=False)` (кириллица) — используем существующий `api._sse`.
- **Границы данных для LLM** пишутся в системный промпт адвайзера **дословно** (см. Task 15): не считай арифметику (числа уже посчитаны — цитируй); трафик/соперники не видны; live-температур шин нет.
- **Каждая задача завершается зелёным `uv run pytest`** для затронутых тестов и коммитом.

**Ключевые типы (определяются в ранних задачах, дальше — по имени):**
- `realtime/source.py`: `Frame` (frozen dataclass), `CHANNELS: tuple[str, ...]`, `frame_from_columns(cols, i) -> Frame`, `TelemetrySource` (Protocol), `ReplaySource`, `IrsdkSource`, `phase_of(flags: int) -> str`.
- `realtime/state.py`: `StintState`.
- `realtime/strategy.py`: `fuel_per_lap`, `laps_of_fuel`, `laps_remaining`, `fuel_to_finish`, `pace_delta`.
- `realtime/events.py`: `Event`, `Detectors`.
- `realtime/channel.py`: `Advice`, `AdviceChannel` (Protocol), `TextChannel`, `NullChannel`.
- `realtime/advisor.py`: `Advisor`, `SYSTEM_PROMPT`, `critical_text`.
- `realtime/engine.py`: `Subscriber`, `Engine`.

---

# Milestone M1 — слой данных (B)

Источник + состояние + движок + `/api/live/*` + карточка `/live` с живыми датчиками + CLI `live`. Без стратегии и LLM.

---

### Task 1: Пакет `realtime/` + зависимость + тест изоляции

**Files:**
- Create: `iracing_coach/realtime/__init__.py`
- Modify: `pyproject.toml` (секция `dependencies`)
- Create: `tests/test_realtime_isolation.py`

**Interfaces:**
- Produces: пакет `iracing_coach.realtime`, импортируемый без `pyirsdk`.

- [ ] **Step 1: Написать тест изоляции**

`tests/test_realtime_isolation.py`:

```python
"""Инвариант ветки: realtime/ — надстройка над ядром, а pyirsdk подгружается лениво.

Проверяем в ПОДПРОЦЕССЕ (чистый sys.modules), по образцу test_webdata_isolation.py:
в общем прогоне pytest модули могли быть импортированы другим тестом, и это
замаскировало бы нарушение.
"""

from __future__ import annotations

import subprocess
import sys


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)


def test_core_import_does_not_pull_realtime_or_irsdk():
    """Импорт ядра разбора не должен тянуть ни realtime/, ни irsdk."""
    r = _run(
        "import iracing_coach.ingest, iracing_coach.ibt, sys; "
        "rt = [m for m in sys.modules if m.startswith('iracing_coach.realtime')]; "
        "assert not rt, rt; "
        "assert 'irsdk' not in sys.modules; "
        "print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_realtime_import_does_not_load_irsdk():
    """Импорт пакета realtime не должен тянуть irsdk (ленив в source.py)."""
    r = _run(
        "import iracing_coach.realtime, sys; "
        "assert 'irsdk' not in sys.modules; print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_api_import_does_not_load_irsdk():
    """Импорт api.py не должен тянуть irsdk на импорте."""
    r = _run(
        "import iracing_coach.api, sys; "
        "assert 'irsdk' not in sys.modules; print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr
```

- [ ] **Step 2: Запустить — должно упасть**

Run: `uv run pytest tests/test_realtime_isolation.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iracing_coach.realtime'`.

- [ ] **Step 3: Создать пакет и добавить зависимость**

`iracing_coach/realtime/__init__.py`:

```python
"""Realtime-слой: живой поток телеметрии, детерминированный стратег, озвучка.

Строго надстроечный пакет, по образцу `ai/` и `webdata/`: ядро (`ingest`, `ibt`)
его не импортирует, `pyirsdk` подгружается лениво изнутри `source.py`, а LLM идёт
через существующий `ai/provider.py` — без дубля кода провайдеров. Живой источник
читает локальную shared memory симулятора и от онлайн-слоя (OAuth) не зависит.
"""
```

В `pyproject.toml`, в список `dependencies`, добавить строку (после `iracingdataapi`):

```toml
    "pyirsdk>=1.3.5",
```

- [ ] **Step 4: Установить и проверить**

Run: `uv sync` затем `uv run pytest tests/test_realtime_isolation.py -v`
Expected: PASS (3 теста). `uv.lock` обновился, `pyirsdk` установлен, но на импорте не грузится.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/realtime/__init__.py pyproject.toml uv.lock tests/test_realtime_isolation.py
git commit -m "feat(realtime): пакет realtime/, зависимость pyirsdk, тест изоляции"
```

---

### Task 2: `source.py` — `Frame`, `TelemetrySource`, `ReplaySource`

**Files:**
- Create: `iracing_coach/realtime/source.py`
- Modify: `tests/conftest.py` (добавить `synth_race_session` + фикстуру `race_ibt`)
- Create: `tests/test_realtime_source.py`

**Interfaces:**
- Consumes: `iracing_coach.ibt.IbtFile`, `tests/conftest.build_ibt`.
- Produces:
  - `Frame` — frozen dataclass с полями: `session_time: float`, `lap: int`, `lap_dist_pct: float`, `lap_completed: int`, `fuel_level: float`, `speed: float`, `on_pit_road: bool`, `track_surface: int`, `session_flags: int`, `session_laps_remain: int`, `session_time_remain: float`, `lap_last_time: float`, `lap_best_time: float`.
  - `CHANNELS: tuple[str, ...]` — имена каналов iRacing.
  - `frame_from_columns(cols: dict[str, np.ndarray], i: int) -> Frame`.
  - `phase_of(flags: int) -> str` → `"green" | "yellow" | "checkered" | "unknown"`.
  - `TelemetrySource` (Protocol): `connected() -> bool`, `frames() -> Iterator[Frame]`.
  - `ReplaySource(path: str | Path, interval_s: float = 0.0)`.

- [ ] **Step 1: Добавить синтетический гоночный `.ibt` в conftest**

В `tests/conftest.py`, после `synth_session` (перед фикстурой `synth_ibt`), добавить:

```python
def synth_race_session(
    laps: int = 5,
    lap_seconds: float = 30.0,
    tick_rate: int = 60,
    fuel_start: float = 50.0,
    fuel_per_lap: float = 5.0,
):
    """Гоночная телеметрия с полным набором каналов realtime-слоя.

    В отличие от `synth_session`, несёт LapCompleted, SessionFlags,
    SessionLapsRemain/SessionTimeRemain и LapBestLapTime — на них стоит стратег.
    Топливо линейно падает на `fuel_per_lap` за круг, темп ровный.
    """
    per_lap = int(lap_seconds * tick_rate)
    total = per_lap * laps
    tick = np.arange(total)

    lap = np.repeat(np.arange(laps, dtype=np.int32), per_lap)
    # LapCompleted инкрементится на линии старт-финиш: на круге k завершено k кругов.
    lap_completed = lap.copy()
    session_time = (tick / tick_rate).astype(np.float64)
    pct = np.tile(np.linspace(0.0, 1.0, per_lap, endpoint=False), laps).astype(np.float32)

    progress = tick / per_lap  # завершённых кругов, дробно
    fuel = (fuel_start - fuel_per_lap * progress).astype(np.float32)

    last = np.zeros(total, dtype=np.float32)
    for index in range(1, laps):
        last[index * per_lap:] = lap_seconds
    best = np.where(last > 0, lap_seconds, 0.0).astype(np.float32)

    laps_remain = (laps - lap).astype(np.int32)
    time_remain = (total / tick_rate - session_time).astype(np.float32)

    return {
        "SessionTime": session_time,
        "Lap": lap,
        "LapDistPct": pct,
        "LapCompleted": lap_completed,
        "FuelLevel": fuel,
        "Speed": np.full(total, 55.0, dtype=np.float32),
        "OnPitRoad": np.zeros(total, dtype=bool),
        "PlayerTrackSurface": np.full(total, 3, dtype=np.int32),
        "SessionFlags": np.full(total, 0x0004, dtype=np.int32),  # зелёный флаг
        "SessionLapsRemain": laps_remain,
        "SessionTimeRemain": time_remain,
        "LapLastLapTime": last,
        "LapBestLapTime": best,
    }


@pytest.fixture
def race_ibt(tmp_path: Path) -> Path:
    return build_ibt(tmp_path / "race.ibt", synth_race_session())
```

> Примечание: `build_ibt`/`_TYPE_CODES` уже поддерживают bool/int32/float32/float64 — новые каналы укладываются без правок сборщика.

- [ ] **Step 2: Написать падающий тест источника**

`tests/test_realtime_source.py`:

```python
"""ReplaySource: проигрывает .ibt как таймированный поток кадров — движок и тесты
работают без сима."""

from __future__ import annotations

from iracing_coach.realtime import source


def test_replay_yields_frame_per_record(race_ibt):
    src = source.ReplaySource(race_ibt, interval_s=0.0)
    frames = list(src.frames())
    # 5 кругов * 30 c * 60 Гц.
    assert len(frames) == 5 * 30 * 60
    assert src.connected() is True


def test_replay_first_and_last_frame_fields(race_ibt):
    frames = list(source.ReplaySource(race_ibt).frames())
    first, last = frames[0], frames[-1]
    assert first.lap == 0
    assert first.fuel_level > last.fuel_level          # топливо падает
    assert first.lap_completed == 0
    assert last.session_flags == 0x0004
    assert first.session_laps_remain == 5


def test_phase_of_decodes_flags():
    assert source.phase_of(0x0004) == "green"
    assert source.phase_of(0x0008) == "yellow"
    assert source.phase_of(0x0001) == "checkered"
    assert source.phase_of(0x0000) == "unknown"
```

- [ ] **Step 3: Запустить — упадёт**

Run: `uv run pytest tests/test_realtime_source.py -v`
Expected: FAIL — `AttributeError: module 'iracing_coach.realtime.source' has no attribute 'ReplaySource'`.

- [ ] **Step 4: Реализовать `source.py` (Frame + Replay + phase)**

`iracing_coach/realtime/source.py`:

```python
"""Абстракция источника телеметрии и её реализации.

`TelemetrySource` даёт движку одно: поток кадров `Frame` (значения нужных каналов
на один тик). Реализации:
- `IrsdkSource` — обёртка над pyirsdk (живой сим), `irsdk` импортируется ЛЕНИВО.
- `ReplaySource` — проигрывает .ibt через `ibt.IbtFile` как таймированный поток;
  те же каналы, что в бою, но из файла — тесты и разработка идут без сима.

Источник ТОЛЬКО читает: broadcast-канала здесь нет и не будет (C советует, не
командует).
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

import numpy as np

from ..ibt import IbtFile

#: Каналы, которые realtime читает из сима/файла. Отсутствующие в конкретном
#: источнике `frame_from_columns` подставляет нулём (см. `_get`).
CHANNELS: tuple[str, ...] = (
    "SessionTime",
    "Lap",
    "LapDistPct",
    "LapCompleted",
    "FuelLevel",
    "Speed",
    "OnPitRoad",
    "PlayerTrackSurface",
    "SessionFlags",
    "SessionLapsRemain",
    "SessionTimeRemain",
    "LapLastLapTime",
    "LapBestLapTime",
)

# Биты SessionFlags iRacing, нужные для грубой фазы сессии.
_FLAG_CHECKERED = 0x0001
_FLAG_GREEN = 0x0004
_FLAG_YELLOW = 0x0008


def phase_of(flags: int) -> str:
    """Грубая фаза сессии из битового поля SessionFlags."""
    flags = int(flags)
    if flags & _FLAG_GREEN:
        return "green"
    if flags & _FLAG_YELLOW:
        return "yellow"
    if flags & _FLAG_CHECKERED:
        return "checkered"
    return "unknown"


@dataclass(frozen=True)
class Frame:
    """Значения каналов на один тик, приведённые к питоновским типам."""

    session_time: float
    lap: int
    lap_dist_pct: float
    lap_completed: int
    fuel_level: float
    speed: float
    on_pit_road: bool
    track_surface: int
    session_flags: int
    session_laps_remain: int
    session_time_remain: float
    lap_last_time: float
    lap_best_time: float


def _get(cols: dict[str, np.ndarray], name: str, i: int, default):
    """Значение канала на индексе `i`, либо дефолт, если канала нет в источнике."""
    arr = cols.get(name)
    return arr[i] if arr is not None else default


def frame_from_columns(cols: dict[str, np.ndarray], i: int) -> Frame:
    """Собрать `Frame` из колоночного чтения .ibt на индексе `i`."""
    return Frame(
        session_time=float(_get(cols, "SessionTime", i, 0.0)),
        lap=int(_get(cols, "Lap", i, 0)),
        lap_dist_pct=float(_get(cols, "LapDistPct", i, 0.0)),
        lap_completed=int(_get(cols, "LapCompleted", i, 0)),
        fuel_level=float(_get(cols, "FuelLevel", i, 0.0)),
        speed=float(_get(cols, "Speed", i, 0.0)),
        on_pit_road=bool(_get(cols, "OnPitRoad", i, False)),
        track_surface=int(_get(cols, "PlayerTrackSurface", i, 3)),
        session_flags=int(_get(cols, "SessionFlags", i, 0)),
        session_laps_remain=int(_get(cols, "SessionLapsRemain", i, -1)),
        session_time_remain=float(_get(cols, "SessionTimeRemain", i, -1.0)),
        lap_last_time=float(_get(cols, "LapLastLapTime", i, 0.0)),
        lap_best_time=float(_get(cols, "LapBestLapTime", i, 0.0)),
    )


@runtime_checkable
class TelemetrySource(Protocol):
    """Что движок ждёт от источника: связь и поток кадров."""

    def connected(self) -> bool: ...

    def frames(self) -> Iterator[Frame]: ...


@dataclass
class ReplaySource:
    """Проигрывает .ibt покадрово. `interval_s=0` — как можно быстрее (тесты);
    положительный интервал эмулирует темп сима для демо."""

    path: str | Path
    interval_s: float = 0.0

    def connected(self) -> bool:
        return Path(self.path).is_file()

    def frames(self) -> Iterator[Frame]:
        with IbtFile(self.path) as fh:
            cols = fh.read(CHANNELS)
            count = len(cols["SessionTime"]) if "SessionTime" in cols else 0
            for i in range(count):
                if self.interval_s:
                    time.sleep(self.interval_s)
                yield frame_from_columns(cols, i)
```

- [ ] **Step 5: Запустить — пройдёт**

Run: `uv run pytest tests/test_realtime_source.py tests/test_realtime_isolation.py -v`
Expected: PASS. Изоляция цела (irsdk по-прежнему не грузится).

- [ ] **Step 6: Commit**

```bash
git add iracing_coach/realtime/source.py tests/conftest.py tests/test_realtime_source.py
git commit -m "feat(realtime): Frame, TelemetrySource и ReplaySource из .ibt"
```

---

### Task 3: `source.py` — `IrsdkSource` (ленивый pyirsdk)

**Files:**
- Modify: `iracing_coach/realtime/source.py`
- Modify: `tests/test_realtime_source.py`

**Interfaces:**
- Produces: `IrsdkSource(poll_hz: float = 60.0)` c `connected() -> bool` и `frames() -> Iterator[Frame]`. `irsdk` импортируется лениво внутри методов.

- [ ] **Step 1: Написать падающий тест (ленивость + отсутствие сима)**

Добавить в `tests/test_realtime_source.py`:

```python
def test_irsdk_source_construction_is_lazy():
    """Конструктор IrsdkSource не должен импортировать irsdk (импорт — в методах)."""
    import sys

    sys.modules.pop("irsdk", None)
    src = source.IrsdkSource()
    assert "irsdk" not in sys.modules  # ещё не звали connected()/frames()
    assert src.poll_hz == 60.0


def test_irsdk_source_not_connected_without_sim(monkeypatch):
    """Без запущенного сима connected() == False, а не исключение."""

    class _FakeIrsdk:
        def startup(self):
            return False

        @property
        def is_initialized(self):
            return False

        @property
        def is_connected(self):
            return False

    fake_module = type("m", (), {"IRSDK": lambda self: _FakeIrsdk()})()
    monkeypatch.setitem(__import__("sys").modules, "irsdk", fake_module)
    assert source.IrsdkSource().connected() is False
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_realtime_source.py -k irsdk -v`
Expected: FAIL — `AttributeError: ... has no attribute 'IrsdkSource'`.

- [ ] **Step 3: Реализовать `IrsdkSource`**

Добавить в конец `iracing_coach/realtime/source.py`:

```python
@dataclass
class IrsdkSource:
    """Живой источник: локальная shared memory симулятора через pyirsdk.

    `irsdk` импортируется ЛЕНИВО (в `_sdk`), чтобы импорт пакета/`api.py` не тянул
    его и не падал там, где сима нет (Инвариант). Источник только читает; частота
    опроса `poll_hz` прорежает 60-Гц буфер до движка.
    """

    poll_hz: float = 60.0
    _ir: object = None

    def _sdk(self):
        if self._ir is None:
            import irsdk  # ленивый импорт: только когда реально идём в сим

            self._ir = irsdk.IRSDK()
        return self._ir

    def connected(self) -> bool:
        ir = self._sdk()
        try:
            ir.startup()
        except Exception:  # noqa: BLE001 — сим не запущен: это не связь, а не сбой кода
            return False
        return bool(getattr(ir, "is_initialized", False) and getattr(ir, "is_connected", False))

    def frames(self) -> Iterator[Frame]:
        ir = self._sdk()
        interval = 1.0 / self.poll_hz if self.poll_hz > 0 else 0.0
        while self.connected():
            ir.freeze_var_buffer_latest()
            cols = {name: [ir[name]] for name in CHANNELS if ir[name] is not None}
            # Один «тик»: индекс 0 в списках длины 1.
            yield frame_from_columns(cols, 0)
            if interval:
                time.sleep(interval)
```

> Примечание: `ir[name]` у pyirsdk возвращает скаляр канала; заворачиваем в список длины 1, чтобы переиспользовать `frame_from_columns`. `freeze_var_buffer_latest()` фиксирует свежий кадр буфера.

- [ ] **Step 4: Запустить — пройдёт**

Run: `uv run pytest tests/test_realtime_source.py tests/test_realtime_isolation.py -v`
Expected: PASS. Тест `test_irsdk_source_construction_is_lazy` подтверждает ленивость; изоляция цела.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/realtime/source.py tests/test_realtime_source.py
git commit -m "feat(realtime): IrsdkSource с ленивым импортом pyirsdk"
```

---

### Task 4: `state.py` — `StintState` (катящаяся история)

**Files:**
- Create: `iracing_coach/realtime/state.py`
- Create: `tests/test_realtime_state.py`

**Interfaces:**
- Consumes: `Frame` из `source.py`.
- Produces: `StintState(avg_laps: int = 3)` со свойствами `fuel_level`, `lap_completed`, `lap_dist_pct`, `on_pit_road`, `track_surface`, `session_flags`, `session_laps_remain`, `session_time_remain`, `last_lap_time`, `best_lap_time`, коллекциями `fuel_used_samples: deque[float]`, `lap_time_samples: deque[float]`, методом `update(frame: Frame) -> None` и `snapshot() -> dict`.

- [ ] **Step 1: Написать падающий тест**

`tests/test_realtime_state.py`:

```python
"""StintState: обновление катящейся истории топлива/темпа по кадрам."""

from __future__ import annotations

from iracing_coach.realtime import source
from iracing_coach.realtime.state import StintState


def _frame(**kw):
    base = dict(
        session_time=0.0, lap=0, lap_dist_pct=0.0, lap_completed=0,
        fuel_level=50.0, speed=55.0, on_pit_road=False, track_surface=3,
        session_flags=0x0004, session_laps_remain=5, session_time_remain=150.0,
        lap_last_time=0.0, lap_best_time=0.0,
    )
    base.update(kw)
    return source.Frame(**base)


def test_records_fuel_used_on_lap_completion():
    st = StintState(avg_laps=3)
    st.update(_frame(lap_completed=0, fuel_level=50.0))
    st.update(_frame(lap_completed=1, fuel_level=45.0, lap_last_time=30.0))
    st.update(_frame(lap_completed=2, fuel_level=41.0, lap_last_time=31.0))
    assert list(st.fuel_used_samples) == [5.0, 4.0]
    assert list(st.lap_time_samples) == [30.0, 31.0]


def test_avg_window_bounds_history():
    st = StintState(avg_laps=2)
    fuels = [50.0, 45.0, 41.0, 38.0]
    for i, fuel in enumerate(fuels):
        st.update(_frame(lap_completed=i, fuel_level=fuel, lap_last_time=30.0 if i else 0.0))
    # Хранится не больше двух последних расходов: 4.0 и 3.0.
    assert list(st.fuel_used_samples) == [4.0, 3.0]


def test_pit_lap_excluded_from_fuel_samples():
    st = StintState()
    st.update(_frame(lap_completed=0, fuel_level=50.0))
    # На круге был пит — расход не репрезентативен, в выборку не идёт.
    st.update(_frame(lap_completed=0, fuel_level=48.0, on_pit_road=True))
    st.update(_frame(lap_completed=1, fuel_level=60.0, lap_last_time=40.0))
    assert list(st.fuel_used_samples) == []


def test_snapshot_exposes_current_fields():
    st = StintState()
    st.update(_frame(fuel_level=42.5, session_laps_remain=7, lap_last_time=29.5,
                     lap_completed=3))
    snap = st.snapshot()
    assert snap["fuel_level"] == 42.5
    assert snap["laps_remain"] == 7
    assert snap["lap_completed"] == 3
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_realtime_state.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iracing_coach.realtime.state'`.

- [ ] **Step 3: Реализовать `state.py`**

`iracing_coach/realtime/state.py`:

```python
"""Состояние стинта: катящаяся история топлива и темпа, текущий прогресс круга.

Обновляется движком по каждому кадру. Расход за круг — дельта `FuelLevel` на
завершении круга; пит-круги и первый (без опорной точки) в выборку не идут, иначе
дозаправка отравит среднее. История ограничена окном `avg_laps` — стратег берёт
именно последние N кругов.
"""

from __future__ import annotations

from collections import deque

from .source import Frame


class StintState:
    def __init__(self, avg_laps: int = 3) -> None:
        self.avg_laps = avg_laps
        self.fuel_used_samples: deque[float] = deque(maxlen=avg_laps)
        self.lap_time_samples: deque[float] = deque(maxlen=avg_laps)

        # Текущие поля (последний кадр).
        self.fuel_level = 0.0
        self.lap_completed = 0
        self.lap_dist_pct = 0.0
        self.on_pit_road = False
        self.track_surface = 3
        self.session_flags = 0
        self.session_laps_remain = -1
        self.session_time_remain = -1.0
        self.last_lap_time = 0.0
        self.best_lap_time = 0.0

        self._seen = False
        self._fuel_at_boundary = 0.0
        self._pit_this_lap = False

    def update(self, frame: Frame) -> None:
        if not self._seen:
            # Первый кадр — только опорная точка, расходу не с чем сравниться.
            self._seen = True
            self._fuel_at_boundary = frame.fuel_level
            self.lap_completed = frame.lap_completed

        if frame.on_pit_road:
            self._pit_this_lap = True

        if frame.lap_completed > self.lap_completed:
            if not self._pit_this_lap:
                used = self._fuel_at_boundary - frame.fuel_level
                if used > 0:
                    self.fuel_used_samples.append(round(used, 6))
                if frame.lap_last_time > 0:
                    self.lap_time_samples.append(round(frame.lap_last_time, 6))
            self._fuel_at_boundary = frame.fuel_level
            self._pit_this_lap = frame.on_pit_road
            self.lap_completed = frame.lap_completed

        self.fuel_level = frame.fuel_level
        self.lap_dist_pct = frame.lap_dist_pct
        self.on_pit_road = frame.on_pit_road
        self.track_surface = frame.track_surface
        self.session_flags = frame.session_flags
        self.session_laps_remain = frame.session_laps_remain
        self.session_time_remain = frame.session_time_remain
        self.last_lap_time = frame.lap_last_time
        self.best_lap_time = frame.lap_best_time

    def snapshot(self) -> dict:
        """Плоский снимок текущих чисел — для телеметрийного кадра и лога."""
        return {
            "fuel_level": self.fuel_level,
            "lap_completed": self.lap_completed,
            "laps_remain": self.session_laps_remain,
            "time_remain": self.session_time_remain,
            "last_lap_time": self.last_lap_time,
            "best_lap_time": self.best_lap_time,
            "on_pit_road": self.on_pit_road,
        }
```

- [ ] **Step 4: Запустить — пройдёт**

Run: `uv run pytest tests/test_realtime_state.py -v`
Expected: PASS (4 теста).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/realtime/state.py tests/test_realtime_state.py
git commit -m "feat(realtime): StintState — катящаяся история топлива и темпа"
```

---

### Task 5: `engine.py` — цикл чтения, подписчики, прорежённая рассылка

**Files:**
- Create: `iracing_coach/realtime/engine.py`
- Create: `tests/test_realtime_engine.py`

**Interfaces:**
- Consumes: `TelemetrySource`, `StintState`, `Frame`, `phase_of`.
- Produces:
  - `Subscriber` — тонкая обёртка над `queue.Queue`; `.put(frame: dict)`, `.get(timeout: float) -> dict` (пробрасывает `queue.Empty`).
  - `Engine(source, *, avg_laps: int = 3, telemetry_hz: float = 10.0)` с методами `subscribe() -> Subscriber`, `unsubscribe(sub) -> None`, `start() -> None` (идемпотентно), `stop() -> None`, атрибутами `state: StintState`, `finished: bool`, и внутренними `_broadcast(frame: dict)`, `_run()`, `_telemetry_frame() -> dict`, `_status_frame() -> dict`.

- [ ] **Step 1: Написать падающий тест**

`tests/test_realtime_engine.py`:

```python
"""Engine: цикл чтения из источника, обновление состояния, рассылка кадров."""

from __future__ import annotations

import queue

from iracing_coach.realtime import source
from iracing_coach.realtime.engine import Engine


def _drain(sub, limit=100000):
    out = []
    while True:
        try:
            out.append(sub.get(timeout=2.0))
        except queue.Empty:
            break
        if out[-1].get("type") == "status" and out[-1].get("phase") == "finished":
            break
        if len(out) >= limit:
            break
    return out


def test_engine_broadcasts_throttled_telemetry_and_finishes(race_ibt):
    eng = Engine(source.ReplaySource(race_ibt, interval_s=0.0), telemetry_hz=10.0)
    sub = eng.subscribe()
    eng.start()
    frames = _drain(sub)

    telemetry = [f for f in frames if f["type"] == "telemetry"]
    # 5 кругов * 30 c = 150 c потока при 10 Гц ⇒ порядка 1500 кадров, но точно
    # МЕНЬШЕ, чем 9000 сырых тиков: прорежение работает.
    assert 0 < len(telemetry) < 5 * 30 * 60
    assert frames[-1] == {"type": "status", "connected": True, "phase": "finished"}
    # Состояние докатилось до конца стинта.
    assert eng.state.lap_completed == 4


def test_engine_telemetry_frame_carries_fuel_and_lap(race_ibt):
    eng = Engine(source.ReplaySource(race_ibt), telemetry_hz=10.0)
    sub = eng.subscribe()
    eng.start()
    telemetry = [f for f in _drain(sub) if f["type"] == "telemetry"]
    assert "fuel" in telemetry[0]
    assert "lap_completed" in telemetry[0]


def test_unsubscribe_stops_delivery(race_ibt):
    eng = Engine(source.ReplaySource(race_ibt))
    sub = eng.subscribe()
    eng.unsubscribe(sub)
    assert sub not in eng._subs
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_realtime_engine.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iracing_coach.realtime.engine'`.

- [ ] **Step 3: Реализовать `engine.py`**

`iracing_coach/realtime/engine.py`:

```python
"""Движок realtime: один цикл чтения на процесс, рассылка кадров подписчикам.

HTTP-агностичен — как `ai/engineer.py` не знает про FastAPI. FastAPI и CLI лишь
драйверы: подписываются на кадры и стартуют движок. Цикл читает источник в
фоновом потоке (источник блокирующий, а состояние копится и без открытого
браузера), обновляет `StintState` и рассылает:
- `telemetry` — прорежённый до `telemetry_hz` снимок датчиков;
- `status` — связь и фаза (в т.ч. финальный `phase="finished"` в конце потока).

Подсказки (шаблонные в M2, LLM в M3) подключатся здесь же, отдельными кадрами.
"""

from __future__ import annotations

import queue
import threading

from .source import TelemetrySource, phase_of
from .state import StintState


class Subscriber:
    """Очередь кадров одного подписчика. Потокобезопасна (thread → SSE-генератор)."""

    def __init__(self) -> None:
        self._q: queue.Queue[dict] = queue.Queue()

    def put(self, frame: dict) -> None:
        self._q.put(frame)

    def get(self, timeout: float) -> dict:
        return self._q.get(timeout=timeout)  # пробрасывает queue.Empty


class Engine:
    def __init__(
        self,
        source: TelemetrySource,
        *,
        avg_laps: int = 3,
        telemetry_hz: float = 10.0,
    ) -> None:
        self.source = source
        self.state = StintState(avg_laps=avg_laps)
        self.telemetry_hz = telemetry_hz
        self.finished = False

        self._subs: set[Subscriber] = set()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # -- подписка -------------------------------------------------------

    def subscribe(self) -> Subscriber:
        sub = Subscriber()
        with self._lock:
            self._subs.add(sub)
        return sub

    def unsubscribe(self, sub: Subscriber) -> None:
        with self._lock:
            self._subs.discard(sub)

    def _broadcast(self, frame: dict) -> None:
        with self._lock:
            targets = list(self._subs)
        for sub in targets:
            sub.put(frame)

    # -- жизненный цикл -------------------------------------------------

    def start(self) -> None:
        """Поднять цикл чтения. Идемпотентно: второй вызов ничего не делает."""
        with self._lock:
            if self._thread is not None:
                return
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        last_push = -1.0
        interval = 1.0 / self.telemetry_hz if self.telemetry_hz > 0 else 0.0
        for frame in self.source.frames():
            if self._stop.is_set():
                break
            self.state.update(frame)
            if interval <= 0 or frame.session_time - last_push >= interval:
                self._broadcast(self._telemetry_frame())
                last_push = frame.session_time
        self.finished = True
        self._broadcast(self._status_frame(phase="finished"))

    # -- кадры ----------------------------------------------------------

    def _telemetry_frame(self) -> dict:
        """Прорежённый снимок датчиков. В M2 сюда добавятся числа стратегии."""
        snap = self.state.snapshot()
        return {
            "type": "telemetry",
            "fuel": snap["fuel_level"],
            "lap_completed": snap["lap_completed"],
            "laps_remain": snap["laps_remain"],
            "last_lap_time": snap["last_lap_time"],
            "best_lap_time": snap["best_lap_time"],
            "on_pit_road": snap["on_pit_road"],
        }

    def _status_frame(self, phase: str | None = None) -> dict:
        return {
            "type": "status",
            "connected": self.source.connected(),
            "phase": phase if phase is not None else phase_of(self.state.session_flags),
        }
```

- [ ] **Step 4: Запустить — пройдёт**

Run: `uv run pytest tests/test_realtime_engine.py -v`
Expected: PASS (3 теста).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/realtime/engine.py tests/test_realtime_engine.py
git commit -m "feat(realtime): Engine — цикл чтения, подписчики, прорежённая рассылка"
```

---

### Task 6: `/api/live/*` + SSE

**Files:**
- Modify: `iracing_coach/api.py`
- Create: `tests/test_live_api.py`

**Interfaces:**
- Consumes: `realtime.engine.Engine`, `realtime.source.IrsdkSource`, `api._sse`.
- Produces:
  - Модульные: `_live: Engine | None`, `_live_lock`, `_get_live_engine() -> Engine`, `reset_live_engine() -> None` (для тестов).
  - Ручки: `GET /api/live/status`, `GET /api/live/stream`, страница `GET /live`.

- [ ] **Step 1: Написать падающий тест**

`tests/test_live_api.py`:

```python
"""Ручки /api/live/*: SSE-поток телеметрии и статус, на ReplaySource без сима."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from iracing_coach import api
from iracing_coach.realtime import source
from iracing_coach.realtime.engine import Engine


def _install_replay(race_ibt):
    """Подменить живой движок на реплей: тест идёт без сима."""
    api.reset_live_engine()
    api._live = Engine(source.ReplaySource(race_ibt, interval_s=0.0), telemetry_hz=10.0)
    return api._live


def _sse_frames(text: str) -> list[dict]:
    return [
        json.loads(line[5:].strip())
        for line in text.splitlines()
        if line.startswith("data:")
    ]


def test_live_stream_delivers_telemetry_and_finishes(race_ibt):
    _install_replay(race_ibt)
    client = TestClient(api.app)
    with client.stream("GET", "/api/live/stream") as r:
        assert r.status_code == 200
        body = "".join(chunk for chunk in r.iter_text())
    frames = _sse_frames(body)
    assert any(f["type"] == "telemetry" for f in frames)
    assert frames[-1]["type"] == "status" and frames[-1]["phase"] == "finished"
    api.reset_live_engine()


def test_live_status_reports_connection(race_ibt):
    _install_replay(race_ibt)
    client = TestClient(api.app)
    r = client.get("/api/live/status")
    assert r.status_code == 200
    body = r.json()
    assert body["connected"] is True
    assert "phase" in body and "active" in body
    api.reset_live_engine()


def test_live_page_served():
    client = TestClient(api.app)
    r = client.get("/live")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_live_api.py -v`
Expected: FAIL — `AttributeError: module 'iracing_coach.api' has no attribute 'reset_live_engine'` (и 404 на ручках).

- [ ] **Step 3: Реализовать ручки в `api.py`**

В `iracing_coach/api.py` добавить импорты (рядом с прочими `from .`):

```python
import asyncio
import queue
import threading

from .realtime import source as live_source
from .realtime.engine import Engine
```

Затем добавить секцию (например, после ИИ-инженера, перед `# -- настройки`):

```python
# -- живая телеметрия (realtime) ---------------------------------------------
#
# Движок — один экземпляр на процесс, HTTP-агностичен: поднимается по первой
# подписке и живёт в фоне (стинт копится и без открытой вкладки). Ручки только
# подписываются. Источник по умолчанию — живой сим (IrsdkSource); тесты
# подменяют `_live` реплеем через `reset_live_engine`. irsdk грузится лениво
# внутри IrsdkSource — импорт этого модуля SDK не тянет (Инвариант).

_live: Engine | None = None
_live_lock = threading.Lock()


def _get_live_engine() -> Engine:
    """Живой движок процесса, поднятый по первой подписке."""
    global _live
    with _live_lock:
        if _live is None:
            _live = Engine(live_source.IrsdkSource())
    return _live


def reset_live_engine() -> None:
    """Сбросить движок (для тестов и переинициализации)."""
    global _live
    with _live_lock:
        if _live is not None:
            _live.stop()
        _live = None


@app.get("/api/live/status")
def live_status() -> dict:
    """Подключён ли сим, фаза сессии, активен ли движок. Фронт решает, что рисовать."""
    eng = _get_live_engine()
    frame = eng._status_frame()
    frame["active"] = eng._thread is not None and not eng.finished
    return frame


async def _live_stream_gen(eng: Engine, sub) -> AsyncIterator[str]:
    """Дренит очередь подписчика в SSE-кадры. Блокирующий `get` уводим в поток,
    чтобы не морозить event loop; на финальном статусе закрываемся."""
    try:
        while True:
            try:
                frame = await asyncio.to_thread(sub.get, 1.0)
            except queue.Empty:
                if eng.finished:
                    break
                continue
            yield _sse(frame)
            if frame.get("type") == "status" and frame.get("phase") == "finished":
                break
    finally:
        eng.unsubscribe(sub)


@app.get("/api/live/stream")
def live_stream() -> StreamingResponse:
    """SSE: прорежённые кадры телеметрии + статус. Подписка ДО старта — кадры не
    теряются; старт идемпотентен."""
    eng = _get_live_engine()
    sub = eng.subscribe()
    eng.start()
    return StreamingResponse(_live_stream_gen(eng, sub), media_type="text/event-stream")


@app.get("/live")
def live_page() -> FileResponse:
    """Страница живой телеметрии. Открывается без учётки — realtime account-free."""
    return FileResponse(WEB_DIR / "live.html")
```

> Примечание: `AsyncIterator` уже импортирован в `api.py` (`from collections.abc import AsyncIterator, Iterator`). `_get_live_engine` конструирует `IrsdkSource`, но его конструктор SDK не импортирует (Task 3) — импорт api.py остаётся чистым.

- [ ] **Step 4: Заглушка страницы, чтобы `/live` отдавал файл**

Создать `web/live.html` с минимумом (полноценная вёрстка — Task 8):

```html
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Live</title></head>
<body><div id="app">live</div></body></html>
```

- [ ] **Step 5: Запустить — пройдёт**

Run: `uv run pytest tests/test_live_api.py tests/test_realtime_isolation.py -v`
Expected: PASS. Изоляция цела (`test_api_import_does_not_load_irsdk`).

- [ ] **Step 6: Commit**

```bash
git add iracing_coach/api.py web/live.html tests/test_live_api.py
git commit -m "feat(realtime): ручки /api/live/status и /api/live/stream (SSE) + маршрут /live"
```

---

### Task 7: CLI `live` (headless, `--replay`)

**Files:**
- Modify: `iracing_coach/cli.py`
- Create: `tests/test_cli_live.py`

**Interfaces:**
- Consumes: `realtime.engine.Engine`, `realtime.source.ReplaySource`/`IrsdkSource`.
- Produces: `cmd_live(args) -> int`; подкоманда `live` c аргументом `--replay <path.ibt>`.

- [ ] **Step 1: Написать падающий тест**

`tests/test_cli_live.py`:

```python
"""CLI live: headless-прогон движка, печать телеметрии/статуса в stdout."""

from __future__ import annotations

from iracing_coach import cli


def test_live_replay_prints_telemetry_and_finishes(race_ibt, capsys):
    rc = cli.main(["live", "--replay", str(race_ibt)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "топливо" in out          # хотя бы один телеметрийный кадр напечатан
    assert "стинт завершён" in out   # финальный статус


def test_live_without_replay_and_no_sim_reports_gracefully(capsys, monkeypatch):
    # Источник не подключён (сима нет) → корректное сообщение, код 1, не трейсбек.
    from iracing_coach.realtime import source

    monkeypatch.setattr(source.IrsdkSource, "connected", lambda self: False)
    rc = cli.main(["live"])
    assert rc == 1
    assert "сим не запущен" in capsys.readouterr().err
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_cli_live.py -v`
Expected: FAIL — `argparse` не знает подкоманду `live` (SystemExit) / `cmd_live` нет.

- [ ] **Step 3: Реализовать `cmd_live` + парсер**

В `iracing_coach/cli.py` добавить функцию (например, после `cmd_engineer`):

```python
def cmd_live(args: argparse.Namespace) -> int:
    """Живой стратег headless: гоняет тот же движок, печатает подсказки в stdout.

    `--replay <path.ibt>` проигрывает файл (разработка/демо без сима); без него —
    живой сим через IrsdkSource. Account-free, как весь локальный CLI. Голос
    подключится позже тем же AdviceChannel.
    """
    from .realtime import source as live_source
    from .realtime.engine import Engine

    if args.replay:
        src = live_source.ReplaySource(args.replay, interval_s=args.interval)
    else:
        src = live_source.IrsdkSource()
        if not src.connected():
            print("сим не запущен — нечего слушать (или укажи --replay)", file=sys.stderr)
            return 1

    eng = Engine(src)
    sub = eng.subscribe()
    eng.start()
    while True:
        try:
            frame = sub.get(timeout=5.0)
        except Exception:  # noqa: BLE001 — таймаут очереди: живой поток мог замолчать
            if eng.finished:
                break
            continue
        if frame["type"] == "telemetry":
            print(
                f"топливо {frame['fuel']:.1f} л | круг {frame['lap_completed']}"
                f" | осталось {frame['laps_remain']}"
                f" | последний {frame['last_lap_time']:.3f}"
            )
        elif frame["type"] == "advice":
            print(f"  » {frame['text']}")
        elif frame["type"] == "status" and frame.get("phase") == "finished":
            print("стинт завершён")
            break
    return 0
```

В `build_parser()` добавить подкоманду (перед `return parser`):

```python
    live = sub.add_parser("live", help="живой топливный стратег (сим или --replay)")
    live.add_argument("--replay", default=None, help="проиграть .ibt вместо живого сима")
    live.add_argument(
        "--interval", type=float, default=0.0,
        help="пауза между кадрами реплея, с (0 — максимально быстро)",
    )
    live.set_defaults(func=cmd_live)
```

- [ ] **Step 4: Запустить — пройдёт**

Run: `uv run pytest tests/test_cli_live.py -v`
Expected: PASS (2 теста).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/cli.py tests/test_cli_live.py
git commit -m "feat(realtime): CLI live (--replay) — headless-прогон движка"
```

---

### Task 8: Фронт `/live` + оживление карточки на `index.html`

**Files:**
- Create (перезаписать заглушку): `web/live.html`
- Modify: `web/index.html:372-377` (карточка `card-soon` → ссылка `/live`)

**Interfaces:**
- Consumes: `GET /api/live/status`, `GET /api/live/stream` (SSE-кадры `telemetry`/`status`; `advice` появится в M2).

- [ ] **Step 1: Написать `web/live.html`**

Мини-приложение Vue без сборки — тот же локальный `vue.global.prod.js`, ассеты абсолютными путями, поток через `fetch`+`ReadableStream` с проверкой `response.ok` (образец — `streamEngineer` в `analysis.html`). Полный файл:

```html
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Live Telemetry — iRacing Coach</title>
<link rel="stylesheet" href="/static/fonts.css">
<style>
  :root { --bg:#0a0a0a; --ink:#f2f2f2; --ink-dim:#9c9c9c;
          --display:'Rajdhani','Segoe UI Semibold',sans-serif;
          --body:'Barlow Semi Condensed','Segoe UI',sans-serif; }
  * { margin:0; padding:0; box-sizing:border-box; }
  body { background:var(--bg); color:var(--ink); font-family:var(--body); padding:32px; }
  h1 { font-family:var(--display); font-weight:700; letter-spacing:4px;
       text-transform:uppercase; font-size:28px; margin-bottom:8px; }
  .status { font-size:14px; color:var(--ink-dim); margin-bottom:24px; }
  .status.bad { color:#ff8a8a; }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
          gap:16px; max-width:760px; margin-bottom:32px; }
  .tile { border:1px solid rgba(255,255,255,.16); border-radius:14px; padding:18px 20px;
          background:linear-gradient(135deg,rgba(255,255,255,.07),rgba(255,255,255,.02)); }
  .tile .k { font-family:var(--display); font-size:12px; letter-spacing:2px;
             text-transform:uppercase; color:var(--ink-dim); }
  .tile .v { font-family:var(--display); font-weight:700; font-size:30px; margin-top:6px; }
  .feed { max-width:760px; }
  .feed h2 { font-family:var(--display); letter-spacing:3px; text-transform:uppercase;
             font-size:15px; color:var(--ink-dim); margin-bottom:12px; }
  .advice { border-left:3px solid #7bd; padding:10px 14px; margin-bottom:10px;
            background:rgba(255,255,255,.04); border-radius:0 8px 8px 0; }
  a { color:var(--ink-dim); }
</style>
</head>
<body>
<div id="app">
  <h1>Live Telemetry</h1>
  <div class="status" :class="{ bad: !connected }">{{ statusLine }}</div>

  <div class="grid">
    <div class="tile"><div class="k">Fuel</div><div class="v">{{ fmt(fuel, 1) }} л</div></div>
    <div class="tile"><div class="k">Laps left (fuel)</div><div class="v">{{ fmt(lapsOfFuel, 1) }}</div></div>
    <div class="tile"><div class="k">Laps to end</div><div class="v">{{ lapsRemain ?? '—' }}</div></div>
    <div class="tile"><div class="k">Last lap</div><div class="v">{{ fmt(lastLap, 3) }}</div></div>
    <div class="tile"><div class="k">Delta</div><div class="v">{{ fmt(paceDelta, 3) }}</div></div>
  </div>

  <div class="feed">
    <h2>Инженер</h2>
    <div v-if="!advice.length" class="status">Пока тихо — подсказки появятся по ходу стинта.</div>
    <div v-for="(a, i) in advice" :key="i" class="advice">{{ a }}</div>
  </div>

  <p style="margin-top:32px"><a href="/">&larr; На главную</a></p>
</div>
<script src="/static/vendor/vue.global.prod.js"></script>
<script>
  const { createApp } = Vue;
  createApp({
    data() {
      return { connected:false, phase:'', active:false,
               fuel:null, lapsOfFuel:null, lapsRemain:null, lastLap:null,
               paceDelta:null, advice:[] };
    },
    computed: {
      statusLine() {
        if (!this.connected) return 'Сим не запущен — жду подключения.';
        return `Подключено · фаза: ${this.phase || '—'}`;
      },
    },
    async mounted() {
      try {
        const s = await fetch('/api/live/status');
        if (s.ok) { const b = await s.json(); this.connected = b.connected; this.phase = b.phase; }
      } catch (e) { /* статус необязателен для старта потока */ }
      this.stream();
    },
    methods: {
      fmt(v, d) { return (v === null || v === undefined) ? '—' : Number(v).toFixed(d); },
      applyFrame(f) {
        if (f.type === 'telemetry') {
          this.fuel = f.fuel; this.lapsRemain = f.laps_remain; this.lastLap = f.last_lap_time;
          if (f.laps_of_fuel !== undefined) this.lapsOfFuel = f.laps_of_fuel;
          if (f.pace_delta !== undefined) this.paceDelta = f.pace_delta;
        } else if (f.type === 'advice') {
          this.advice.unshift(f.text);
        } else if (f.type === 'status') {
          this.connected = f.connected; this.phase = f.phase;
        }
      },
      async stream() {
        const r = await fetch('/api/live/stream');
        if (!r.ok) { this.connected = false; return; }
        const reader = r.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream:true });
          let sep;
          while ((sep = buffer.indexOf('\n\n')) >= 0) {
            const frame = buffer.slice(0, sep);
            buffer = buffer.slice(sep + 2);
            const line = frame.split('\n').find((l) => l.startsWith('data:'));
            if (line) this.applyFrame(JSON.parse(line.slice(5).trim()));
          }
        }
      },
    },
  }).mount('#app');
</script>
</body>
</html>
```

- [ ] **Step 2: Оживить карточку в `index.html`**

В `web/index.html` заменить блок `card-soon` (строки ~373-377) на рабочую ссылку:

```html
      <a class="card" href="/live">
        <div class="card-eyebrow"><span class="card-dot" style="background:#7bd"></span><span>Live</span></div>
        <div class="card-title">Live Telemetry</div>
        <div class="card-note">Real-time fuel, pace &amp; strategist calls while you drive</div>
      </a>
```

(Комментарий-объяснение над HTML-комментарием `<!-- Живой ветки в бэкенде пока нет ... -->` в шапке файла тоже убрать/поправить: realtime-слой теперь есть.)

- [ ] **Step 3: Проверить маршрут (тест уже есть)**

Run: `uv run pytest tests/test_live_api.py::test_live_page_served -v`
Expected: PASS — `/live` отдаёт HTML.

- [ ] **Step 4: Ручная проверка в браузере (preview)**

Запустить сервер (`.claude/launch.json`, конфиг `coach`) и открыть `/live`; убедиться: страница грузится, статус-строка честно показывает «Сим не запущен» при отсутствии сима, консоль без ошибок (внешних запросов нет — ассеты локальные).

- [ ] **Step 5: Commit**

```bash
git add web/live.html web/index.html
git commit -m "feat(realtime): страница /live с живыми датчиками, оживлена карточка на index"
```

---

# Milestone M2 — детерминированный стратег (C-ядро)

`strategy.py` (топливо + темп), `events.py` (эджевые детекторы), шаблонные алерты в `TextChannel`, лента подсказок на `/live`, таблица `live_advice` + миграция. Всё ещё без LLM.

---

### Task 9: `strategy.py` — чистые функции чисел

**Files:**
- Create: `iracing_coach/realtime/strategy.py`
- Create: `tests/test_realtime_strategy.py`

**Interfaces:**
- Consumes: `StintState`.
- Produces (все возвращают `float | None`; `None` — данных ещё мало):
  - `fuel_per_lap(state) -> float | None`
  - `laps_of_fuel(state) -> float | None`
  - `laps_remaining(state) -> float | None`
  - `fuel_to_finish(state, margin_laps: float = 1.0) -> float | None`
  - `pace_delta(state) -> float | None`

- [ ] **Step 1: Написать падающий тест**

`tests/test_realtime_strategy.py`:

```python
"""strategy.py: чистые функции чисел из StintState. LLM их не считает."""

from __future__ import annotations

import math

from iracing_coach.realtime import strategy
from iracing_coach.realtime.state import StintState


def _state(fuel_used, lap_times, *, fuel_level, laps_remain=-1, time_remain=-1.0,
           last_lap=0.0, best_lap=0.0):
    st = StintState(avg_laps=5)
    for u in fuel_used:
        st.fuel_used_samples.append(u)
    for t in lap_times:
        st.lap_time_samples.append(t)
    st.fuel_level = fuel_level
    st.session_laps_remain = laps_remain
    st.session_time_remain = time_remain
    st.last_lap_time = last_lap
    st.best_lap_time = best_lap
    return st


def test_fuel_per_lap_is_mean_of_samples():
    st = _state([5.0, 4.0, 3.0], [], fuel_level=40.0)
    assert strategy.fuel_per_lap(st) == 4.0


def test_fuel_per_lap_none_without_samples():
    assert strategy.fuel_per_lap(_state([], [], fuel_level=40.0)) is None


def test_laps_of_fuel():
    st = _state([4.0], [], fuel_level=20.0)
    assert strategy.laps_of_fuel(st) == 5.0


def test_laps_remaining_prefers_lap_counter():
    st = _state([4.0], [30.0], fuel_level=20.0, laps_remain=8, time_remain=999.0)
    assert strategy.laps_remaining(st) == 8.0


def test_laps_remaining_falls_back_to_time_over_pace():
    st = _state([4.0], [30.0], fuel_level=20.0, laps_remain=-1, time_remain=150.0)
    assert strategy.laps_remaining(st) == 5.0


def test_fuel_to_finish_with_margin():
    # Осталось 8 кругов, расход 4 л, запас 1 круг ⇒ нужно 9*4=36 л; в баке 20 ⇒ долить 16.
    st = _state([4.0], [30.0], fuel_level=20.0, laps_remain=8)
    assert strategy.fuel_to_finish(st, margin_laps=1.0) == 16.0


def test_fuel_to_finish_zero_when_enough():
    st = _state([4.0], [30.0], fuel_level=60.0, laps_remain=8)
    assert strategy.fuel_to_finish(st, margin_laps=1.0) == 0.0


def test_pace_delta():
    st = _state([], [], fuel_level=40.0, last_lap=31.2, best_lap=30.0)
    assert math.isclose(strategy.pace_delta(st), 1.2, abs_tol=1e-9)
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_realtime_strategy.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iracing_coach.realtime.strategy'`.

- [ ] **Step 3: Реализовать `strategy.py`**

`iracing_coach/realtime/strategy.py`:

```python
"""Чистые функции чисел стинта — единственная дорога к цифрам стратегии.

Realtime-аналог `metrics/` + `facts.py`: LLM здесь ничего не считает, он только
озвучивает то, что вернули эти функции. Каждая честно отдаёт `None`, когда данных
ещё мало (нет ни одного завершённого чистого круга) — озвучивать нечего, а не
показывать ноль.
"""

from __future__ import annotations

from .state import StintState


def fuel_per_lap(state: StintState) -> float | None:
    """Катящееся среднее расхода за круг по последним N чистым кругам."""
    samples = state.fuel_used_samples
    if not samples:
        return None
    return sum(samples) / len(samples)


def _mean_lap_time(state: StintState) -> float | None:
    samples = state.lap_time_samples
    if not samples:
        return None
    return sum(samples) / len(samples)


def laps_of_fuel(state: StintState) -> float | None:
    """Сколько кругов проедем на текущем остатке: уровень / расход."""
    per_lap = fuel_per_lap(state)
    if per_lap is None or per_lap <= 0:
        return None
    return state.fuel_level / per_lap


def laps_remaining(state: StintState) -> float | None:
    """Кругов до конца: из счётчика кругов, иначе из остатка времени / средний темп."""
    if state.session_laps_remain is not None and state.session_laps_remain >= 0:
        return float(state.session_laps_remain)
    mean = _mean_lap_time(state)
    if mean is None or mean <= 0 or state.session_time_remain < 0:
        return None
    return state.session_time_remain / mean


def fuel_to_finish(state: StintState, margin_laps: float = 1.0) -> float | None:
    """Сколько долить, чтобы дойти до конца с запасом `margin_laps` кругов.

    Согласуется с логикой Auto Fuel — это совет, не команда. Хватает — 0.
    """
    per_lap = fuel_per_lap(state)
    remaining = laps_remaining(state)
    if per_lap is None or remaining is None:
        return None
    need = (remaining + margin_laps) * per_lap
    return max(0.0, need - state.fuel_level)


def pace_delta(state: StintState) -> float | None:
    """Дельта последнего круга к лучшему (с). Плюс — медленнее."""
    if state.last_lap_time <= 0 or state.best_lap_time <= 0:
        return None
    return state.last_lap_time - state.best_lap_time
```

- [ ] **Step 4: Запустить — пройдёт**

Run: `uv run pytest tests/test_realtime_strategy.py -v`
Expected: PASS (8 тестов).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/realtime/strategy.py tests/test_realtime_strategy.py
git commit -m "feat(realtime): strategy.py — топливо и темп чистыми функциями"
```

---

### Task 10: Параметры стратегии в настройках

**Files:**
- Modify: `iracing_coach/settings.py` (поля `AppSettings`)
- Modify: `tests/test_settings.py` (тест дефолтов)

**Interfaces:**
- Consumes: `settings.AppSettings`.
- Produces: поля `live_fuel_avg_laps: int = 3`, `live_fuel_margin_laps: float = 1.0` в `AppSettings` (читаются CLI/движком; в HTTP-теле настроек не выставляются — MVP).

- [ ] **Step 1: Написать падающий тест**

Добавить в `tests/test_settings.py`:

```python
def test_live_strategy_defaults():
    from iracing_coach.settings import AppSettings

    s = AppSettings()
    assert s.live_fuel_avg_laps == 3
    assert s.live_fuel_margin_laps == 1.0


def test_live_strategy_fields_round_trip(tmp_path):
    from iracing_coach import settings as app_settings

    path = tmp_path / "settings.json"
    app_settings.save(app_settings.AppSettings(live_fuel_avg_laps=5,
                                               live_fuel_margin_laps=2.0), path)
    loaded = app_settings.load(path)
    assert loaded.live_fuel_avg_laps == 5
    assert loaded.live_fuel_margin_laps == 2.0
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_settings.py -k live_strategy -v`
Expected: FAIL — `AttributeError: 'AppSettings' object has no attribute 'live_fuel_avg_laps'`.

- [ ] **Step 3: Добавить поля в `AppSettings`**

В `iracing_coach/settings.py`, в конец dataclass `AppSettings` (после `iracing_refresh_expires_at`):

```python
    #: Realtime-стратег: окно усреднения расхода топлива (последние N кругов).
    live_fuel_avg_laps: int = 3
    #: Realtime-стратег: запас топлива в кругах, с которым планируем дойти до конца.
    live_fuel_margin_laps: float = 1.0
```

> `load()` уже фильтрует по известным полям (`known = {f.name for f in fields(...)}`) — новые поля подхватятся без правок парсера; старые `settings.json` без них получат дефолты.

- [ ] **Step 4: Запустить — пройдёт**

Run: `uv run pytest tests/test_settings.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/settings.py tests/test_settings.py
git commit -m "feat(realtime): параметры стратегии (окно расхода, запас) в настройках"
```

---

### Task 11: `events.py` — эджевые детекторы

**Files:**
- Create: `iracing_coach/realtime/events.py`
- Create: `tests/test_realtime_events.py`

**Interfaces:**
- Consumes: `StintState`, `strategy`.
- Produces:
  - `Event` — frozen dataclass: `name: str`, `snapshot: dict`.
  - `Detectors(margin_laps: float = 1.0)` с методом `poll(state: StintState) -> list[Event]`. Каждый детектор эджевый (хранит «уже сообщал») и с анти-дребезгом. Имена событий: `lap_completed`, `fuel_marginal`, `flag_change`, `off_track`.

- [ ] **Step 1: Написать падающий тест**

`tests/test_realtime_events.py`:

```python
"""events.py: эджевые детекторы — срабатывают на переходе и ровно один раз."""

from __future__ import annotations

from iracing_coach.realtime.events import Detectors, Event
from iracing_coach.realtime.state import StintState


def _state(**kw):
    st = StintState(avg_laps=5)
    st.fuel_level = kw.get("fuel_level", 40.0)
    st.lap_completed = kw.get("lap_completed", 0)
    st.session_laps_remain = kw.get("laps_remain", 10)
    st.session_flags = kw.get("flags", 0x0004)
    st.track_surface = kw.get("surface", 3)
    for u in kw.get("fuel_used", []):
        st.fuel_used_samples.append(u)
    return st


def test_lap_completed_fires_once_per_lap():
    det = Detectors()
    s1 = _state(lap_completed=1)
    s0 = _state(lap_completed=1)
    assert any(e.name == "lap_completed" for e in det.poll(s1))
    # Тот же счётчик — второй раз не сработает.
    assert not any(e.name == "lap_completed" for e in det.poll(s0))


def test_fuel_marginal_fires_on_threshold_crossing_only_once():
    det = Detectors(margin_laps=1.0)
    # Хватает на 3 круга (12 л / 4 л), до конца 10 ⇒ впритык.
    marginal = _state(fuel_used=[4.0], fuel_level=12.0, laps_remain=10)
    fired = [e for e in det.poll(marginal) if e.name == "fuel_marginal"]
    assert len(fired) == 1
    # Ещё хуже, но событие уже сообщено — молчим.
    worse = _state(fuel_used=[4.0], fuel_level=8.0, laps_remain=10)
    assert not any(e.name == "fuel_marginal" for e in det.poll(worse))


def test_fuel_marginal_silent_when_plenty():
    det = Detectors()
    plenty = _state(fuel_used=[4.0], fuel_level=80.0, laps_remain=10)
    assert not any(e.name == "fuel_marginal" for e in det.poll(plenty))


def test_flag_change_fires_on_phase_transition():
    det = Detectors()
    det.poll(_state(flags=0x0004))               # зелёный — засев
    fired = det.poll(_state(flags=0x0008))       # жёлтый
    assert any(e.name == "flag_change" for e in fired)


def test_off_track_fires_when_leaving_surface():
    det = Detectors()
    det.poll(_state(surface=3))
    assert any(e.name == "off_track" for e in det.poll(_state(surface=0)))


def test_event_snapshot_is_dict():
    det = Detectors()
    events = det.poll(_state(lap_completed=1))
    assert isinstance(events[0], Event)
    assert isinstance(events[0].snapshot, dict)
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_realtime_events.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iracing_coach.realtime.events'`.

- [ ] **Step 3: Реализовать `events.py`**

`iracing_coach/realtime/events.py`:

```python
"""Детекторы событий: эджевые предикаты на переходах состояния.

Триггер LLM/озвучки — по событиям, не по расписанию (бережёт токены, не
тарахтит). Каждый детектор превращает уровневое условие в эджевое: хранит, о чём
уже сообщал, и молчит, пока условие не сбросится и не возникнет заново. Снимок
чисел кладётся в событие — из него собирается и подсказка, и лог для обучения.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import strategy
from .source import phase_of
from .state import StintState


@dataclass(frozen=True)
class Event:
    name: str
    snapshot: dict


def _snapshot(state: StintState) -> dict:
    snap = state.snapshot()
    snap["fuel_per_lap"] = strategy.fuel_per_lap(state)
    snap["laps_of_fuel"] = strategy.laps_of_fuel(state)
    snap["laps_remaining"] = strategy.laps_remaining(state)
    snap["pace_delta"] = strategy.pace_delta(state)
    return snap


class Detectors:
    """Набор эджевых детекторов с общим анти-дребезгом состояния."""

    def __init__(self, margin_laps: float = 1.0) -> None:
        self.margin_laps = margin_laps
        self._last_lap_completed: int | None = None
        self._fuel_marginal_reported = False
        self._last_phase: str | None = None
        self._off_track_reported = False

    def poll(self, state: StintState) -> list[Event]:
        events: list[Event] = []

        # Круг закрыт.
        if self._last_lap_completed is None:
            self._last_lap_completed = state.lap_completed
        elif state.lap_completed > self._last_lap_completed:
            self._last_lap_completed = state.lap_completed
            events.append(Event("lap_completed", _snapshot(state)))

        # Топливо впритык: хватает не больше, чем на оставшиеся круги + запас.
        of_fuel = strategy.laps_of_fuel(state)
        remaining = strategy.laps_remaining(state)
        if of_fuel is not None and remaining is not None:
            marginal = of_fuel < remaining + self.margin_laps
            if marginal and not self._fuel_marginal_reported:
                self._fuel_marginal_reported = True
                events.append(Event("fuel_marginal", _snapshot(state)))
            elif not marginal:
                self._fuel_marginal_reported = False  # условие ушло — можно снова

        # Смена фазы (флаг).
        phase = phase_of(state.session_flags)
        if self._last_phase is None:
            self._last_phase = phase
        elif phase != self._last_phase:
            self._last_phase = phase
            events.append(Event("flag_change", {**_snapshot(state), "phase": phase}))

        # Сход с трассы (PlayerTrackSurface != 3 — на трассе).
        off = state.track_surface != 3
        if off and not self._off_track_reported:
            self._off_track_reported = True
            events.append(Event("off_track", _snapshot(state)))
        elif not off:
            self._off_track_reported = False

        return events
```

- [ ] **Step 4: Запустить — пройдёт**

Run: `uv run pytest tests/test_realtime_events.py -v`
Expected: PASS (6 тестов).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/realtime/events.py tests/test_realtime_events.py
git commit -m "feat(realtime): events.py — эджевые детекторы с анти-дребезгом"
```

---

### Task 12: Таблица `live_advice` + миграция (SCHEMA_VERSION 5→6)

**Files:**
- Modify: `iracing_coach/db.py` (`SCHEMA`, `SCHEMA_VERSION`, `MIGRATIONS`, шаг `_add_live_advice`)
- Modify: `tests/test_migrations.py` (тест на новую таблицу)

**Interfaces:**
- Produces: таблица `live_advice(id, session_ref, event, snapshot, text, created_at)` в `SCHEMA`; шаг миграции `(6, ..., _add_live_advice)`; `SCHEMA_VERSION == 6`.

- [ ] **Step 1: Написать падающий тест**

Добавить в `tests/test_migrations.py`:

```python
def test_v5_database_gains_live_advice_table(tmp_path):
    """v5 → v6: таблица live_advice создаётся, версия доходит до текущей."""
    path = tmp_path / "v5.db"
    conn = db.connect(path)  # свежая БД сразу на SCHEMA_VERSION
    conn.execute("PRAGMA user_version = 5")  # откатываем метку версии на v5
    conn.execute("DROP TABLE IF EXISTS live_advice")
    conn.commit()
    conn.close()

    conn = db.connect(path)  # повторное подключение мигрирует до текущей
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(live_advice)")}
    assert {"id", "event", "snapshot", "text", "created_at"} <= cols
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    conn.close()
```

> `test_migrations_end_at_schema_version` (уже в файле) начнёт падать, пока не добавлен шаг `(6, ...)` — это и есть страж забытого бампа.

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_migrations.py -k "live_advice or end_at_schema" -v`
Expected: FAIL — таблицы нет / `versions[-1] (5) != SCHEMA_VERSION`.

- [ ] **Step 3: Добавить таблицу, шаг миграции и бамп версии**

В `iracing_coach/db.py`:

1) В `SCHEMA`, перед блоком `CREATE INDEX ...`, добавить:

```sql
-- Лог событий-подсказок realtime-стратега для обучения локальной модели: снимок
-- ситуации (числа стратегии + тип события) → текст подсказки → (позже) исход.
-- Производная таблица (лог), пилотского в ней нет — миграция её просто создаёт.
CREATE TABLE IF NOT EXISTS live_advice (
    id          INTEGER PRIMARY KEY,
    session_ref TEXT NOT NULL DEFAULT '',
    event       TEXT NOT NULL,
    snapshot    TEXT NOT NULL DEFAULT '',
    text        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
```

2) Бампнуть версию:

```python
SCHEMA_VERSION = 6
```

3) Добавить снимок формы и шаг (после `_add_webdata_tables`, перед `MIGRATIONS`):

```python
# Форма таблицы realtime-лога на версии 6. Снимок скопирован, а не собран из
# `SCHEMA`, по той же причине, что и предыдущие шаги.
_LIVE_ADVICE_V6 = """
CREATE TABLE IF NOT EXISTS live_advice (
    id          INTEGER PRIMARY KEY,
    session_ref TEXT NOT NULL DEFAULT '',
    event       TEXT NOT NULL,
    snapshot    TEXT NOT NULL DEFAULT '',
    text        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def _add_live_advice(conn: sqlite3.Connection) -> None:
    """v5 -> v6: лог подсказок realtime-стратега.

    Новая таблица создаётся штатно (`CREATE TABLE IF NOT EXISTS`), данные не
    трогаются. Таблица производная — наполнит её движок по ходу стинта.
    """
    conn.executescript(_LIVE_ADVICE_V6)
```

4) Добавить шаг в `MIGRATIONS` (последним):

```python
    (6, "лог подсказок realtime-стратега: live_advice", _add_live_advice),
```

- [ ] **Step 4: Запустить — пройдёт**

Run: `uv run pytest tests/test_migrations.py -v`
Expected: PASS, включая `test_migrations_end_at_schema_version` и новый тест.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/db.py tests/test_migrations.py
git commit -m "feat(realtime): таблица live_advice, миграция v5→v6"
```

---

### Task 13: `channel.py` + шаблонные подсказки в движке

**Files:**
- Create: `iracing_coach/realtime/channel.py`
- Modify: `iracing_coach/realtime/engine.py` (детекторы + шаблонная озвучка + broadcast advice)
- Create: `tests/test_realtime_channel.py`
- Modify: `tests/test_realtime_engine.py` (событие → advice-кадр)

**Interfaces:**
- Consumes: `Event`, `strategy`, `Detectors`, sqlite connection.
- Produces:
  - `Advice` — frozen dataclass: `event: str`, `text: str`, `snapshot: dict`.
  - `AdviceChannel` (Protocol): `deliver(advice: Advice) -> None`.
  - `TextChannel(conn, session_ref: str = "")` — пишет `Advice` в `live_advice`.
  - `NullChannel` — ничего не делает (движок без БД, тесты).
  - `template_text(event: Event) -> str` — шаблонная реплика из чисел снимка.
  - `Engine(..., channel: AdviceChannel | None = None, margin_laps: float = 1.0)`; движок на каждое событие: `_broadcast({"type":"advice", ...})` + `channel.deliver(...)`.

> Разделение обязанностей: SSE-текст в браузер — это встроенный транспорт движка (`_broadcast`), а `AdviceChannel` — точка подключения ВНЕБРАУЗЕРНОЙ доставки: `TextChannel` пишет в лог сейчас, `VoiceChannel` (M4) озвучит позже тем же `deliver`. Так «text→SSE + лог» из спеки распадается на две честные роли.

- [ ] **Step 1: Написать падающий тест канала**

`tests/test_realtime_channel.py`:

```python
"""channel.py: шаблонные реплики и запись подсказок в live_advice."""

from __future__ import annotations

from iracing_coach import db
from iracing_coach.realtime.channel import Advice, TextChannel, template_text
from iracing_coach.realtime.events import Event


def test_template_fuel_marginal_mentions_numbers():
    ev = Event("fuel_marginal", {
        "laps_of_fuel": 8.0, "laps_remaining": 11.0, "fuel_per_lap": 2.6,
    })
    text = template_text(ev)
    assert "8" in text and "11" in text


def test_template_lap_completed_reports_pace():
    ev = Event("lap_completed", {"last_lap_time": 31.2, "pace_delta": 1.2})
    assert "31.2" in template_text(ev) or "1.2" in template_text(ev)


def test_text_channel_persists_to_live_advice(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    ch = TextChannel(conn, session_ref="replay:demo")
    ch.deliver(Advice(event="fuel_marginal", text="долить 14 л", snapshot={"a": 1}))
    rows = conn.execute("SELECT event, text, session_ref FROM live_advice").fetchall()
    assert len(rows) == 1
    assert rows[0]["event"] == "fuel_marginal"
    assert rows[0]["text"] == "долить 14 л"
    assert rows[0]["session_ref"] == "replay:demo"
    conn.close()
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_realtime_channel.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iracing_coach.realtime.channel'`.

- [ ] **Step 3: Реализовать `channel.py`**

`iracing_coach/realtime/channel.py`:

```python
"""Канал доставки подсказок и шаблонные реплики.

`AdviceChannel` — точка подключения внебраузерной доставки: `TextChannel` пишет
подсказку в `live_advice` (лог для обучения локальной модели), `VoiceChannel`
(M4) озвучит её тем же интерфейсом `deliver`. SSE-текст в браузер идёт отдельно —
это встроенный транспорт движка (`Engine._broadcast`).

`template_text` даёт детерминированную реплику из уже посчитанных чисел — без
LLM. В M3 движок для большинства событий заменит её на генерацию адвайзера, но
жёстко-критичное (сухой бак вот-вот) останется на шаблоне: мгновенно и без риска
задержки.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .events import Event


@dataclass(frozen=True)
class Advice:
    event: str
    text: str
    snapshot: dict


@runtime_checkable
class AdviceChannel(Protocol):
    def deliver(self, advice: Advice) -> None: ...


class NullChannel:
    """Ничего не доставляет — движок без БД (CLI-реплей без записи) и тесты."""

    def deliver(self, advice: Advice) -> None:  # noqa: D401 — намеренно пусто
        return None


class TextChannel:
    """Пишет подсказку в `live_advice`. `session_ref` — метка источника стинта."""

    def __init__(self, conn: sqlite3.Connection, session_ref: str = "") -> None:
        self._conn = conn
        self._session_ref = session_ref

    def deliver(self, advice: Advice) -> None:
        self._conn.execute(
            "INSERT INTO live_advice (session_ref, event, snapshot, text)"
            " VALUES (?, ?, ?, ?)",
            (
                self._session_ref,
                advice.event,
                json.dumps(advice.snapshot, ensure_ascii=False),
                advice.text,
            ),
        )
        self._conn.commit()


def _num(value, digits: int = 1) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def template_text(event: Event) -> str:
    """Детерминированная реплика радио-инженера из чисел снимка события."""
    s = event.snapshot
    if event.name == "fuel_marginal":
        return (
            f"Топлива на {_num(s.get('laps_of_fuel'))} кругов,"
            f" до конца {_num(s.get('laps_remaining'))} — топливо впритык, готовь пит."
        )
    if event.name == "lap_completed":
        return (
            f"Круг {_num(s.get('last_lap_time'), 3)},"
            f" дельта {_num(s.get('pace_delta'), 3)}."
        )
    if event.name == "flag_change":
        return f"Флаг: {s.get('phase', '—')}."
    if event.name == "off_track":
        return "Сход с трассы — аккуратно возвращайся."
    return event.name
```

- [ ] **Step 4: Подключить детекторы и озвучку в движок**

В `iracing_coach/realtime/engine.py`:

1) Импорты (вверху, к существующим):

```python
from .channel import Advice, AdviceChannel, NullChannel, template_text
from .events import Detectors
```

2) Расширить конструктор `Engine.__init__` — добавить параметры и поля (после `telemetry_hz`):

```python
        channel: AdviceChannel | None = None,
        margin_laps: float = 1.0,
```

и в теле, после `self.state = ...`:

```python
        self.channel: AdviceChannel = channel if channel is not None else NullChannel()
        self.detectors = Detectors(margin_laps=margin_laps)
```

3) В `_run`, внутри цикла, после `self.state.update(frame)` и перед прорежённой рассылкой телеметрии, добавить обработку событий:

```python
            for event in self.detectors.poll(self.state):
                self._emit_advice(event)
```

4) Добавить метод озвучки (рядом с `_telemetry_frame`):

```python
    def _emit_advice(self, event) -> None:
        """Событие → шаблонная реплика: кадр в SSE (браузер) + доставка в канал (лог)."""
        text = template_text(event)
        self._broadcast({"type": "advice", "event": event.name, "text": text})
        self.channel.deliver(Advice(event=event.name, text=text, snapshot=event.snapshot))
```

- [ ] **Step 5: Дописать тест движка на advice-кадр**

Добавить в `tests/test_realtime_engine.py`:

```python
def test_engine_emits_advice_frames(race_ibt):
    from iracing_coach.realtime.engine import Engine

    eng = Engine(source.ReplaySource(race_ibt, interval_s=0.0), telemetry_hz=10.0)
    sub = eng.subscribe()
    eng.start()
    frames = _drain(sub)
    advice = [f for f in frames if f["type"] == "advice"]
    # За 5 кругов детектор lap_completed сработает несколько раз.
    assert any(a["event"] == "lap_completed" for a in advice)
```

- [ ] **Step 6: Запустить — пройдёт**

Run: `uv run pytest tests/test_realtime_channel.py tests/test_realtime_engine.py -v`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add iracing_coach/realtime/channel.py iracing_coach/realtime/engine.py tests/test_realtime_channel.py tests/test_realtime_engine.py
git commit -m "feat(realtime): AdviceChannel/TextChannel и шаблонная озвучка событий в движке"
```

---

### Task 14: Числа стратегии в телеметрийном кадре + лента подсказок на `/live`

**Files:**
- Modify: `iracing_coach/realtime/engine.py` (`_telemetry_frame` — добавить числа стратегии)
- Modify: `tests/test_realtime_engine.py` (проверка новых полей)
- Modify: `iracing_coach/api.py` (движок реплея/лайва получает `TextChannel` — лог; `session_ref`)

**Interfaces:**
- Consumes: `strategy`, `TextChannel`.
- Produces: телеметрийный кадр с полями `fuel_per_lap`, `laps_of_fuel`, `pace_delta` (в дополнение к M1). Фронт `/live` уже читает `laps_of_fuel`/`pace_delta`/`advice` (Task 8) — новых правок фронта не требуется.

- [ ] **Step 1: Написать падающий тест**

Добавить в `tests/test_realtime_engine.py`:

```python
def test_telemetry_frame_carries_strategy_numbers(race_ibt):
    from iracing_coach.realtime.engine import Engine

    eng = Engine(source.ReplaySource(race_ibt, interval_s=0.0), telemetry_hz=5.0)
    sub = eng.subscribe()
    eng.start()
    telemetry = [f for f in _drain(sub) if f["type"] == "telemetry"]
    # К концу стинта набраны круги ⇒ появляются числа стратегии (не None).
    assert any(f.get("laps_of_fuel") is not None for f in telemetry)
    assert any(f.get("fuel_per_lap") is not None for f in telemetry)
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_realtime_engine.py -k strategy_numbers -v`
Expected: FAIL — ключей `laps_of_fuel`/`fuel_per_lap` в кадре нет.

- [ ] **Step 3: Дополнить `_telemetry_frame` числами стратегии**

В `iracing_coach/realtime/engine.py` добавить импорт:

```python
from . import strategy
```

и переписать `_telemetry_frame`:

```python
    def _telemetry_frame(self) -> dict:
        """Прорежённый снимок датчиков плюс числа стратегии (их считает strategy.py)."""
        snap = self.state.snapshot()
        return {
            "type": "telemetry",
            "fuel": snap["fuel_level"],
            "lap_completed": snap["lap_completed"],
            "laps_remain": snap["laps_remain"],
            "last_lap_time": snap["last_lap_time"],
            "best_lap_time": snap["best_lap_time"],
            "on_pit_road": snap["on_pit_road"],
            "fuel_per_lap": strategy.fuel_per_lap(self.state),
            "laps_of_fuel": strategy.laps_of_fuel(self.state),
            "pace_delta": strategy.pace_delta(self.state),
        }
```

- [ ] **Step 4: Подключить `TextChannel` к живому движку в api.py**

В `iracing_coach/api.py`, в `_get_live_engine`, дать движку канал-лог. Заменить конструкцию движка:

```python
        if _live is None:
            conn = db.connect(db.DEFAULT_DB_PATH, ensure_schema=False, check_same_thread=False)
            from .realtime.channel import TextChannel

            _live = Engine(
                live_source.IrsdkSource(),
                channel=TextChannel(conn, session_ref="live"),
            )
```

> Соединение открывается один раз на живой движок (`check_same_thread=False` — пишет фоновый поток), закрывать его на каждый запрос не нужно: движок живёт весь процесс. Схему не создаём (`ensure_schema=False`); таблица `live_advice` уже есть после миграции CLI. В тестах `_live` подменяется реплеем без канала — запись в БД в SSE-тестах не участвует.

- [ ] **Step 5: Запустить — пройдёт**

Run: `uv run pytest tests/test_realtime_engine.py tests/test_live_api.py -v`
Expected: PASS.

- [ ] **Step 6: Ручная проверка `/live` (preview)**

Прогнать `uv run iracing-coach live --replay <любой .ibt> --interval 0.05` и/или открыть `/live` при активном реплей-движке: плитки Fuel/Laps left/Delta заполняются, лента «Инженер» набирает шаблонные подсказки.

- [ ] **Step 7: Commit**

```bash
git add iracing_coach/realtime/engine.py iracing_coach/api.py tests/test_realtime_engine.py
git commit -m "feat(realtime): числа стратегии в SSE-кадре, лог подсказок живого движка"
```

---

# Milestone M3 — LLM-озвучка (C-голос текстом)

`advisor.py` поверх событий через существующий провайдер, реплики в стиле радио-инженера, логирование в `live_advice`.

---

### Task 15: `advisor.py` — озвучка события через провайдер

**Files:**
- Create: `iracing_coach/realtime/advisor.py`
- Create: `tests/test_realtime_advisor.py`

**Interfaces:**
- Consumes: `ai.provider` (`LlmProvider`, `Message`, `TextChunk`), `Event`.
- Produces:
  - `SYSTEM_PROMPT: str` — с дословными границами данных (не считай арифметику; трафик/соперники не видны; live-температур шин нет).
  - `critical_text(event: Event) -> str | None` — жёстко-критичный шаблон мимо LLM (сухой бак вот-вот), иначе `None`.
  - `Advisor(provider: LlmProvider)` с методом `compose(event: Event) -> str` (одна короткая генерация, `provider.stream(...)` дренится в строку).

- [ ] **Step 1: Написать падающий тест**

`tests/test_realtime_advisor.py`:

```python
"""advisor.py: событие → короткая реплика через провайдера (FakeProvider, без сети)."""

from __future__ import annotations

from iracing_coach.ai.provider import FakeProvider, TextChunk
from iracing_coach.realtime.advisor import Advisor, SYSTEM_PROMPT, critical_text
from iracing_coach.realtime.events import Event


def test_compose_drains_provider_into_string():
    provider = FakeProvider(script=[[TextChunk("Топлива на 8 кругов, "), TextChunk("долить 14 л")]])
    advisor = Advisor(provider)
    ev = Event("fuel_marginal", {"laps_of_fuel": 8.0, "laps_remaining": 11.0,
                                 "fuel_per_lap": 2.6})
    assert advisor.compose(ev) == "Топлива на 8 кругов, долить 14 л"


def test_compose_passes_system_prompt_and_numbers():
    provider = FakeProvider(script=[[TextChunk("ок")]])
    advisor = Advisor(provider)
    advisor.compose(Event("lap_completed", {"last_lap_time": 31.2, "pace_delta": 1.2}))
    # Провайдера позвали с системным промптом-границами и с числами в user-сообщении.
    system_seen = provider.seen  # список историй сообщений
    assert system_seen, "провайдер не был вызван"
    user_text = provider.seen[0][0].text
    assert "31.2" in user_text or "1.2" in user_text


def test_system_prompt_states_hard_boundaries():
    assert "не считай" in SYSTEM_PROMPT.lower() or "не вычисляй" in SYSTEM_PROMPT.lower()
    assert "шин" in SYSTEM_PROMPT.lower()      # нет live-температур шин
    assert "трафик" in SYSTEM_PROMPT.lower()   # трафик/соперники не видны


def test_critical_text_fires_only_when_dry_imminent():
    dry = Event("fuel_marginal", {"laps_of_fuel": 0.6, "laps_remaining": 5.0})
    assert critical_text(dry) is not None
    ok = Event("fuel_marginal", {"laps_of_fuel": 6.0, "laps_remaining": 5.0})
    assert critical_text(ok) is None
    assert critical_text(Event("lap_completed", {})) is None
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_realtime_advisor.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'iracing_coach.realtime.advisor'`.

- [ ] **Step 3: Реализовать `advisor.py`**

`iracing_coach/realtime/advisor.py`:

```python
"""Адвайзер: событие + числа стратегии → короткая реплика радио-инженера.

LLM здесь ничего не считает — числа уже посчитал `strategy.py`, адвайзер их только
озвучивает (аналог `facts.py` vs модель в подсистеме A). Одна короткая генерация
на событие через существующий провайдер (`ai/provider.py`), без инструментов и
многораундового цикла — дубля кода провайдеров нет.

Границы данных записаны в системный промпт ДОСЛОВНО: незаписанное модель заполнит
уверенной выдумкой — режим отказа, снаружи неотличимый от компетентности.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..ai.provider import LlmProvider, Message, TextChunk
from .events import Event

SYSTEM_PROMPT = """\
Ты — гоночный инженер на радио. Коротко, по делу, как в эфире: одна-две фразы.

Жёсткие границы, нарушать нельзя:

1. Не считай арифметику и не вычисляй. Все числа (расход, кругов до сухого, до
   конца, сколько долить, дельта) уже посчитаны на бэкенде — цитируй их, не
   пересчитывай.
2. Трафик и соперники тебе не видны. Массивов по машинам в данных нет — про
   позицию, отрывы и «держи место» не говори.
3. Живых температур и износа шин у тебя нет (обновляются только на пит-стопе).
   Шинных советов по текущим температурам не давай.
4. Ты советуешь, а не командуешь. Заправку выполняет пилот (Auto Fuel) — ты
   называешь, сколько долить, но пит не «включаешь».

Отвечай по-русски, коротко, со ссылкой на числа.\
"""

#: Ниже этого остатка (в кругах) — жёстко-критично: реплика идёт шаблоном мимо
#: LLM, мгновенно и без риска задержки генерации.
_CRITICAL_LAPS_OF_FUEL = 1.0


def critical_text(event: Event) -> str | None:
    """Шаблон для жёстко-критичного (сухой бак вот-вот), иначе None."""
    if event.name != "fuel_marginal":
        return None
    of_fuel = event.snapshot.get("laps_of_fuel")
    if of_fuel is not None and of_fuel < _CRITICAL_LAPS_OF_FUEL:
        return f"Топливо на нуле — меньше круга ({of_fuel:.1f}). Пит немедленно."
    return None


def _prompt(event: Event) -> str:
    """Компактный снимок ситуации для модели: тип события + числа стратегии."""
    lines = [f"Событие: {event.name}."]
    for key, value in event.snapshot.items():
        if value is None:
            continue
        lines.append(f"{key} = {value}")
    lines.append("Дай короткую реплику инженера по этой ситуации.")
    return "\n".join(lines)


@dataclass
class Advisor:
    provider: LlmProvider

    def compose(self, event: Event) -> str:
        """Одна короткая генерация: стрим провайдера дренится в строку."""
        parts: list[str] = []
        for chunk in self.provider.stream(SYSTEM_PROMPT, [Message(role="user", text=_prompt(event))], ()):
            if isinstance(chunk, TextChunk):
                parts.append(chunk.text)
        return "".join(parts).strip()
```

- [ ] **Step 4: Запустить — пройдёт**

Run: `uv run pytest tests/test_realtime_advisor.py -v`
Expected: PASS (4 теста).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/realtime/advisor.py tests/test_realtime_advisor.py
git commit -m "feat(realtime): advisor.py — озвучка события одной генерацией провайдера"
```

---

### Task 16: Адвайзер в движке (отдельная задача, счётчик актуальности, критичное — шаблоном)

**Files:**
- Modify: `iracing_coach/realtime/engine.py` (`Engine` принимает `advisor`, озвучка вне цикла чтения)
- Modify: `tests/test_realtime_engine.py` (LLM-подсказка через FakeProvider)

**Interfaces:**
- Consumes: `Advisor`, `critical_text`, `concurrent.futures`.
- Produces: `Engine(..., advisor: Advisor | None = None)`. При событии: жёстко-критичное → `critical_text` немедленно (шаблон); иначе, если `advisor` задан → генерация в отдельном воркере, устаревшая генерация отбрасывается по счётчику; иначе → `template_text` (M2-поведение).

- [ ] **Step 1: Написать падающий тест**

Добавить в `tests/test_realtime_engine.py`:

```python
def test_engine_uses_advisor_for_advice(race_ibt):
    from iracing_coach.ai.provider import FakeProvider, TextChunk
    from iracing_coach.realtime.advisor import Advisor
    from iracing_coach.realtime.engine import Engine

    # Провайдер отвечает на каждый вызов одинаково — детерминированно.
    provider = FakeProvider(script=[[TextChunk("реплика инженера")] for _ in range(100)])
    eng = Engine(
        source.ReplaySource(race_ibt, interval_s=0.0),
        telemetry_hz=10.0,
        advisor=Advisor(provider),
    )
    sub = eng.subscribe()
    eng.start()
    advice = [f for f in _drain(sub) if f["type"] == "advice"]
    assert any(a["text"] == "реплика инженера" for a in advice)
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_realtime_engine.py -k advisor -v`
Expected: FAIL — `Engine.__init__` не принимает `advisor` (или подсказки остаются шаблонными).

- [ ] **Step 3: Подключить адвайзер в движок**

В `iracing_coach/realtime/engine.py`:

1) Импорты:

```python
from concurrent.futures import ThreadPoolExecutor

from .advisor import Advisor, critical_text
```

2) Конструктор — параметр и поля (после `margin_laps`):

```python
        advisor: Advisor | None = None,
```

в теле (после `self.detectors = ...`):

```python
        self.advisor = advisor
        self._advice_seq = 0
        self._llm_pool = ThreadPoolExecutor(max_workers=1) if advisor is not None else None
```

3) Переписать `_emit_advice`, чтобы развести критичное / LLM / шаблон:

```python
    def _emit_advice(self, event) -> None:
        """Озвучка события. Критичное — шаблоном мгновенно; иначе LLM вне цикла
        чтения (устаревшая генерация отбрасывается по счётчику); без адвайзера —
        детерминированный шаблон (M2)."""
        forced = critical_text(event) if self.advisor is not None else None
        if forced is not None:
            self._deliver(event, forced)
            return
        if self.advisor is None or self._llm_pool is None:
            self._deliver(event, template_text(event))
            return

        self._advice_seq += 1
        seq = self._advice_seq
        self._llm_pool.submit(self._compose_async, event, seq)

    def _compose_async(self, event, seq: int) -> None:
        """Генерация в воркере: пока модель думает, цикл чтения продолжает опрос.
        Ответ по устаревшему событию (пришло новое) отбрасывается."""
        try:
            text = self.advisor.compose(event)
        except Exception:  # noqa: BLE001 — сбой провайдера не должен ронять цикл чтения
            text = template_text(event)
        if seq != self._advice_seq:
            return  # устарело — новое событие уже в работе
        self._deliver(event, text)

    def _deliver(self, event, text: str) -> None:
        self._broadcast({"type": "advice", "event": event.name, "text": text})
        self.channel.deliver(Advice(event=event.name, text=text, snapshot=event.snapshot))
```

> Примечание: `_deliver` заменяет прежнюю прямую рассылку внутри `_emit_advice`. Проверь, что старое тело `_emit_advice` из Task 13 полностью заменено этим блоком.

4) В `stop()` — погасить пул, если он есть:

```python
    def stop(self) -> None:
        self._stop.set()
        if self._llm_pool is not None:
            self._llm_pool.shutdown(wait=False)
```

- [ ] **Step 4: Запустить — пройдёт**

Run: `uv run pytest tests/test_realtime_engine.py -v`
Expected: PASS, включая `test_engine_uses_advisor_for_advice` и прежние (`test_engine_emits_advice_frames` теперь идёт без адвайзера — шаблон).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/realtime/engine.py tests/test_realtime_engine.py
git commit -m "feat(realtime): адвайзер в движке — LLM вне цикла, счётчик актуальности, критичное шаблоном"
```

---

### Task 17: Собрать движок с адвайзером в api.py и CLI

**Files:**
- Modify: `iracing_coach/api.py` (живой движок получает `Advisor`, если провайдер настроен)
- Modify: `iracing_coach/cli.py` (`live` — флаг `--advisor` / провайдер по ai.toml)
- Create: `tests/test_live_api_advisor.py`
- Modify: `tests/test_cli_live.py` (реплей с адвайзером через FakeProvider)

**Interfaces:**
- Consumes: `ai.config` (`load`, `build_provider`), `Advisor`.
- Produces: `_build_advisor() -> Advisor | None` в `api.py` (собирает провайдера, если `ai.toml` есть; иначе `None` — движок остаётся на шаблонах); в CLI `cmd_live` собирает адвайзер аналогично, ошибки провайдера деградируют в шаблон.

- [ ] **Step 1: Написать падающий тест api**

`tests/test_live_api_advisor.py`:

```python
"""Живой движок с адвайзером: подсказки идут через провайдера (FakeProvider)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from iracing_coach import api
from iracing_coach.ai.provider import FakeProvider, TextChunk
from iracing_coach.realtime import source
from iracing_coach.realtime.advisor import Advisor
from iracing_coach.realtime.engine import Engine


def _sse_frames(text):
    return [json.loads(l[5:].strip()) for l in text.splitlines() if l.startswith("data:")]


def test_live_stream_advice_from_advisor(race_ibt):
    api.reset_live_engine()
    provider = FakeProvider(script=[[TextChunk("пит в окне")] for _ in range(100)])
    api._live = Engine(
        source.ReplaySource(race_ibt, interval_s=0.0),
        telemetry_hz=10.0,
        advisor=Advisor(provider),
    )
    client = TestClient(api.app)
    with client.stream("GET", "/api/live/stream") as r:
        body = "".join(r.iter_text())
    advice = [f for f in _sse_frames(body) if f["type"] == "advice"]
    assert any(a["text"] == "пит в окне" for a in advice)
    api.reset_live_engine()
```

- [ ] **Step 2: Запустить — упадёт**

Run: `uv run pytest tests/test_live_api_advisor.py -v`
Expected: FAIL — движок собран без адвайзера (тест сам инжектит, поэтому этот тест может пройти и до правок api; тогда сначала проверь, что падает CLI-тест ниже). Реальная цель шага 3 — чтобы **живой** `_get_live_engine` подключал адвайзера по `ai.toml`.

> Если тест выше проходит сразу (инъекция движка), добавь проверку сборки живого движка:

```python
def test_live_engine_gets_advisor_when_provider_configured(tmp_path, monkeypatch, fake_keyring):
    from iracing_coach.ai import config as ai_config

    api.reset_live_engine()
    ai_config.set_api_key("anthropic", "k")
    monkeypatch.setattr(ai_config, "load",
                        lambda *a, **k: ai_config.AiConfig(kind="anthropic", model="m"))
    # build_provider не должен реально ходить в сеть — подменяем фейком.
    monkeypatch.setattr(ai_config, "build_provider",
                        lambda *a, **k: FakeProvider(script=[[TextChunk("ok")]]))
    eng = api._get_live_engine()
    assert eng.advisor is not None
    api.reset_live_engine()
```

- [ ] **Step 3: Собрать адвайзера в `_get_live_engine`**

В `iracing_coach/api.py` добавить хелпер и использовать его:

```python
def _build_advisor():
    """Адвайзер для живого движка, если провайдер настроен; иначе None (шаблоны).

    Ошибку конфигурации/сборки глушим в None: realtime обязан работать и без LLM
    (детерминированный стратег — самостоятельная ценность)."""
    from .realtime.advisor import Advisor

    try:
        cfg = ai_config.load()
        if cfg is None:
            return None
        return Advisor(ai_config.build_provider(cfg))
    except ProviderError:
        return None
```

И в `_get_live_engine`, при создании движка, передать адвайзера:

```python
            _live = Engine(
                live_source.IrsdkSource(),
                channel=TextChannel(conn, session_ref="live"),
                advisor=_build_advisor(),
            )
```

- [ ] **Step 4: CLI — адвайзер в `cmd_live`**

В `iracing_coach/cli.py`, в `cmd_live`, перед созданием `Engine`, собрать адвайзера (деградация в шаблон при отсутствии/ошибке провайдера):

```python
    advisor = None
    if args.advisor:
        from .ai import config as ai_config
        from .ai.provider import ProviderError
        from .realtime.advisor import Advisor

        try:
            cfg = ai_config.load()
            if cfg is not None:
                advisor = Advisor(ai_config.build_provider(cfg))
            else:
                print("провайдер не настроен (ai.toml) — иду на шаблонах", file=sys.stderr)
        except ProviderError as exc:
            print(f"провайдер недоступен ({exc}) — иду на шаблонах", file=sys.stderr)

    eng = Engine(src, advisor=advisor)
```

(заменяет прежнюю строку `eng = Engine(src)`).

И добавить флаг в парсер `live`:

```python
    live.add_argument("--advisor", action="store_true",
                      help="озвучивать подсказки LLM (нужен ai.toml); без флага — шаблоны")
```

- [ ] **Step 5: Дописать CLI-тест с адвайзером**

Добавить в `tests/test_cli_live.py`:

```python
def test_live_replay_with_advisor_uses_provider(race_ibt, capsys, monkeypatch):
    from iracing_coach.ai import config as ai_config
    from iracing_coach.ai.provider import FakeProvider, TextChunk

    monkeypatch.setattr(ai_config, "load",
                        lambda *a, **k: ai_config.AiConfig(kind="anthropic", model="m"))
    monkeypatch.setattr(
        ai_config, "build_provider",
        lambda *a, **k: FakeProvider(script=[[TextChunk("реплика")] for _ in range(200)]),
    )
    rc = cli.main(["live", "--replay", str(race_ibt), "--advisor"])
    assert rc == 0
    assert "реплика" in capsys.readouterr().out
```

- [ ] **Step 6: Запустить — пройдёт**

Run: `uv run pytest tests/test_live_api_advisor.py tests/test_cli_live.py -v`
Expected: PASS.

- [ ] **Step 7: Полный прогон и commit**

Run: `uv run pytest`
Expected: PASS (вся сюита, включая изоляцию и миграции).

```bash
git add iracing_coach/api.py iracing_coach/cli.py tests/test_live_api_advisor.py tests/test_cli_live.py
git commit -m "feat(realtime): подключить адвайзера к живому движку (api) и CLI live --advisor"
```

---

## Итоговая проверка (после всех задач)

- [ ] `uv run pytest` — вся сюита зелёная.
- [ ] Изоляция: `uv run python -c "import iracing_coach.ingest, iracing_coach.ibt, sys; assert 'irsdk' not in sys.modules and not [m for m in sys.modules if m.startswith('iracing_coach.realtime')]"` — ок.
- [ ] `uv run python -c "import iracing_coach.api, sys; assert 'irsdk' not in sys.modules"` — ок.
- [ ] Обновить `CLAUDE.md`: добавить раздел про `realtime/` (по образцу разделов `ai/`, `webdata/`) и команду `iracing-coach live` в список команд. *(Не критично для работы кода — сделать отдельным коммитом `docs`.)*

---

## Self-Review

**Spec coverage:**
- Источник `pyirsdk` in-process, ленивый → Task 1, 3. ✓
- `ReplaySource` из `.ibt` → Task 2. ✓
- Движок HTTP-агностичный, один на процесс, по первой подписке → Task 5, 6. ✓
- `/api/live/status` + `/api/live/stream` (SSE-кадры telemetry/advice/status/error) → Task 6, 13, 14. ✓ *(кадр `error` — существующий приём `_sse({"type":"error"})`; в live-стриме отдельного отказа пока нет, добавится при реальном сбое источника — покрыто общим паттерном.)*
- Карточка `/live`, оживление index → Task 8. ✓
- CLI `live --replay`, account-free, `_use_utf8` → Task 7, 17. ✓
- `strategy.py` (fuel_per_lap, laps_of_fuel, laps_remaining, fuel_to_finish, pace_delta) → Task 9. ✓
- Параметры в settings.json → Task 10. ✓
- `events.py` эджевые детекторы (lap_completed, fuel_marginal, flag_change, off_track) → Task 11. ✓ *(`pit_window` из таблицы спеки не выделен отдельным детектором: в MVP он совпадает с `fuel_marginal` по сути — «остатка хватает впритык». Отмечено сознательно как упрощение MVP; отдельный детектор — лёгкое добавление позже.)*
- `channel.py` AdviceChannel/TextChannel + шаблоны → Task 13. ✓
- `live_advice` + миграция v5→v6 → Task 12. ✓
- `advisor.py` через `ai/provider`+`build_provider`, без инструментов, границы дословно → Task 15. ✓
- Адвайзер вне цикла чтения, счётчик актуальности, критичное шаблоном → Task 16. ✓
- Логирование в `live_advice` → Task 13 (TextChannel), 14, 17. ✓
- Тесты изоляции + replay + FakeProvider, детерминизм без сима → Task 1, 2, 5, 6, 15, 16, 17. ✓
- Инварианты (ядро не тянет realtime; ленивый pyirsdk; LLM без дубля; только чтение; числа в strategy) → закреплены в Global Constraints и Task 1. ✓

**Отклонения от спеки (сознательные, MVP):**
1. `pit_window` не выделен в отдельный детектор (совпадает с `fuel_marginal`) — см. выше.
2. `TextChannel` в спеке описан как «text→SSE + лог»; в плане SSE-текст — встроенный транспорт движка (`_broadcast`), а `AdviceChannel.deliver` отвечает за внебраузерную доставку (лог сейчас, голос M4). Роли разведены честнее, интерфейс `deliver` под `VoiceChannel` сохранён. Обосновано в Task 13.
3. `session-info` снимок в `TelemetrySource` не заведён: MVP-стратег живёт на телеметрийных каналах (фаза — из `SessionFlags`), отдельный снимок session-info не нужен (YAGNI). Добавится, если понадобится.

**Placeholder scan:** код в каждом шаге полный; «TODO/позже» встречается только как явные пометки о M4-голосе и будущем `outcome` в логе — не как пропуски реализации текущих задач.

**Type consistency:** `Frame`, `StintState`, `Event`, `Advice`, `Detectors.poll`, `Advisor.compose`, `Engine(source, *, avg_laps, telemetry_hz, channel, margin_laps, advisor)`, `template_text`/`critical_text`, `_telemetry_frame`/`_status_frame`/`_emit_advice`/`_deliver`/`_compose_async` — имена согласованы между задачами, где вводятся и где используются. `SCHEMA_VERSION == 6` и шаг `(6, …)` согласованы (Task 12).
