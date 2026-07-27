"""Тесты Response-моделей подэтапа 1A (метрики и трассировки).

Для каждой модели строится типичный dict по форме, которую реально собирает
ручка в `iracing_coach/api.py`, и проверяется, что pydantic v2 валидирует его
без ошибок, а сериализация сохраняет исходную JSON-форму. Это предохранитель
главного инварианта этапа: после постановки `response_model=` ответ должен
остаться 1:1 с нынешним dict-ответом.
"""

from __future__ import annotations

import copy

from iracing_coach.api_models.metrics import (
    CompareResponse,
    Finding,
    IdealLapResponse,
    IdealSegment,
    LapDetailResponse,
    LapTraceResponse,
    TrackMap,
    TurnDelta,
)


def _lap_detail_dict() -> dict:
    return {
        "lap": {
            "id": 42,
            "session_id": 7,
            "lap_no": 3,
            "lap_time": 84.123,
            "duration_s": 84.5,
            "is_complete": 1,
            "is_valid": 1,
            "is_clean": 1,
            "is_out_lap": 0,
            "is_in_lap": 0,
            "incidents": 0,
            "fuel_used": 2.5,
            "trace_path": "data/laps/7/003.parquet",
            "track_id": 1,
            "car_id": 2,
            "length_m": 4500.0,
            "track": "Silverstone",
        },
        "metrics": {
            "apex_speed_kph": 145.3,
            "brake_to_apex_m": 82.0,
            "missing_metric": None,
        },
        "findings": [
            {
                "rule_key": "brake_too_early",
                "severity": "major",
                "time_loss_s": 0.45,
                "message": "тормозишь на 8 м раньше",
                "turn_no": 3,
            },
            {
                "rule_key": "apex_speed_low",
                "severity": "minor",
                "time_loss_s": 0.05,
                "message": "в апексе медленнее",
                "turn_no": None,
            },
        ],
        "reference_lap_id": 10,
        "reference_kind": "best",
        "track_map": {
            "base": "https://dq1dan1cmyzer.cloudfront.net/trackurlbase/silverstone",
            "layers": {
                "track": {"opacity": 1.0},
                "sectors": [0.0, 0.33, 0.66, 1.0],
            },
        },
    }


def test_lap_detail_validates_typical_response() -> None:
    d = _lap_detail_dict()
    m = LapDetailResponse.model_validate(d)

    assert m.lap["id"] == 42
    assert m.lap["track"] == "Silverstone"
    assert m.metrics["apex_speed_kph"] == 145.3
    assert m.metrics["missing_metric"] is None
    assert len(m.findings) == 2
    assert m.findings[0].rule_key == "brake_too_early"
    assert m.findings[1].turn_no is None
    assert m.reference_lap_id == 10
    assert m.track_map is not None
    assert m.track_map.base.startswith("https://")
    assert "sectors" in m.track_map.layers


def test_lap_detail_without_reference_and_map() -> None:
    d = _lap_detail_dict()
    d["reference_lap_id"] = None
    d["track_map"] = None
    m = LapDetailResponse.model_validate(d)

    assert m.reference_lap_id is None
    assert m.track_map is None


def test_lap_detail_preserves_json_shape() -> None:
    d = _lap_detail_dict()
    m = LapDetailResponse.model_validate(d)
    dumped = m.model_dump(mode="json")

    assert set(dumped.keys()) == set(d.keys())
    assert dumped["reference_lap_id"] == d["reference_lap_id"]
    assert dumped["lap"]["track"] == d["lap"]["track"]
    assert dumped["metrics"] == d["metrics"]


def test_lap_detail_ignores_extra_fields() -> None:
    d = _lap_detail_dict()
    d["lap"]["unexpected_column"] = "legacy"
    d["findings"][0]["surprise"] = 1
    m = LapDetailResponse.model_validate(d)
    assert m.lap["unexpected_column"] == "legacy"


def _trace_dict() -> dict:
    return {
        "dist_pct": [0.0, 0.001, 0.002, 0.003],
        "t": [0.0, 0.1, 0.2, 0.3],
        "channels": {
            "Speed": [200.0, 199.5, 195.0, 190.0],
            "Throttle": [1.0, 1.0, 0.8, 0.5],
            "Brake": [0.0, 0.0, 0.2, 0.5],
            "SteeringWheelAngle": [0.0, -1.2, -15.0, -30.0],
        },
    }


def test_lap_trace_validates_typical_response() -> None:
    d = _trace_dict()
    m = LapTraceResponse.model_validate(d)

    assert m.dist_pct == d["dist_pct"]
    assert m.t == d["t"]
    assert set(m.channels.keys()) == {"Speed", "Throttle", "Brake", "SteeringWheelAngle"}
    assert m.channels["Speed"][2] == 195.0


def test_lap_trace_empty_channels_allowed() -> None:
    d = _trace_dict()
    d["channels"] = {}
    m = LapTraceResponse.model_validate(d)
    assert m.channels == {}


