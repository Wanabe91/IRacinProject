"""Сопоставление путей .ibt ↔ каталог /data."""

from __future__ import annotations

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
