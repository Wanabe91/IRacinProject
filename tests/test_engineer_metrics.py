"""Метрики инженера: шины, шасси, баланс.

Проверяются на синтетических трассировках, собранных прямо здесь: функции
чистые (трассировка -> числа), настоящий .ibt для них не нужен.
"""

from __future__ import annotations

import numpy as np
import pytest

from iracing_coach.metrics import balance_metrics, chassis_metrics, tyre_metrics

N = 1000
LAP_TIME = 60.0


def _base_trace() -> dict[str, np.ndarray]:
    return {
        "t": np.linspace(0.0, LAP_TIME, N, endpoint=False).astype(np.float32),
        "dist_pct": np.linspace(0.0, 1.0, N, endpoint=False).astype(np.float32),
    }


# -- шины --------------------------------------------------------------------


def test_temp_spread_is_inner_minus_outer_per_side():
    trace = _base_trace()
    # Левый угол: внешняя кромка — зона L, внутренняя — R.
    trace["LFtempL"] = np.full(N, 80.0, np.float32)
    trace["LFtempM"] = np.full(N, 85.0, np.float32)
    trace["LFtempR"] = np.full(N, 90.0, np.float32)
    # Правый угол: наоборот, внутренняя — L, внешняя — R.
    trace["RFtempL"] = np.full(N, 90.0, np.float32)
    trace["RFtempM"] = np.full(N, 85.0, np.float32)
    trace["RFtempR"] = np.full(N, 80.0, np.float32)

    m = tyre_metrics(trace)
    assert m["tyre.LF.temp_inner"] == pytest.approx(90.0)
    assert m["tyre.LF.temp_outer"] == pytest.approx(80.0)
    assert m["tyre.LF.temp_spread"] == pytest.approx(10.0)
    assert m["tyre.LF.carcass_temp"] == pytest.approx(85.0)
    # Тот же перекос на правом борту — тоже положительный (внутренняя горячее).
    assert m["tyre.RF.temp_spread"] == pytest.approx(10.0)


def test_pressures_and_wear_are_averaged():
    trace = _base_trace()
    trace["LRpressure"] = np.linspace(150.0, 160.0, N).astype(np.float32)
    trace["LRcoldPressure"] = np.full(N, 138.0, np.float32)
    trace["LRwearL"] = np.full(N, 96.0, np.float32)
    trace["LRwearM"] = np.full(N, 97.0, np.float32)
    trace["LRwearR"] = np.full(N, 98.0, np.float32)

    m = tyre_metrics(trace)
    assert m["tyre.LR.pressure_hot"] == pytest.approx(155.0, abs=0.1)
    assert m["tyre.LR.pressure_cold"] == pytest.approx(138.0)
    assert m["tyre.LR.wear"] == pytest.approx(97.0)


def test_tyre_metrics_empty_without_channels():
    assert tyre_metrics(_base_trace()) == {}


# -- шасси -------------------------------------------------------------------


def test_damper_velocity_split_into_four_zones():
    trace = _base_trace()
    vel = np.empty(N, np.float32)
    vel[: N // 4] = 0.10       # сжатие, высокая скорость
    vel[N // 4: N // 2] = 0.02  # сжатие, низкая
    vel[N // 2: 3 * N // 4] = -0.10  # отбой, высокая
    vel[3 * N // 4:] = -0.02         # отбой, низкая
    trace["LFshockVel"] = vel

    m = chassis_metrics(trace, LAP_TIME)
    assert m["damper.LF.hf_compression"] == pytest.approx(0.25, abs=0.01)
    assert m["damper.LF.lf_compression"] == pytest.approx(0.25, abs=0.01)
    assert m["damper.LF.hf_rebound"] == pytest.approx(0.25, abs=0.01)
    assert m["damper.LF.lf_rebound"] == pytest.approx(0.25, abs=0.01)
    assert m["damper.LF.mean_compression_vel"] == pytest.approx(0.06, abs=1e-3)


def test_ride_height_min_and_mean():
    trace = _base_trace()
    trace["RRrideHeight"] = np.linspace(60.0, 40.0, N).astype(np.float32)
    m = chassis_metrics(trace, LAP_TIME)
    assert m["chassis.RR.ride_height_min"] == pytest.approx(40.0, abs=0.1)
    assert m["chassis.RR.ride_height_mean"] == pytest.approx(50.0, abs=0.1)


# -- баланс ------------------------------------------------------------------


def test_understeer_index_is_steer_over_yaw():
    trace = _base_trace()
    trace["SteeringWheelAngle"] = np.full(N, 0.2, np.float32)
    trace["YawRate"] = np.full(N, 0.1, np.float32)
    m = balance_metrics(trace, LAP_TIME)
    assert m["balance.understeer_index"] == pytest.approx(2.0, rel=1e-3)


def test_countersteer_when_steer_opposes_yaw():
    trace = _base_trace()
    steer = np.full(N, 0.2, np.float32)
    steer[:100] = -0.2  # руль отвёрнут против поворота
    trace["SteeringWheelAngle"] = steer
    trace["YawRate"] = np.full(N, 0.1, np.float32)
    m = balance_metrics(trace, LAP_TIME)
    assert m["balance.countersteer_pct"] == pytest.approx(0.1, abs=0.01)


def test_lockup_from_slow_wheel_under_braking():
    trace = _base_trace()
    trace["SteeringWheelAngle"] = np.zeros(N, np.float32)
    trace["Speed"] = np.full(N, 50.0, np.float32)
    for corner in ("LF", "RF", "LR", "RR"):
        trace[f"{corner}speed"] = np.full(N, 50.0, np.float32)
    trace["LFspeed"][:100] = 40.0  # 20% проскальзывания — блокировка
    trace["Brake"] = np.zeros(N, np.float32)
    trace["Brake"][:100] = 0.8
    trace["Throttle"] = np.zeros(N, np.float32)

    m = balance_metrics(trace, LAP_TIME)
    assert m["grip.lockup_pct"] == pytest.approx(0.1, abs=0.01)
    assert m["grip.wheelspin_pct"] == pytest.approx(0.0, abs=1e-6)


def test_wheelspin_from_fast_driven_wheel_under_throttle():
    trace = _base_trace()
    trace["SteeringWheelAngle"] = np.zeros(N, np.float32)
    trace["Speed"] = np.full(N, 50.0, np.float32)
    for corner in ("LF", "RF", "LR", "RR"):
        trace[f"{corner}speed"] = np.full(N, 50.0, np.float32)
    trace["RRspeed"][:100] = 60.0  # ведущее колесо крутится быстрее машины
    trace["Throttle"] = np.zeros(N, np.float32)
    trace["Throttle"][:100] = 0.8
    trace["Brake"] = np.zeros(N, np.float32)

    m = balance_metrics(trace, LAP_TIME)
    assert m["grip.wheelspin_pct"] == pytest.approx(0.1, abs=0.01)


def test_balance_needs_channels():
    trace = _base_trace()
    trace["SteeringWheelAngle"] = np.zeros(N, np.float32)
    m = balance_metrics(trace, LAP_TIME)
    assert "balance.understeer_index" not in m
    assert "grip.lockup_pct" not in m
