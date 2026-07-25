"""Проверки на настоящей телеметрии.

Контрольные значения сверены с показаниями самого сима: время лучшего круга —
с каналом LapBestLapTime, число поворотов — с TrackNumTurns из session info.
Тесты пропускаются, если папки телеметрии нет.
"""

from __future__ import annotations

import pytest

from iracing_coach import db, ingest
from iracing_coach.ibt import IbtFile
from iracing_coach.laps import split_laps

from conftest import TELEMETRY_DIR, requires_real_telemetry

pytestmark = requires_real_telemetry

OKAYAMA_RACE = "bmwm2csr_okayama full 2026-07-19 19-42-34.ibt"


@pytest.fixture(scope="module")
def imported(tmp_path_factory):
    root = tmp_path_factory.mktemp("store")
    conn = db.connect(root / "test.db")
    ingest.import_directory(conn, TELEMETRY_DIR, root / "laps")
    ingest.analyse(conn)
    yield conn
    conn.close()


def test_lap_times_match_the_sim():
    path = TELEMETRY_DIR / OKAYAMA_RACE
    if not path.exists():
        pytest.skip(f"нет файла {OKAYAMA_RACE}")
    with IbtFile(path) as file:
        data = file.read()
        sim_best = float(file.read(("LapBestLapTime",))["LapBestLapTime"][-1])
        laps = split_laps(data, file.tick_rate)

    clean = [lap for lap in laps if lap.is_clean]
    assert len(laps) == 10
    assert min(lap.lap_time for lap in clean) == pytest.approx(sim_best, abs=0.002)


def test_grid_start_is_not_counted_as_a_lap():
    """Круг 0 гонки — постановка на решётку, а не проеденный круг."""
    path = TELEMETRY_DIR / OKAYAMA_RACE
    if not path.exists():
        pytest.skip(f"нет файла {OKAYAMA_RACE}")
    with IbtFile(path) as file:
        laps = split_laps(file.read(), file.tick_rate)
    assert not laps[0].is_complete


def test_turn_counts_match_the_sim(imported):
    rows = imported.execute(
        "SELECT t.display_name, t.num_turns, COUNT(tu.id) AS detected"
        " FROM tracks t JOIN turns tu ON tu.track_id = t.id GROUP BY t.id, tu.car_id"
    ).fetchall()
    assert rows, "не размечено ни одной связки трасса+машина"
    for row in rows:
        assert row["detected"] == row["num_turns"], row["display_name"]


def test_reimport_is_idempotent(imported):
    before = imported.execute("SELECT COUNT(*) AS n FROM laps").fetchone()["n"]
    results = ingest.import_directory(imported, TELEMETRY_DIR, "unused")
    assert all(result.skipped for result in results)
    assert imported.execute("SELECT COUNT(*) AS n FROM laps").fetchone()["n"] == before


def test_segment_deltas_sum_to_the_lap_delta_on_real_data(imported):
    """Разбиение круга обязано покрывать его целиком, без дыр и нахлёстов.

    Проверка на настоящих кругах, а не на синтетике: именно здесь вылезали
    зажатые края интерполяции, из-за которых круг получал секунды из ниоткуда.
    """
    from iracing_coach.metrics import per_turn_delta
    from iracing_coach.traces import read_trace
    from iracing_coach.turns import Turn

    reference = imported.execute(
        "SELECT r.track_id, r.car_id, l.duration_s, l.trace_path, l.id"
        " FROM refs r JOIN laps l ON l.id = r.lap_id"
    ).fetchone()
    assert reference is not None

    turns = [
        Turn(row["turn_no"], row["start_pct"], row["apex_pct"], row["end_pct"],
             row["direction"], row["radius_m"])
        for row in imported.execute(
            "SELECT * FROM turns WHERE track_id = ? AND car_id = ? ORDER BY turn_no",
            (reference["track_id"], reference["car_id"]),
        )
    ]
    ref_trace = read_trace(reference["trace_path"])

    laps = imported.execute(
        "SELECT l.duration_s, l.trace_path FROM laps l JOIN sessions s ON s.id = l.session_id"
        " WHERE s.track_id = ? AND s.car_id = ? AND l.is_complete = 1",
        (reference["track_id"], reference["car_id"]),
    ).fetchall()
    assert len(laps) > 1

    for lap in laps:
        deltas = per_turn_delta(
            read_trace(lap["trace_path"]), ref_trace, turns,
            lap["duration_s"], reference["duration_s"],
        )
        expected = lap["duration_s"] - reference["duration_s"]
        assert sum(deltas.values()) == pytest.approx(expected, abs=1e-3)