def _compare_dict() -> dict:
    return {
        "lap_id": 42,
        "reference_lap_id": 10,
        "reference_kind": "best",
        "lap_time": 84.123,
        "reference_time": 83.5,
        "lap_duration": 84.5,
        "reference_duration": 83.6,
        "total_delta": 0.9,
        "dist_pct": [0.0, 0.001, 0.002],
        "delta": [0.0, 0.01, -0.02],
        "per_turn": [
            {"turn_no": 1, "delta_s": 0.15},
            {"turn_no": 2, "delta_s": -0.05},
            {"turn_no": 3, "delta_s": 0.8},
        ],
    }


def test_compare_validates_typical_response() -> None:
    d = _compare_dict()
    m = CompareResponse.model_validate(d)

    assert m.lap_id == 42
    assert m.reference_lap_id == 10
    assert m.total_delta == 0.9
    assert len(m.per_turn) == 3
    assert m.per_turn[1].turn_no == 2
    assert m.per_turn[1].delta_s == -0.05


def test_compare_preserves_json_shape() -> None:
    d = _compare_dict()
    m = CompareResponse.model_validate(d)
    dumped = m.model_dump(mode="json")

    assert set(dumped.keys()) == set(d.keys())
    assert dumped["per_turn"] == d["per_turn"]
    assert dumped["delta"] == d["delta"]


def _ideal_dict() -> dict:
    return {
        "scope": "all",
        "lap_count": 5,
        "ideal_time": 82.0,
        "best_real_duration": 83.6,
        "best_real_lap_id": 10,
        "gain_available": 1.6,
        "included_community": False,
        "segments": [
            {"turn_no": 1, "start_pct": 0.0, "duration_s": 12.0, "source_lap_id": 10,
             "source_kind": "local", "source_driver": ""},
            {"turn_no": 2, "start_pct": 0.25, "duration_s": 8.5, "source_lap_id": 11,
             "source_kind": "local", "source_driver": ""},
            {"turn_no": None, "start_pct": 0.95, "duration_s": 3.0, "source_lap_id": 12,
             "source_kind": "local", "source_driver": ""},
        ],
    }


def test_lap_ideal_validates_typical_response() -> None:
    d = _ideal_dict()
    m = IdealLapResponse.model_validate(d)

    assert m.scope == "all"
    assert m.lap_count == 5
    assert m.ideal_time == 82.0
    assert m.gain_available == 1.6
    assert len(m.segments) == 3
    assert m.segments[1].source_lap_id == 11
    assert m.segments[2].turn_no is None
    assert m.segments[2].start_pct == 0.95


def test_lap_ideal_session_scope() -> None:
    d = _ideal_dict()
    d["scope"] = "session"
    d["lap_count"] = 2
    m = IdealLapResponse.model_validate(d)
    assert m.scope == "session"
    assert m.lap_count == 2


def test_lap_ideal_preserves_json_shape() -> None:
    d = _ideal_dict()
    m = IdealLapResponse.model_validate(d)
    dumped = m.model_dump(mode="json")
    assert set(dumped.keys()) == set(d.keys())
    assert dumped["segments"] == d["segments"]


def test_finding_nested_model() -> None:
    f = Finding.model_validate(
        {"rule_key": "throttle_late", "severity": "moderate", "time_loss_s": 0.2,
         "message": "газ позже", "turn_no": 5}
    )
    assert f.rule_key == "throttle_late"
    assert f.turn_no == 5


def test_track_map_nested_model() -> None:
    tm = TrackMap.model_validate({"base": "https://x/y", "layers": {"a": [1, 2]}})
    assert tm.base == "https://x/y"
    assert tm.layers == {"a": [1, 2]}


def test_turn_delta_nested_model() -> None:
    td = TurnDelta.model_validate({"turn_no": 7, "delta_s": -0.3})
    assert td.delta_s == -0.3


def test_ideal_segment_nested_model() -> None:
    seg = IdealSegment.model_validate(
        {"turn_no": None, "start_pct": 0.5, "duration_s": 4.0, "source_lap_id": 9}
    )
    assert seg.turn_no is None
    assert seg.source_lap_id == 9


def test_ideal_segment_ignores_internal_fields() -> None:
    # Внутренние поля dataclass'а delta.IdealSegment не должны валиться, если
    # случайно попадут в dict — extra='ignore' их отбрасывает.
    seg = IdealSegment.model_validate(
        {"turn_no": 1, "start_pct": 0.1, "duration_s": 2.0, "source_lap_id": 3,
         "start_idx": 100, "source": 0}
    )
    assert seg.start_pct == 0.1
    assert not hasattr(seg, "start_idx")


def test_deep_copy_inputs_are_not_mutated() -> None:
    d = _compare_dict()
    original = copy.deepcopy(d)
    CompareResponse.model_validate(d)
    assert d == original
