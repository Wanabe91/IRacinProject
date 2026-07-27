"""SessionFacts.community_setup_references: ранжирование по близости условий."""

from __future__ import annotations

import json

import pytest

from conftest import build_ibt, synth_session
from iracing_coach import db, ingest
from iracing_coach.ai.facts import (
    SessionFacts,
    _extract_session_conditions,
    conditions_distance,
)


def _facts_with_community_setups(tmp_path, setups_rows, *, track_temp_c=24.0):
    """Сессия с впрыснутыми community_setups для её связки трасса+машина.

    track_temp_c — температура трассы в синтетической телеметрии текущей сессии;
    её community_setups будут сравниваться с этим значением.
    """
    conn = db.connect(tmp_path / "test.db")
    data = synth_session()
    n = len(data["Speed"])
    data["TrackTemp"] = _full(n, track_temp_c)
    data["AirTemp"] = _full(n, 18.0)
    data["TrackWetness"] = _full(n, 0.0)
    ibt = build_ibt(tmp_path / "synth.ibt", data)
    result = ingest.import_file(conn, ibt, tmp_path / "laps")
    ingest.analyse(conn)

    for row in setups_rows:
        conn.execute(
            "INSERT INTO community_setups"
            " (track_id, car_id, g61_lap_id, driver_name, lap_time, setup_json, conditions)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                row["track_id"], row["car_id"], row["g61_lap_id"],
                row["driver_name"], row["lap_time"],
                json.dumps(row.get("setup", {})),
                json.dumps(row.get("conditions", {})),
            ),
        )
    conn.commit()
    return SessionFacts(conn, result.session_id), conn


def _full(n, value):
    import numpy as np
    return np.full(n, value, dtype=np.float32)


# -- утилиты условий --------------------------------------------------------


def test_extract_session_conditions_picks_known_keys():
    ctx = {"track_temp_c": 24.0, "air_temp_c": 18.0, "track_wetness": 0.0, "car": "x"}
    conds = _extract_session_conditions(ctx)
    assert conds == {"track_temp": 24.0, "air_temp": 18.0, "track_wetness": 0.0}


def test_extract_session_conditions_missing_keys_are_none():
    conds = _extract_session_conditions({"track_temp_c": 25.0})
    assert conds == {"track_temp": 25.0, "air_temp": None, "track_wetness": None}


def test_conditions_distance_closer_temp_is_smaller():
    """Тот же воздух/влажность — разница только по температуре трассы."""
    session = {"track_temp": 25.0, "air_temp": 18.0, "track_wetness": 0.0}
    near = conditions_distance(session, {"track_temp": 24.0, "air_temp": 18.0, "track_wetness": 0.0})
    far = conditions_distance(session, {"track_temp": 35.0, "air_temp": 18.0, "track_wetness": 0.0})
    assert near is not None and far is not None
    assert near < far


def test_conditions_distance_returns_none_without_common_axes():
    """Нет общих осей — расстояние None (ранжировать нечем)."""
    session = {"track_temp": 25.0}
    ref = {"air_temp": 18.0}  # только air_temp, которого нет в session
    assert conditions_distance(session, ref) is None


def test_conditions_distance_partial_axes_still_works():
    """Есть хотя бы одна общая ось — расстояние считается по ней."""
    session = {"track_temp": 25.0, "air_temp": None}
    ref = {"track_temp": 30.0, "air_temp": 20.0}
    d = conditions_distance(session, ref)
    assert d is not None and d > 0


def test_conditions_distance_wetness_axis_matters():
    """Разная влажность при равной температуре увеличивает distance."""
    session = {"track_temp": 25.0, "track_wetness": 0.0}
    dry = conditions_distance(session, {"track_temp": 25.0, "track_wetness": 0.0})
    wet = conditions_distance(session, {"track_temp": 25.0, "track_wetness": 50.0})
    assert dry == pytest.approx(0.0, abs=1e-9)
    assert wet is not None and wet > dry


# -- community_setup_references ---------------------------------------------


def test_returns_empty_list_when_no_setups(tmp_path):
    facts, conn = _facts_with_community_setups(tmp_path, setups_rows=[])
    assert facts.community_setup_references() == []
    conn.close()


def test_ranks_by_conditions_closeness(tmp_path):
    """Сетап при близкой температуре трассы — раньше в списке, чем при далёкой."""
    facts, conn = _facts_with_community_setups(
        tmp_path,
        setups_rows=[
            {
                "track_id": 1, "car_id": 1, "g61_lap_id": "far",
                "driver_name": "Far Driver", "lap_time": 80.0,
                "conditions": {"track_temp": 40.0, "air_temp": 18.0, "track_wetness": 0.0},
                "setup": {"Tires.LF.Pressure": {"raw": "137 kPa", "value": 137.0}},
            },
            {
                "track_id": 1, "car_id": 1, "g61_lap_id": "near",
                "driver_name": "Near Driver", "lap_time": 90.0,  # медленнее, но условия ближе
                "conditions": {"track_temp": 25.0, "air_temp": 18.0, "track_wetness": 0.0},
                "setup": {"Tires.LF.Pressure": {"raw": "140 kPa", "value": 140.0}},
            },
        ],
        track_temp_c=24.0,  # близко к "near" (25.0), далеко от "far" (40.0)
    )
    refs = facts.community_setup_references()
    conn.close()

    assert len(refs) == 2
    assert refs[0]["driver_name"] == "Near Driver"
    assert refs[0]["distance"] < refs[1]["distance"]
    # Поля на месте.
    assert refs[0]["lap_time"] == pytest.approx(90.0)
    assert refs[0]["setup"]["Tires.LF.Pressure"]["value"] == 140.0
    assert refs[0]["conditions"]["track_temp"] == 25.0


def test_setups_without_distance_go_last_ordered_by_lap_time(tmp_path):
    """Условий для сравнения нет — distance=None, идут в конце, по lap_time."""
    facts, conn = _facts_with_community_setups(
        tmp_path,
        setups_rows=[
            # Условия пустые — distance будет None.
            {
                "track_id": 1, "car_id": 1, "g61_lap_id": "slow",
                "driver_name": "Slow", "lap_time": 100.0,
                "conditions": {},
            },
            {
                "track_id": 1, "car_id": 1, "g61_lap_id": "fast",
                "driver_name": "Fast", "lap_time": 80.0,
                "conditions": {},
            },
        ],
    )
    refs = facts.community_setup_references()
    conn.close()
    assert [r["distance"] for r in refs] == [None, None]
    # Без distance сортируем по lap_time — быстрее выше.
    assert [r["driver_name"] for r in refs] == ["Fast", "Slow"]


def test_distance_is_rounded(tmp_path):
    facts, conn = _facts_with_community_setups(
        tmp_path,
        setups_rows=[
            {
                "track_id": 1, "car_id": 1, "g61_lap_id": "x",
                "driver_name": "X", "lap_time": 90.0,
                "conditions": {"track_temp": 26.0, "air_temp": 18.0, "track_wetness": 0.0},
            },
        ],
        track_temp_c=24.0,
    )
    refs = facts.community_setup_references()
    conn.close()
    # _round(facts) до 3 знаков.
    assert refs[0]["distance"] is not None
    assert refs[0]["distance"] == round(refs[0]["distance"], 3)
