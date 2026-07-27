"""Общие фикстуры.

Настоящие .ibt весят десятки мегабайт, в репозиторий их не положить, поэтому
юнит-тесты работают с синтетическим файлом, собранным по той же двоичной
раскладке. Побочная польза: сборщик проверяет парсер против независимо
записанного формата, а не против самого себя.
"""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from iracing_coach import api
from iracing_coach.ai import config as ai_config


@pytest.fixture
def client():
    return TestClient(api.app)


_TYPE_CODES = {
    np.dtype("bool"): 1,
    np.dtype("int32"): 2,
    np.dtype("float32"): 4,
    np.dtype("float64"): 5,
}
_TYPE_SIZES = {1: 1, 2: 4, 4: 4, 5: 8}

SAMPLE_SESSION_INFO = """---
WeekendInfo:
 TrackName: testtrack short
 TrackDisplayName: Test Circuit
 TrackConfigName: Short
 TrackLength: 2.0000 km
 TrackNumTurns: 3
DriverInfo:
 DriverCarIdx: 7
 Drivers:
 - CarIdx: 0
   UserName: Other Driver
   CarPath: wrongcar
   CarScreenName: Wrong Car
 - CarIdx: 7
   UserName: Test: Driver "quoted"
   UserID: 812934
   IRating: 3420
   LicString: A 3.15
   CarPath: testcar
   CarScreenName: Test Car GT3
SessionInfo:
 Sessions:
 - SessionNum: 0
   SessionType: Practice
 - SessionNum: 1
   SessionType: Race
SplitTimeInfo:
 Sectors:
 - SectorNum: 0
   SectorStartPct: 0.000000
 - SectorNum: 1
   SectorStartPct: 0.500000
CarSetup:
 UpdateCount: 1
 TiresAero:
  LeftFrontTire:
   StartingPressure: 137 kPa
   LastHotPressure: 151 kPa
   LastTempsOMI: 79C, 84C, 88C
 Chassis:
  LeftFront:
   Camber: -3.5 deg
   RideHeight: 51 mm
  Front:
   CrossWeight: 50.0%
   ArbSize: Medium
...
"""


def build_ibt(
    path: Path,
    channels: dict[str, np.ndarray],
    tick_rate: int = 60,
    session_info: str = SAMPLE_SESSION_INFO,
) -> Path:
    """Собрать .ibt из массивов каналов."""
    names = list(channels)
    count = len(channels[names[0]])

    offsets: dict[str, int] = {}
    cursor = 0
    for name in names:
        type_id = _TYPE_CODES[channels[name].dtype]
        offsets[name] = cursor
        cursor += _TYPE_SIZES[type_id]
    buffer_length = cursor

    var_header_offset = 144
    si_offset = var_header_offset + len(names) * 144
    payload = session_info.encode("latin-1")
    data_offset = si_offset + len(payload)

    header = bytearray(data_offset)
    struct.pack_into(
        "<12i", header, 0,
        2, 0, tick_rate, 1, len(payload), si_offset,
        len(names), var_header_offset, 1, buffer_length, 0, 0,
    )
    struct.pack_into("<4i", header, 48, count, data_offset, 0, 0)
    struct.pack_into("<qddii", header, 112, 1700000000, 0.0, float(count / tick_rate), 1, count)

    for index, name in enumerate(names):
        base = var_header_offset + index * 144
        type_id = _TYPE_CODES[channels[name].dtype]
        struct.pack_into("<iii", header, base, type_id, offsets[name], 1)
        header[base + 16: base + 16 + len(name)] = name.encode("latin-1")
    header[si_offset: si_offset + len(payload)] = payload

    body = bytearray(buffer_length * count)
    for name in names:
        values = channels[name]
        item = values.dtype.itemsize
        for i in range(count):
            start = i * buffer_length + offsets[name]
            body[start: start + item] = values[i].tobytes()

    path.write_bytes(bytes(header) + bytes(body))
    return path


