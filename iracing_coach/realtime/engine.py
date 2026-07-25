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

import logging
import queue
import threading
from concurrent.futures import ThreadPoolExecutor

from . import strategy
from .advisor import Advisor, critical_text
from .channel import Advice, AdviceChannel, NullChannel, template_text
from .events import Detectors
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
    ) -> None:
        self.source = source
        self.state = StintState(avg_laps=avg_laps)
        self.telemetry_hz = telemetry_hz
        self.finished = False
        self.channel: AdviceChannel = channel if channel is not None else NullChannel()
        self.detectors = Detectors(margin_laps=margin_laps)
        self.advisor = advisor
        self._advice_seq = 0
        self._llm_pool = ThreadPoolExecutor(max_workers=1) if advisor is not None else None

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
        last_push = -1.0
        interval = 1.0 / self.telemetry_hz if self.telemetry_hz > 0 else 0.0
        try:
            for frame in self.source.frames():
                if self._stop.is_set():
                    break
                self.state.update(frame)
                for event in self.detectors.poll(self.state):
                    self._emit_advice(event)
                if interval <= 0 or frame.session_time - last_push >= interval:
                    self._broadcast(self._telemetry_frame())
                    last_push = frame.session_time
        except Exception:  # noqa: BLE001 — источник упал: закрываем стинт, а не виснем
            log.exception("источник телеметрии упал — закрываю стинт")
        finally:
            # Дождаться незавершённых генераций адвайзера, ЧТОБЫ их подсказки ушли
            # подписчикам до терминального кадра (иначе последняя реплика теряется).
            if self._llm_pool is not None:
                self._llm_pool.shutdown(wait=True)
            self.finished = True
            self._broadcast(self._status_frame(phase="finished"))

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

    def _status_frame(self, phase: str | None = None) -> dict:
        return {
            "type": "status",
            "connected": self.source.connected(),
            "phase": phase if phase is not None else phase_of(self.state.session_flags),
        }
