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


def test_irsdk_identity_self_heals_when_called_before_startup(monkeypatch):
    """Находка 1: `identity()` вызванный ДО `startup()` (ровно то, что раньше
    делал `Engine._load_reference()` до входа в `frames()`) не должен просто
    молча сдаться на неинициализированном SDK.

    У настоящего pyirsdk `_header` — `None` до `startup()`, и
    `_get_session_info_binary` первой же строкой падает `AttributeError` на
    `self._header.session_info_offset` (см. irsdk.py: `_header = None` в
    `__init__`, присвоение — только внутри `startup()`, чтение — в
    `_get_session_info_binary`). Дублёр ниже воспроизводит это ровно: пока
    сим «не запущен» (`startup()` не поднимает `is_initialized`),
    `_get_session_info_binary` кидает `AttributeError`.

    Тест проверяет причину, а не просто исход: если бы `identity()` только
    полагался на общий `except Exception` (как до находки 1b), `startup()`
    внутри самого `identity()` ни разу не был бы вызван — счётчик остался бы
    нулевым, а тест это ловит. Регрессия, которая уберёт самостоятельный
    вызов `connected()`, уронит именно эту проверку, а не any-exception."""

    class _FakeIrsdk:
        is_session_info_utf8 = True

        def __init__(self):
            self.is_initialized = False
            self.is_connected = False
            self.startup_calls = 0

        def startup(self):
            self.startup_calls += 1
            # Сим не запущен — startup() не поднимает is_initialized, как у
            # настоящего pyirsdk без готовой shared memory.
            return False

        def _get_session_info_binary(self, key):
            # Как настоящий pyirsdk с _header=None: если identity() дойдёт
            # сюда без самостоятельной инициализации, он упадёт ровно так же,
            # как упал бы на живом симе до первого кадра frames().
            raise AttributeError("'NoneType' object has no attribute 'session_info_offset'")

    fake = _FakeIrsdk()
    fake_module = type("m", (), {"IRSDK": lambda self: fake})()
    monkeypatch.setitem(__import__("sys").modules, "irsdk", fake_module)

    assert source.IrsdkSource().identity() is None
    # Самоинициализация действительно случилась, а не просто «исключение
    # проглотили где-то ниже».
    assert fake.startup_calls >= 1
