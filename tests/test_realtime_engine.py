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


def test_late_subscriber_after_finish_gets_terminal_frame(race_ibt):
    eng = Engine(source.ReplaySource(race_ibt, interval_s=0.0), telemetry_hz=10.0)
    sub = eng.subscribe()
    eng.start()
    _drain(sub)  # докатываем стинт до конца (последний кадр — status/finished)
    assert eng.finished

    late = eng.subscribe()
    frame = late.get(timeout=2.0)
    assert frame == {"type": "status", "connected": True, "phase": "finished"}


def test_telemetry_frame_carries_strategy_numbers(race_ibt):
    from iracing_coach.realtime.engine import Engine

    eng = Engine(source.ReplaySource(race_ibt, interval_s=0.0), telemetry_hz=5.0)
    sub = eng.subscribe()
    eng.start()
    telemetry = [f for f in _drain(sub) if f["type"] == "telemetry"]
    # К концу стинта набраны круги ⇒ появляются числа стратегии (не None).
    assert any(f.get("laps_of_fuel") is not None for f in telemetry)
    assert any(f.get("fuel_per_lap") is not None for f in telemetry)


def test_engine_emits_advice_frames(race_ibt):
    from iracing_coach.realtime.engine import Engine

    eng = Engine(source.ReplaySource(race_ibt, interval_s=0.0), telemetry_hz=10.0)
    sub = eng.subscribe()
    eng.start()
    frames = _drain(sub)
    advice = [f for f in frames if f["type"] == "advice"]
    # За 5 кругов детектор lap_completed сработает несколько раз.
    assert any(a["event"] == "lap_completed" for a in advice)


def test_engine_uses_advisor_for_advice(race_ibt):
    from iracing_coach.ai.provider import FakeProvider, TextChunk
    from iracing_coach.realtime.advisor import Advisor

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


def test_channel_delivery_failure_does_not_kill_read_loop(race_ibt):
    """Сбой канала доставки (лог/голос) не должен ронять фоновый цикл чтения:
    телеметрия и терминальный статус обязаны дойти до подписчика."""
    from iracing_coach.realtime.engine import Engine

    class _BoomChannel:
        def deliver(self, advice):
            raise RuntimeError("boom")

    eng = Engine(
        source.ReplaySource(race_ibt, interval_s=0.0),
        telemetry_hz=10.0,
        channel=_BoomChannel(),
    )
    sub = eng.subscribe()
    eng.start()
    frames = _drain(sub)
    assert any(f["type"] == "telemetry" for f in frames)
    assert frames[-1]["type"] == "status" and frames[-1]["phase"] == "finished"


def test_emit_advice_after_pool_shutdown_does_not_raise(race_ibt):
    """stop() гасит _llm_pool из другого потока (см. api.reset_live_engine()).
    Если цикл чтения дошёл до submit() уже после shutdown, RuntimeError не
    должен ронять поток чтения — иначе он умирает до терминального
    phase="finished", и подписчики зависают навсегда."""
    from iracing_coach.ai.provider import FakeProvider, TextChunk
    from iracing_coach.realtime.advisor import Advisor
    from iracing_coach.realtime.engine import Engine
    from iracing_coach.realtime.events import Event

    eng = Engine(
        source.ReplaySource(race_ibt, interval_s=0.0),
        telemetry_hz=10.0,
        advisor=Advisor(FakeProvider(script=[[TextChunk("x")]])),
    )
    eng._llm_pool.shutdown(wait=True)  # имитируем stop(), погасивший пул
    # Не жёстко-критичное событие -> путь адвайзера -> submit в погашенный пул.
    eng._emit_advice(Event("lap_completed", {"last_lap_time": 30.0, "pace_delta": 0.0}))
    # Дошли сюда без RuntimeError — цикл чтения такое переживёт.


