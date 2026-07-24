"""Сопоставление путей .ibt ↔ каталог /data."""

from __future__ import annotations

import json

import pytest

from iracing_coach import db
from iracing_coach.webdata import match


@pytest.mark.parametrize("raw, expected", [
    ("okayama\\full", "okayama full"),
    ("okayama full", "okayama full"),
    ("Okayama/Full", "okayama full"),
    ("  spa   grandprix ", "spa grandprix"),
    ("rt2000", "rt2000"),
])
def test_normalize_path_canonicalises(raw, expected):
    assert match.normalize_path(raw) == expected


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "m.db")
    yield c
    c.close()


def _seed(conn):
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (1, 'rt2000', 'RT2000')")
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (2, 'nocatalog', 'X')")
    conn.execute("INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'okayama full', 'Okayama')")
    conn.execute(
        "INSERT INTO catalog_cars (ir_car_id, dirpath, name) VALUES (111, 'rt2000', 'RT2000')"
    )
    conn.execute(
        "INSERT INTO catalog_tracks (ir_track_id, dirpath, name, config)"
        " VALUES (18, 'okayama\\full', 'Okayama', 'Full')"
    )
    conn.commit()


def test_match_sets_link_ids(conn):
    _seed(conn)
    cars, tracks = match.match_catalog(conn)
    assert (cars, tracks) == (1, 1)
    assert conn.execute("SELECT ir_car_id FROM cars WHERE id = 1").fetchone()[0] == 111
    assert conn.execute("SELECT ir_track_id FROM tracks WHERE id = 1").fetchone()[0] == 18


def test_unmatched_stays_zero(conn):
    _seed(conn)
    match.match_catalog(conn)
    assert conn.execute("SELECT ir_car_id FROM cars WHERE id = 2").fetchone()[0] == 0


def _write_seed(path, cars=None, tracks=None):
    path.write_text(
        json.dumps({"cars": cars or [], "tracks": tracks or []}), encoding="utf-8"
    )


def _local_only(conn):
    """cars/tracks без записей каталога — как база после миграции без sync."""
    conn.execute("INSERT INTO cars (id, ir_path, screen_name) VALUES (1, 'rt2000', 'RT2000')")
    conn.execute(
        "INSERT INTO tracks (id, ir_name, display_name) VALUES (1, 'okayama full', 'Okayama')"
    )
    conn.commit()


def test_seed_fills_index_when_catalog_tables_empty(conn, tmp_path, monkeypatch):
    _local_only(conn)
    seed_path = tmp_path / "seed.json"
    _write_seed(
        seed_path,
        cars=[{"ir_car_id": 111, "dirpath": "rt2000"}],
        tracks=[{"ir_track_id": 18, "dirpath": "okayama\\full"}],
    )
    monkeypatch.setattr(match, "_SEED_PATH", seed_path)

    cars, tracks = match.match_catalog(conn)

    assert (cars, tracks) == (1, 1)
    assert conn.execute("SELECT ir_car_id FROM cars WHERE id = 1").fetchone()[0] == 111
    assert conn.execute("SELECT ir_track_id FROM tracks WHERE id = 1").fetchone()[0] == 18


def test_db_catalog_wins_over_seed_per_table(conn, tmp_path, monkeypatch):
    _local_only(conn)
    # catalog_cars заполнена (после живого sync) — seed для машин игнорируется.
    conn.execute(
        "INSERT INTO catalog_cars (ir_car_id, dirpath, name) VALUES (111, 'rt2000', 'RT2000')"
    )
    conn.commit()
    seed_path = tmp_path / "seed.json"
    _write_seed(
        seed_path,
        cars=[{"ir_car_id": 999, "dirpath": "rt2000"}],
        tracks=[{"ir_track_id": 18, "dirpath": "okayama\\full"}],
    )
    monkeypatch.setattr(match, "_SEED_PATH", seed_path)

    cars, tracks = match.match_catalog(conn)

    assert (cars, tracks) == (1, 1)
    # Машина сопоставлена по БД (111), а не по seed (999).
    assert conn.execute("SELECT ir_car_id FROM cars WHERE id = 1").fetchone()[0] == 111
    # Трасса — из seed, т.к. catalog_tracks пуста.
    assert conn.execute("SELECT ir_track_id FROM tracks WHERE id = 1").fetchone()[0] == 18


def test_missing_seed_file_does_not_raise(conn, tmp_path, monkeypatch):
    _local_only(conn)
    monkeypatch.setattr(match, "_SEED_PATH", tmp_path / "does-not-exist.json")

    cars, tracks = match.match_catalog(conn)

    assert (cars, tracks) == (0, 0)


def test_malformed_seed_file_does_not_raise(conn, tmp_path, monkeypatch):
    _local_only(conn)
    seed_path = tmp_path / "broken.json"
    seed_path.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(match, "_SEED_PATH", seed_path)

    cars, tracks = match.match_catalog(conn)

    assert (cars, tracks) == (0, 0)