def synth_session(laps: int = 3, lap_seconds: float = 60.0, tick_rate: int = 60):
    """Телеметрия из нескольких одинаковых кругов с тремя поворотами."""
    per_lap = int(lap_seconds * tick_rate)
    total = per_lap * laps

    pct = np.tile(np.linspace(0.0, 1.0, per_lap, endpoint=False), laps).astype(np.float32)
    lap = np.repeat(np.arange(laps, dtype=np.int32), per_lap)
    session_time = (np.arange(total) / tick_rate).astype(np.float64)

    # Три поворота: кривизна как сумма гауссиан по дистанции.
    grid = np.linspace(0.0, 1.0, per_lap, endpoint=False)
    shape = np.zeros(per_lap)
    for centre, width, height in ((0.2, 0.02, 1.0), (0.5, 0.03, 0.7), (0.8, 0.015, 0.9)):
        shape += height * np.exp(-0.5 * ((grid - centre) / width) ** 2)
    shape_all = np.tile(shape, laps)

    speed = (60.0 - 35.0 * shape_all).astype(np.float32)
    yaw = (shape_all * 0.35).astype(np.float32)
    lat = (shape_all * 12.0).astype(np.float32)
    throttle = np.clip(1.0 - shape_all * 1.5, 0, 1).astype(np.float32)
    brake = np.clip((np.roll(shape_all, -30) - shape_all) * 2.0, 0, 1).astype(np.float32)
    steer = (shape_all * 0.6).astype(np.float32)

    current = np.tile(np.arange(per_lap) / tick_rate, laps).astype(np.float32)
    # LapLastLapTime отстаёт на круг: заполняется только со второго круга.
    last = np.zeros(total, dtype=np.float32)
    for index in range(1, laps):
        last[index * per_lap:] = lap_seconds

    return {
        "SessionTime": session_time,
        "Lap": lap,
        "LapDistPct": pct,
        "LapCurrentLapTime": current,
        "LapLastLapTime": last,
        "Speed": speed,
        "Throttle": throttle,
        "Brake": brake,
        "Clutch": np.zeros(total, dtype=np.float32),
        "Gear": np.full(total, 3, dtype=np.int32),
        "RPM": np.full(total, 5000.0, dtype=np.float32),
        "SteeringWheelAngle": steer,
        "LatAccel": lat,
        "LongAccel": np.zeros(total, dtype=np.float32),
        "YawRate": yaw,
        "FuelLevel": np.linspace(50.0, 40.0, total).astype(np.float32),
        "BrakeABSactive": np.zeros(total, dtype=bool),
        "OnPitRoad": np.zeros(total, dtype=bool),
        "PlayerTrackSurface": np.full(total, 3, dtype=np.int32),
        "PlayerCarMyIncidentCount": np.zeros(total, dtype=np.int32),
        "SessionNum": np.zeros(total, dtype=np.int32),
    }


def synth_race_session(
    laps: int = 5,
    lap_seconds: float = 30.0,
    tick_rate: int = 60,
    fuel_start: float = 50.0,
    fuel_per_lap: float = 5.0,
):
    """Гоночная телеметрия с полным набором каналов realtime-слоя.

    В отличие от `synth_session`, несёт LapCompleted, SessionFlags,
    SessionLapsRemain/SessionTimeRemain и LapBestLapTime — на них стоит стратег.
    Топливо линейно падает на `fuel_per_lap` за круг, темп ровный.
    """
    per_lap = int(lap_seconds * tick_rate)
    total = per_lap * laps
    tick = np.arange(total)

    lap = np.repeat(np.arange(laps, dtype=np.int32), per_lap)
    # LapCompleted инкрементится на линии старт-финиш: на круге k завершено k кругов.
    lap_completed = lap.copy()
    session_time = (tick / tick_rate).astype(np.float64)
    pct = np.tile(np.linspace(0.0, 1.0, per_lap, endpoint=False), laps).astype(np.float32)

    progress = tick / per_lap  # завершённых кругов, дробно
    fuel = (fuel_start - fuel_per_lap * progress).astype(np.float32)

    last = np.zeros(total, dtype=np.float32)
    for index in range(1, laps):
        last[index * per_lap:] = lap_seconds
    best = np.where(last > 0, lap_seconds, 0.0).astype(np.float32)

    laps_remain = (laps - lap).astype(np.int32)
    time_remain = (total / tick_rate - session_time).astype(np.float32)

    return {
        "SessionTime": session_time,
        "Lap": lap,
        "LapDistPct": pct,
        "LapCompleted": lap_completed,
        "FuelLevel": fuel,
        "Speed": np.full(total, 55.0, dtype=np.float32),
        "OnPitRoad": np.zeros(total, dtype=bool),
        "PlayerTrackSurface": np.full(total, 3, dtype=np.int32),
        "SessionFlags": np.full(total, 0x0004, dtype=np.int32),  # зелёный флаг
        "SessionLapsRemain": laps_remain,
        "SessionTimeRemain": time_remain,
        "LapLastLapTime": last,
        "LapBestLapTime": best,
    }


@pytest.fixture
def synth_ibt(tmp_path: Path) -> Path:
    return build_ibt(tmp_path / "synth.ibt", synth_session())


@pytest.fixture
def race_ibt(tmp_path: Path) -> Path:
    return build_ibt(tmp_path / "race.ibt", synth_race_session())


TELEMETRY_DIR = Path.home() / "Documents" / "iRacing" / "telemetry"

requires_real_telemetry = pytest.mark.skipif(
    not TELEMETRY_DIR.exists() or not any(TELEMETRY_DIR.glob("*.ibt")),
    reason="нет реальной телеметрии в Documents/iRacing/telemetry",
)


@pytest.fixture
def fake_keyring(monkeypatch):
    """OS credential store подменяется словарём в памяти — сеть/ОС не нужны."""
    store: dict[tuple[str, str], str] = {}

    def fake_set(service, username, password):
        store[(service, username)] = password

    def fake_get(service, username):
        return store.get((service, username))

    def fake_delete(service, username):
        if (service, username) not in store:
            raise ai_config.PasswordDeleteError("not found")
        del store[(service, username)]

    monkeypatch.setattr(ai_config.keyring, "set_password", fake_set)
    monkeypatch.setattr(ai_config.keyring, "get_password", fake_get)
    monkeypatch.setattr(ai_config.keyring, "delete_password", fake_delete)
    return store
