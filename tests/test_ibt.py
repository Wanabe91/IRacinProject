import numpy as np
import pytest

from iracing_coach.ibt import IbtError, IbtFile

from conftest import build_ibt, synth_session


def test_reads_header(synth_ibt):
    with IbtFile(synth_ibt) as file:
        assert file.tick_rate == 60
        assert file.num_records == 3 * 60 * 60
        assert file.duration_s == pytest.approx(180.0)


def test_channel_values_round_trip(synth_ibt):
    source = synth_session()
    with IbtFile(synth_ibt) as file:
        data = file.read(("Speed", "Lap", "SessionTime", "OnPitRoad"))
    assert np.allclose(data["Speed"], source["Speed"])
    assert np.array_equal(data["Lap"], source["Lap"])
    assert np.allclose(data["SessionTime"], source["SessionTime"])
    assert data["OnPitRoad"].dtype == np.bool_


def test_unknown_channels_are_skipped(synth_ibt):
    with IbtFile(synth_ibt) as file:
        data = file.read(("Speed", "NoSuchChannel"))
    assert set(data) == {"Speed"}


def test_arrays_outlive_the_file(synth_ibt):
    """Данные лежат в mmap — после закрытия они обязаны остаться валидными."""
    with IbtFile(synth_ibt) as file:
        data = file.read(("Speed",))
    assert float(data["Speed"].mean()) > 0


def test_hash_is_stable_and_content_based(tmp_path):
    first = build_ibt(tmp_path / "a.ibt", synth_session(laps=2))
    same = build_ibt(tmp_path / "b.ibt", synth_session(laps=2))
    other = build_ibt(tmp_path / "c.ibt", synth_session(laps=3))
    with IbtFile(first) as f1, IbtFile(same) as f2, IbtFile(other) as f3:
        assert f1.file_hash() == f2.file_hash()
        assert f1.file_hash() != f3.file_hash()


def test_rejects_non_telemetry(tmp_path):
    junk = tmp_path / "junk.ibt"
    junk.write_bytes(b"\x00" * 512)
    with pytest.raises(IbtError):
        IbtFile(junk)


def test_rejects_truncated_file(tmp_path):
    tiny = tmp_path / "tiny.ibt"
    tiny.write_bytes(b"\x01\x02\x03")
    with pytest.raises(IbtError):
        IbtFile(tiny)
