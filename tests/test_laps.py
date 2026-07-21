import numpy as np
import pytest

from iracing_coach.laps import GRID_POINTS, Lap, resample_lap, split_laps

from conftest import synth_session


def test_splits_into_complete_laps():
    data = synth_session(laps=3, lap_seconds=60.0)
    laps = split_laps(data, tick_rate=60)
    assert [lap.number for lap in laps] == [0, 1, 2]
    # У последнего круга нет следующего сегмента, а у первого — предыдущего
    # значения таймера; полными считаются все три, дистанцию покрывают все.
    assert all(lap.is_complete for lap in laps)


def test_lap_time_comes_from_the_next_segment():
    """LapLastLapTime отстаёт на круг — время круга N лежит в сегменте N+1."""
    data = synth_session(laps=3, lap_seconds=60.0)
    laps = split_laps(data, tick_rate=60)
    assert laps[0].lap_time == pytest.approx(60.0, abs=0.01)
    assert laps[1].lap_time == pytest.approx(60.0, abs=0.01)


def test_official_time_and_duration_are_separate():
    """На первом круге гонки они законно расходятся, поле должно быть своим."""
    data = synth_session(laps=2, lap_seconds=60.0)
    lap = split_laps(data, tick_rate=60)[0]
    assert lap.duration_s == pytest.approx(60.0, abs=0.05)


def test_teleport_does_not_count_as_a_complete_lap():
    """Постановка на решётку двигает дистанцию скачком, круг при этом не проехан."""
    data = synth_session(laps=1, lap_seconds=60.0)
    pct = data["LapDistPct"].copy()
    pct[:1800] = 0.0
    pct[1800:] = np.linspace(0.97, 1.0, pct.size - 1800)
    data["LapDistPct"] = pct.astype(np.float32)
    assert not split_laps(data, tick_rate=60)[0].is_complete


def test_first_segment_starting_past_the_line_is_incomplete():
    """Файл начался в середине круга — восстанавливать нечем, круг не считается."""
    data = synth_session(laps=2, lap_seconds=60.0)
    trimmed = {name: values[1200:] for name, values in data.items()}
    assert not split_laps(trimmed, tick_rate=60)[0].is_complete


def test_lap_that_never_reached_the_line_is_incomplete():
    """Пилот встал перед линией — круг не закончен, хвост сетки восстанавливать нечем."""
    data = synth_session(laps=2, lap_seconds=60.0)
    cut = 3600 - 40  # обрываем данные, не доехав до линии
    trimmed = {name: values[:cut] for name, values in data.items()}
    assert not split_laps(trimmed, tick_rate=60)[0].is_complete


def test_off_track_makes_lap_dirty():
    data = synth_session(laps=2)
    surface = data["PlayerTrackSurface"].copy()
    surface[100:200] = 0
    data["PlayerTrackSurface"] = surface
    assert not split_laps(data, tick_rate=60)[0].is_clean


def test_incident_makes_lap_dirty():
    data = synth_session(laps=2)
    incidents = data["PlayerCarMyIncidentCount"].copy()
    incidents[1000:] = 2
    data["PlayerCarMyIncidentCount"] = incidents
    laps = split_laps(data, tick_rate=60)
    assert laps[0].incidents == 2
    assert not laps[0].is_clean


def test_pit_lap_is_marked():
    data = synth_session(laps=2)
    pit = data["OnPitRoad"].copy()
    pit[:400] = True
    data["OnPitRoad"] = pit
    assert split_laps(data, tick_rate=60)[0].is_out_lap


def test_resample_puts_lap_on_the_grid():
    data = synth_session(laps=2)
    lap = split_laps(data, tick_rate=60)[0]
    trace, duration = resample_lap(data, lap)
    assert trace["dist_pct"].size == GRID_POINTS
    assert trace["t"][0] == pytest.approx(0.0)
    assert trace["t"][-1] < duration
    assert duration == pytest.approx(60.0, abs=0.05)
    assert np.all(np.diff(trace["t"]) >= 0)


def test_resample_uses_neighbouring_laps_instead_of_clamping():
    """Круг, начатый после линии, не должен получать замерший старт.

    Без контекста соседнего круга np.interp зажимает край: время стоит, скорость
    константна, и сравнение дарит кругу несколько несуществующих секунд.
    """
    data = synth_session(laps=3, lap_seconds=60.0)
    laps = split_laps(data, tick_rate=60)
    lap = laps[1]
    # Счётчик кругов переключился на 30 отсчётов позже линии.
    shifted = Lap(**{**lap.__dict__, "start_idx": lap.start_idx + 30})
    trace, duration = resample_lap(data, shifted, tick_rate=60)

    steps = np.diff(trace["t"])
    # Под зажимом края первые шаги времени были бы ровно нулевыми.
    assert steps[:40].min() > 0.01, "время на старте круга обязано идти вперёд"
    assert steps.min() > 0
    assert duration == pytest.approx(60.0, abs=0.1)


def test_resample_handles_non_monotonic_distance():
    """Микрооткаты дистанции не должны ломать интерполяцию."""
    data = synth_session(laps=2)
    pct = data["LapDistPct"].copy()
    pct[500] = pct[499] - 0.001
    data["LapDistPct"] = pct
    trace, _ = resample_lap(data, split_laps(data, tick_rate=60)[0])
    assert np.all(np.isfinite(trace["Speed"]))