def test_engine_terminates_when_source_raises(race_ibt):
    """Источник падает посреди потока (битый .ibt, обрыв I/O живого сима) — цикл
    чтения обязан всё равно дойти до терминального phase="finished", иначе
    подписчики висят навсегда, а _live в сервере — мёртвый поток с active: true."""
    from iracing_coach.realtime.engine import Engine

    class _RaisingSource:
        def __init__(self, path):
            self._path = path

        def connected(self):
            return True

        def frames(self):
            f = next(source.ReplaySource(self._path, interval_s=0.0).frames())
            yield f
            raise RuntimeError("boom")

    eng = Engine(_RaisingSource(race_ibt), telemetry_hz=10.0)
    sub = eng.subscribe()
    eng.start()
    frames = _drain(sub)
    assert frames[-1]["type"] == "status" and frames[-1]["phase"] == "finished"
    assert eng.finished is True


def test_telemetry_frame_carries_live_hud_channels(race_ibt):
    """Кадр обязан нести быстрые каналы, а не только медленные агрегаты стратегии:
    иначе страница в боксах неотличима от зависшей — все плитки стоят."""
    eng = Engine(source.ReplaySource(race_ibt, interval_s=0.0), telemetry_hz=10.0)
    sub = eng.subscribe()
    eng.start()
    telemetry = [f for f in _drain(sub) if f["type"] == "telemetry"]
    for key in ("speed", "lap", "lap_dist_pct", "gear", "throttle", "brake", "rpm",
                "steering", "session_time_remain"):
        assert key in telemetry[0], key
    # Быстрый канал реально меняется от кадра к кадру.
    assert len({f["lap_dist_pct"] for f in telemetry}) > 10


def test_engine_reconnects_when_live_source_drops():
    """Живой сим отвалился (вышел в меню, смена сессии) — движок обязан подождать
    и подняться снова. Сейчас `_run` ставит finished=True навсегда, а `start()`
    идемпотентен, поэтому /live мёртв до перезапуска uvicorn."""
    import threading

    from iracing_coach.realtime.source import Frame

    class _FlakyLiveSource:
        reconnects = True

        def __init__(self):
            self.runs = 0
            self.second_run = threading.Event()

        def connected(self):
            return True

        def frames(self):
            self.runs += 1
            if self.runs >= 2:
                self.second_run.set()
            for i in range(3):
                yield Frame(
                    session_time=float(i), lap=0, lap_dist_pct=0.0, lap_completed=0,
                    fuel_level=50.0, speed=10.0, on_pit_road=False, track_surface=3,
                    session_flags=0x0004, session_laps_remain=5,
                    session_time_remain=100.0, lap_last_time=0.0, lap_best_time=0.0,
                )

    src = _FlakyLiveSource()
    eng = Engine(src, telemetry_hz=0.0, reconnect_delay_s=0.01)
    sub = eng.subscribe()
    eng.start()
    assert src.second_run.wait(timeout=5.0), "движок не переподключился"
    assert eng.finished is False
    eng.stop()


def test_engine_announces_lost_connection_to_subscribers():
    """Обрыв должен быть виден пилоту кадром статуса, а не тишиной в потоке."""
    from iracing_coach.realtime.source import Frame

    class _OneShotLiveSource:
        reconnects = True

        def connected(self):
            return False

        def frames(self):
            yield Frame(
                session_time=0.0, lap=0, lap_dist_pct=0.0, lap_completed=0,
                fuel_level=50.0, speed=0.0, on_pit_road=False, track_surface=3,
                session_flags=0x0004, session_laps_remain=5,
                session_time_remain=100.0, lap_last_time=0.0, lap_best_time=0.0,
            )

    eng = Engine(_OneShotLiveSource(), telemetry_hz=0.0, reconnect_delay_s=0.01)
    sub = eng.subscribe()
    eng.start()
    seen = [sub.get(timeout=2.0) for _ in range(3)]
    eng.stop()
    assert any(f["type"] == "status" and f["phase"] == "disconnected" for f in seen)
