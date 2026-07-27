"""statistics.fetch_profile/store: JSON-снимок me/statistics и мягкая деградация."""

from __future__ import annotations

import json

import pytest
import requests

from iracing_coach import db
from iracing_coach.garage61 import statistics
from fakes import FakeG61Client


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "stats.db")
    yield conn
    conn.close()


def test_fetch_profile_returns_snapshot_with_iracing_filter():
    """Снимок несёт drivingStatistics + fetched_at; не-iRacing записи отфильтрованы."""
    client = FakeG61Client(
        stats_data=[
            {"platform": "iracing", "cars": 1, "laps": 10},
            {"platform": "rfactor2", "cars": 2, "laps": 5},
        ]
    )
    snapshot = statistics.fetch_profile(client)
    assert "drivingStatistics" in snapshot
    assert "fetched_at" in snapshot
    platforms = [r["platform"] for r in snapshot["drivingStatistics"]]
    assert platforms == ["iracing"]


def test_fetch_profile_keeps_records_without_platform_field():
    """Старые записи без поля platform — iRacing по умолчанию, не стираем их."""
    client = FakeG61Client(
        stats_data=[{"cars": 1, "laps": 10}, {"platform": "iracing", "laps": 5}]
    )
    snapshot = statistics.fetch_profile(client)
    assert len(snapshot["drivingStatistics"]) == 2


def test_fetch_profile_falls_back_to_all_when_no_platform_matches():
    """Ни одна запись не iRacing → возвращаем все (лучше хоть что-то, чем пусто)."""
    client = FakeG61Client(
        stats_data=[{"platform": "rfactor2", "laps": 5}]
    )
    snapshot = statistics.fetch_profile(client)
    assert len(snapshot["drivingStatistics"]) == 1


def test_fetch_profile_soft_degradation_on_exception():
    """Любой сбой SDK/сети → пустой dict, не бросает."""
    client = FakeG61Client(raise_on_stats=requests.HTTPError("403 Forbidden"))
    assert statistics.fetch_profile(client) == {}


def test_fetch_profile_empty_rows_returns_empty_dict():
    client = FakeG61Client(stats_data=[])
    assert statistics.fetch_profile(client) == {}


def test_store_writes_singleton_snapshot(conn):
    ok = statistics.store(conn, {"drivingStatistics": [{"laps": 10}], "fetched_at": "x"})
    assert ok is True
    row = conn.execute(
        "SELECT id, snapshot FROM garage61_profile WHERE id = 1"
    ).fetchone()
    assert row["id"] == 1
    payload = json.loads(row["snapshot"])
    assert payload["drivingStatistics"][0]["laps"] == 10


def test_store_is_idempotent_replace(conn):
    """Повторный store заменяет, а не дублирует (синглтон id=1)."""
    statistics.store(conn, {"drivingStatistics": [{"laps": 1}]})
    statistics.store(conn, {"drivingStatistics": [{"laps": 99}]})
    rows = conn.execute("SELECT snapshot FROM garage61_profile").fetchall()
    assert len(rows) == 1
    assert json.loads(rows[0]["snapshot"])["drivingStatistics"][0]["laps"] == 99


def test_store_empty_snapshot_returns_false_without_writing(conn):
    """Пустой снимок (fetch_profile на сбое) не записывается как «данные есть»."""
    assert statistics.store(conn, {}) is False
    assert conn.execute("SELECT COUNT(*) FROM garage61_profile").fetchone()[0] == 0
