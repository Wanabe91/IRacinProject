"""Мост iRacing ↔ Garage61 ID: бандл, БД-связка и name-match fallback."""

from __future__ import annotations

import pytest

from iracing_coach import db
from iracing_coach.garage61 import ids
from fakes import FakeG61Client


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "ids.db")
    conn.execute(
        "INSERT INTO tracks (id, ir_name, display_name, ir_track_id)"
        " VALUES (1, 'summitspeedway', 'Summit Point Speedway', 509)"
    )
    conn.execute(
        "INSERT INTO cars (id, ir_path, screen_name, ir_car_id)"
        " VALUES (1, 'fordgt2017', 'Ford GT 2017', 170)"
    )
    conn.commit()
    return conn


def _client(cars=None, tracks=None) -> FakeG61Client:
    """FakeG61Client с заданным каталогом; методы заменяются на инстансе."""
    client = FakeG61Client()
    if cars is not None:
        client.cars = lambda: cars
    if tracks is not None:
        client.tracks = lambda: tracks
    return client


def _without_g61_bundle(monkeypatch):
    """Симулировать отсутствие/битый бандл ids.json."""
    monkeypatch.setattr(ids, "_load_ids", lambda: {"cars": [], "tracks": []})


# -- ir_to_g61 --------------------------------------------------------------


def test_ir_to_g61_hits_bundled_track():
    """509 — известная трасса в бандле, её g61_id обязан найтись."""
    assert ids.ir_to_g61(509, "track") == 425


def test_ir_to_g61_hits_bundled_car():
    assert ids.ir_to_g61(170, "car") == 153


def test_ir_to_g61_missing_returns_none():
    assert ids.ir_to_g61(999_999, "track") is None
    assert ids.ir_to_g61(999_999, "car") is None


def test_ir_to_g61_zero_id_returns_none():
    """Нулевой ID означает «связки нет» — моста быть не может."""
    assert ids.ir_to_g61(0, "track") is None


def test_ir_to_g61_bad_kind_returns_none():
    assert ids.ir_to_g61(509, "weather") is None


def test_load_ids_returns_expected_shape():
    data = ids._load_ids()
    assert len(data["cars"]) == 172
    assert len(data["tracks"]) == 415


def test_ir_to_g61_on_missing_bundle(monkeypatch):
    """Битый/отсутствующий бандл — пустой мост, не исключение."""
    _without_g61_bundle(monkeypatch)
    assert ids.ir_to_g61(509, "track") is None


# -- g61_ids ----------------------------------------------------------------


def test_g61_ids_reads_ir_ids_from_db(conn):
    assert ids.g61_ids(conn, car_id=1, track_id=1) == (153, 425)


def test_g61_ids_when_ir_id_is_zero(conn):
    """ir_*_id == 0 → моста нет; это сигнал включить name-match."""
    conn.execute("UPDATE cars SET ir_car_id = 0 WHERE id = 1")
    conn.execute("UPDATE tracks SET ir_track_id = 0 WHERE id = 1")
    conn.commit()
    assert ids.g61_ids(conn, car_id=1, track_id=1) == (None, None)


# -- name_match -------------------------------------------------------------


def test_name_match_uses_client_catalog(conn):
    """Catalog Garage61 отдаёт имена, по которым можно сопоставить локальные."""
    client = _client(
        cars=[{"id": 153, "name": "Ford GT 2017"}],
        tracks=[{"id": 425, "name": "Summit Point Speedway"}],
    )
    conn.execute("UPDATE cars SET ir_car_id = 0 WHERE id = 1")
    conn.execute("UPDATE tracks SET ir_track_id = 0 WHERE id = 1")
    conn.commit()
    assert ids.name_match(client, conn, car_id=1, track_id=1) == (153, 425)


def test_name_match_normalizes_separators(conn):
    """`okayama full` ↔ `Okayama Full` — нормализация убирает разделители/регистр."""
    client = _client(cars=[], tracks=[{"id": 18, "name": "Okayama Full"}])
    conn.execute(
        "INSERT INTO tracks (id, ir_name, display_name, ir_track_id)"
        " VALUES (2, 'okayama full', 'Okayama Full', 0)"
    )
    conn.commit()
    car, track = ids.name_match(client, conn, car_id=1, track_id=2)
    assert track == 18
    assert car is None  # каталог машин пуст


def test_name_match_swallows_client_error(conn):
    """Сетевая ошибка/Pro-лимит — мягкая деградация, не исключение."""

    def boom():
        raise RuntimeError("network down")

    client = _client(cars=None, tracks=None)
    client.cars = boom
    client.tracks = boom
    assert ids.name_match(client, conn, car_id=1, track_id=1) == (None, None)


# -- resolve ----------------------------------------------------------------


def test_resolve_prefers_ir_id_over_name_match(conn, monkeypatch):
    """ir_id есть и в бандле → name_match не вызывается вовсе."""
    called = {"n": 0}

    def spy_name_match(client_, conn_, car_id_, track_id_):
        called["n"] += 1
        return 999, 999

    monkeypatch.setattr(ids, "name_match", spy_name_match)
    assert ids.resolve(_client(), conn, car_id=1, track_id=1) == (153, 425)
    assert called["n"] == 0


def test_resolve_falls_back_to_name_match_when_ir_id_zero(conn, monkeypatch):
    """ir_id == 0 → моста по бандлу нет, добираем name_match."""
    conn.execute("UPDATE cars SET ir_car_id = 0 WHERE id = 1")
    conn.execute("UPDATE tracks SET ir_track_id = 0 WHERE id = 1")
    conn.commit()
    monkeypatch.setattr(ids, "name_match", lambda *a, **kw: (153, 425))
    assert ids.resolve(_client(), conn, car_id=1, track_id=1) == (153, 425)


def test_resolve_returns_none_when_both_paths_empty(conn):
    conn.execute("UPDATE cars SET ir_car_id = 0 WHERE id = 1")
    conn.execute("UPDATE tracks SET ir_track_id = 0 WHERE id = 1")
    conn.commit()
    client = _client(cars=[], tracks=[])
    assert ids.resolve(client, conn, car_id=1, track_id=1) == (None, None)


def test_resolve_is_idempotent(conn):
    """Повторный вызов не меняет результат и не дублирует состояние."""
    client = _client()
    first = ids.resolve(client, conn, car_id=1, track_id=1)
    second = ids.resolve(client, conn, car_id=1, track_id=1)
    assert first == second == (153, 425)