def test_findings_stay_within_the_lap_time_budget(imported):
    """Сумма потерь по поворотам не должна выдумывать секунды из воздуха.

    Она может превышать отставание круга — часть времени отыгрывается в других
    поворотах, — но не в разы: иначе список подсказок вводит в заблуждение.
    """
    rows = imported.execute(
        "SELECT l.id, l.duration_s, s.track_id, s.car_id FROM laps l"
        " JOIN sessions s ON s.id = l.session_id WHERE l.is_complete = 1"
    ).fetchall()

    checked = 0
    for row in rows:
        reference = imported.execute(
            "SELECT l.duration_s FROM refs r JOIN laps l ON l.id = r.lap_id"
            " WHERE r.track_id = ? AND r.car_id = ?",
            (row["track_id"], row["car_id"]),
        ).fetchone()
        if reference is None:
            continue
        behind = row["duration_s"] - reference["duration_s"]
        if behind <= 0.2:
            continue
        claimed = imported.execute(
            "SELECT COALESCE(SUM(time_loss_s), 0) AS total FROM findings"
            " WHERE lap_id = ? AND turn_id IS NOT NULL",
            (row["id"],),
        ).fetchone()["total"]
        assert claimed <= max(behind * 4.0, 1.5), f"круг {row['id']}: заявлено {claimed:.2f} при {behind:.2f}"
        checked += 1
    assert checked > 0


def test_ideal_lap_is_no_slower_than_the_best_real_lap(imported):
    """Идеал собран из лучших участков, поэтому он не может быть медленнее любого
    отдельного круга — иначе разрез участков потерял бы время."""
    from iracing_coach.metrics import ideal_lap_time
    from iracing_coach.traces import read_trace
    from iracing_coach.turns import Turn

    reference = imported.execute(
        "SELECT r.track_id, r.car_id FROM refs r"
    ).fetchone()
    assert reference is not None

    turns = [
        Turn(row["turn_no"], row["start_pct"], row["apex_pct"], row["end_pct"],
             row["direction"], row["radius_m"])
        for row in imported.execute(
            "SELECT * FROM turns WHERE track_id = ? AND car_id = ? ORDER BY turn_no",
            (reference["track_id"], reference["car_id"]),
        )
    ]
    laps = imported.execute(
        "SELECT l.duration_s, l.trace_path FROM laps l JOIN sessions s ON s.id = l.session_id"
        " WHERE s.track_id = ? AND s.car_id = ? AND l.is_clean = 1",
        (reference["track_id"], reference["car_id"]),
    ).fetchall()
    assert len(laps) > 1

    samples = [(read_trace(lap["trace_path"]), float(lap["duration_s"])) for lap in laps]
    ideal, segments = ideal_lap_time(samples, turns)

    best_real = min(lap["duration_s"] for lap in laps)
    assert 0 < len(segments) <= len(turns)
    assert ideal <= best_real + 1e-6


def test_reference_lap_is_the_fastest_clean_one(imported):
    rows = imported.execute(
        "SELECT r.track_id, r.car_id, l.lap_time FROM refs r JOIN laps l ON l.id = r.lap_id"
    ).fetchall()
    assert rows
    for row in rows:
        fastest = imported.execute(
            "SELECT MIN(l.lap_time) AS best FROM laps l JOIN sessions s ON s.id = l.session_id"
            " WHERE s.track_id = ? AND s.car_id = ? AND l.is_clean = 1",
            (row["track_id"], row["car_id"]),
        ).fetchone()["best"]
        assert row["lap_time"] == pytest.approx(fastest)
