"""Движок realtime: один цикл чтения на процесс, рассылка кадров подписчикам.

HTTP-агностичен — как `ai/engineer.py` не знает про FastAPI. FastAPI и CLI лишь
драйверы: подписываются на кадры и стартуют движок. Цикл читает источник в
фоновом потоке (источник блокирующий, а состояние копится и без открытого
браузера), обновляет `StintState` и рассылает:
- `telemetry` — прорежённый до `telemetry_hz` снимок датчиков, включая дельту
  к эталонному кругу (`delta_s`, `predicted_lap_s`, `ref_lap_s`, `delta_state`);
- `status` — связь и фаза (в т.ч. финальный `phase="finished"` в конце потока).

Подсказки (шаблонные в M2, LLM в M3) подключатся здесь же, отдельными кадрами.
"""

from __future__ import annotations

import logging
import queue
import threading
from concurrent.futures import ThreadPoolExecutor

from . import strategy
from .advisor import Advisor, critical_text
from .channel import Advice, AdviceChannel, NullChannel, template_text
from .delta import DeltaTracker
from .events import Detectors
from .reference import NullReferences, ReferenceProvider
from .source import TelemetrySource, phase_of
from .state import StintState

log = logging.getLogger(__name__)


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
        channel: AdviceChannel | None = None,
        margin_laps: float = 1.0,
        advisor: Advisor | None = None,
        references: ReferenceProvider | None = None,
        reconnect_delay_s: float = 2.0,
    ) -> None:
        self.source = source
        self.avg_laps = avg_laps
        self.margin_laps = margin_laps
        self.reconnect_delay_s = reconnect_delay_s
        self.state = StintState(avg_laps=avg_laps)
        self.telemetry_hz = telemetry_hz
        self.finished = False
        self.channel: AdviceChannel = channel if channel is not None else NullChannel()
        self.detectors = Detectors(margin_laps=margin_laps)
        self.advisor = advisor
        self._advice_seq = 0
        self._llm_pool = ThreadPoolExecutor(max_workers=1) if advisor is not None else None
        self.references: ReferenceProvider = (
            references if references is not None else NullReferences()
        )
        self.delta = DeltaTracker()

        self._subs: set[Subscriber] = set()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    # -- подписка -------------------------------------------------------

    def subscribe(self) -> Subscriber:
        sub = Subscriber()
        with self._lock:
            self._subs.add(sub)
            already_finished = self.finished
        if already_finished:
            # Стинт уже закончился до этой подписки — сразу отдаём терминальный
            # кадр, иначе поздний подписчик ждал бы кадр, которого не будет.
            sub.put(self._status_frame(phase="finished"))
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
        if self._llm_pool is not None:
            self._llm_pool.shutdown(wait=False)

    def _run(self) -> None:
        """Цикл жизни движка.

        У возобновимого источника (живой сим) конец потока — не конец работы:
        пилот вышел в меню, сменилась сессия, перезапустился iRacing. Раньше
        любой такой обрыв ставил `finished=True` навсегда, а `start()`
        идемпотентен — и `/live` оставался мёртвым до перезапуска сервера.
        """
        try:
            while not self._stop.is_set():
                self._read_until_source_ends()
                if not getattr(self.source, "reconnects", False) or self._stop.is_set():
                    break
                # Связь потеряна: сказать об этом подписчикам и начать стинт
                # заново — за обрывом почти всегда новая сессия, и тянуть в неё
                # старый расход с прошлой трассы нельзя.
                self._broadcast(self._status_frame(phase="disconnected"))
                self._reset_stint()
                self._stop.wait(self.reconnect_delay_s)
        finally:
            # Дождаться незавершённых генераций адвайзера, ЧТОБЫ их подсказки ушли
            # подписчикам до терминального кадра (иначе последняя реплика теряется).
            if self._llm_pool is not None:
                self._llm_pool.shutdown(wait=True)
            self.finished = True
            self._broadcast(self._status_frame(phase="finished"))

    def _load_reference(self) -> None:
        """Эталон под текущую связку трасса+машина, на первом кадре захода в источник.

        Именно на первом кадре, а не на создание движка: за обрывом почти всегда
        новая сессия, а с ней потенциально другая трасса. Идентичность, прочитанная
        однажды при старте процесса, после первого же реконнекта считала бы
        дельту к эталону с прошлой трассы.

        И не ДО входа в `source.frames()` (как было раньше): у живого сима session
        info доступен только после `startup()`, а `startup()` делает сам `frames()`
        (через `connected()`, см. `IrsdkSource.frames`). До первого кадра
        `identity()` у pyirsdk бился бы об ещё не поднятый `_header` — реального
        крэша это не давало (широкий `except` ниже), но эталон молча не грузился
        ни разу за всю сессию, ровно там, ради чего дельта и писалась.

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

    def _read_until_source_ends(self) -> None:
        """Один заход в источник. Исключение здесь — обрыв, а не смерть движка."""
        last_push = -1.0
        interval = 1.0 / self.telemetry_hz if self.telemetry_hz > 0 else 0.0
        loaded = False
        try:
            for frame in self.source.frames():
                if self._stop.is_set():
                    return
                if not loaded:
                    # На первом кадре ЭТОГО захода, а не до входа в frames():
                    # см. docstring `_load_reference` — у живого сима session
                    # info появляется только после startup(), а его делает сам
                    # `frames()`. `set_reference` внутри обязана отработать
                    # СТРОГО до `delta.update(frame)` — она сбрасывает точку
                    # отсчёта круга, и обновление кадром до этого испортило бы её.
                    self._load_reference()
                    loaded = True
                self.state.update(frame)
                self.delta.update(frame)
                for event in self.detectors.poll(self.state):
                    self._emit_advice(event)
                if interval <= 0 or frame.session_time - last_push >= interval:
                    self._broadcast(self._telemetry_frame())
                    last_push = frame.session_time
        except Exception:  # noqa: BLE001 — источник упал: закрываем заход, а не виснем
            log.exception("источник телеметрии упал")

    def _reset_stint(self) -> None:
        """Чистое состояние под новую сессию: и накопленный расход, и защёлки
        детекторов. Иначе после переподключения инженер молчит о том, о чём уже
        «сообщал» в прошлой сессии."""
        self.state = StintState(avg_laps=self.avg_laps)
        self.detectors = Detectors(margin_laps=self.margin_laps)

    # -- кадры ----------------------------------------------------------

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
        try:
            self._llm_pool.submit(self._compose_async, event, seq)
        except RuntimeError:
            # Пул уже гасится (stop()) — новую генерацию не планируем и цикл не роняем.
            pass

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
        try:
            self.channel.deliver(Advice(event=event.name, text=text, snapshot=event.snapshot))
        except Exception:  # noqa: BLE001 — сбой доставки (лог/голос) не должен ронять цикл чтения
            log.exception("доставка подсказки не удалась (событие %s)", event.name)

    def _telemetry_frame(self) -> dict:
        """Прорежённый снимок датчиков плюс числа стратегии (их считает strategy.py)."""
        snap = self.state.snapshot()
        delta = self.delta.snapshot()
        return {
            "type": "telemetry",
            "fuel": snap["fuel_level"],
            "lap_completed": snap["lap_completed"],
            "laps_remain": strategy.laps_remaining(self.state),
            "last_lap_time": snap["last_lap_time"],
            "best_lap_time": snap["best_lap_time"],
            "on_pit_road": snap["on_pit_road"],
            "fuel_per_lap": strategy.fuel_per_lap(self.state),
            "laps_of_fuel": strategy.laps_of_fuel(self.state),
            "fuel_to_finish": strategy.fuel_to_finish(self.state, self.margin_laps),
            "pace_delta": strategy.pace_delta(self.state),
            # Быстрые каналы — то, что на экране обязано шевелиться каждый кадр.
            "lap": snap["lap"],
            "lap_dist_pct": snap["lap_dist_pct"],
            "speed": snap["speed"],
            "gear": snap["gear"],
            "rpm": snap["rpm"],
            "throttle": snap["throttle"],
            "brake": snap["brake"],
            "steering": snap["steering"],
            "rpm_shift": self.state.rpm_shift,
            "rpm_blink": self.state.rpm_blink,
            # Дельта к эталону: единственное число на странице, которое говорит
            # о потере ВО ВРЕМЯ круга, а не после него.
            "delta_s": delta.delta_s,
            "predicted_lap_s": delta.predicted_lap_s,
            "ref_lap_s": delta.ref_lap_s,
            "delta_state": delta.state,
            "session_time_remain": strategy.time_remaining(self.state),
        }

    def _status_frame(self, phase: str | None = None) -> dict:
        return {
            "type": "status",
            "connected": self.source.connected(),
            "phase": phase if phase is not None else phase_of(self.state.session_flags),
        }
