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


def test_phase_of_ignores_non_flag_bits():
    """Живой сим в практике шлёт 0x10040000 (start_hidden|servicible) — это не
    флаг гонки. Гоночной фазы тут нет, и выдумывать её нельзя."""
    assert source.phase_of(0x10040000) == "unknown"


def test_phase_of_prefers_terminal_flags():
    """На финише подняты и зелёный, и клетчатый — победить должен клетчатый."""
    assert source.phase_of(0x0004 | 0x0001) == "checkered"
    assert source.phase_of(0x0004 | 0x0010) == "red"
    assert source.phase_of(0x0004 | 0x0100) == "yellow"   # yellow_waving
    assert source.phase_of(0x80000000) == "green"         # start_go


def test_replay_source_does_not_reconnect(race_ibt):
    """Файл кончился — он кончился. Переподключение только у живого сима."""
    assert source.ReplaySource(race_ibt).reconnects is False
    assert source.IrsdkSource().reconnects is True
