"""Проверки HTTP-слоя на синтетической базе.

Ручки вызываются как обычные функции: FastAPI-декоратор возвращает исходную
функцию, а соединение открывается через `_conn()` по `db.DEFAULT_DB_PATH` —
поэтому достаточно подменить путь к базе на временную.
"""

from __future__ import annotations

import pytest

from iracing_coach import api, db, ingest
from conftest import build_ibt, synth_session


@pytest.fixture
def api_db(tmp_path, monkeypatch):
    """Синтетическая база из одной сессии: импорт + анализ + подмена пути."""
    db_path = tmp_path / "iracing.db"
    conn = db.connect(db_path)
    ibt = build_ibt(tmp_path / "synth.ibt", synth_session())
    ingest.import_file(conn, ibt, tmp_path / "laps")
    ingest.analyse(conn)
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    return db_path


def _clean_lap_id(db_path) -> int:
    conn = db.connect(db_path, ensure_schema=False)
    row = conn.execute("SELECT id FROM laps WHERE is_clean = 1 ORDER BY id LIMIT 1").fetchone()
    conn.close()
    return int(row["id"])


def _a_turn(db_path):
    conn = db.connect(db_path, ensure_schema=False)
    row = conn.execute(
        "SELECT track_id, car_id, turn_no FROM turns ORDER BY turn_no LIMIT 1"
    ).fetchone()
    conn.close()
    return row


def test_ideal_endpoint_is_no_slower_than_best_real(api_db):
    out = api.lap_ideal(_clean_lap_id(api_db), scope="all")
    assert out["scope"] == "all"
    assert out["lap_count"] >= 1
    assert len(out["segments"]) == 3  # три поворота синтетической трассы
    assert out["ideal_time"] <= out["best_real_duration"] + 1e-6
    assert out["gain_available"] >= -1e-6
    assert all(seg["source_lap_id"] for seg in out["segments"])


def test_ideal_endpoint_rejects_bad_scope(api_db):
    with pytest.raises(api.HTTPException) as exc:
        api.lap_ideal(_clean_lap_id(api_db), scope="lifetime")
    assert exc.value.status_code == 400


def test_edit_turn_marks_manual_and_persists(api_db):
    turn = _a_turn(api_db)
    result = api.edit_turn(
        turn["track_id"], turn["car_id"], turn["turn_no"],
        api.TurnEdit(start_pct=0.111, direction="R"),
    )
    assert result["source"] == "manual"
    assert result["start_pct"] == pytest.approx(0.111)
    assert result["direction"] == "R"


def test_manual_turn_survives_reanalyse(api_db):
    """Инвариант: как только поворот стал 'manual', авторазметка его не трогает."""
    turn = _a_turn(api_db)
    api.edit_turn(
        turn["track_id"], turn["car_id"], turn["turn_no"],
        api.TurnEdit(start_pct=0.111),
    )
    conn = db.connect(api_db, ensure_schema=False)
    ingest.analyse(conn)
    kept = conn.execute(
        "SELECT start_pct, source FROM turns WHERE track_id = ? AND car_id = ? AND turn_no = ?",
        (turn["track_id"], turn["car_id"], turn["turn_no"]),
    ).fetchone()
    conn.close()
    assert kept["source"] == "manual"
    assert kept["start_pct"] == pytest.approx(0.111)


def test_edit_turn_validates_range(api_db):
    turn = _a_turn(api_db)
    with pytest.raises(api.HTTPException) as exc:
        api.edit_turn(
            turn["track_id"], turn["car_id"], turn["turn_no"],
            api.TurnEdit(start_pct=1.5),
        )
    assert exc.value.status_code == 422


def test_edit_turn_missing_returns_404(api_db):
    turn = _a_turn(api_db)
    with pytest.raises(api.HTTPException) as exc:
        api.edit_turn(turn["track_id"], turn["car_id"], 999, api.TurnEdit(direction="L"))
    assert exc.value.status_code == 404


def test_turn_note_add_list_delete_roundtrip(api_db):
    turn = _a_turn(api_db)
    addr = (turn["track_id"], turn["car_id"], turn["turn_no"])

    created = api.add_turn_note(*addr, api.TurnNote(note="  тормозить у 100-метровой доски  "))
    assert created["note"] == "тормозить у 100-метровой доски"  # обрезка пробелов

    listed = api.list_turn_notes(*addr)
    assert [n["id"] for n in listed] == [created["id"]]

    api.delete_turn_note(*addr, created["id"])
    assert api.list_turn_notes(*addr) == []


def test_turn_note_rejects_blank(api_db):
    turn = _a_turn(api_db)
    with pytest.raises(api.HTTPException) as exc:
        api.add_turn_note(turn["track_id"], turn["car_id"], turn["turn_no"], api.TurnNote(note="   "))
    assert exc.value.status_code == 422


def test_turn_note_on_missing_turn_is_404(api_db):
    turn = _a_turn(api_db)
    with pytest.raises(api.HTTPException) as exc:
        api.add_turn_note(turn["track_id"], turn["car_id"], 999, api.TurnNote(note="x"))
    assert exc.value.status_code == 404


def test_delete_foreign_note_is_404(api_db):
    """Удаление заметки, не принадлежащей повороту, не проходит."""
    turn = _a_turn(api_db)
    created = api.add_turn_note(turn["track_id"], turn["car_id"], turn["turn_no"], api.TurnNote(note="a"))
    # Тот же note_id, но адрес другого поворота — привязка не совпадает.
    other_no = turn["turn_no"] + 1
    with pytest.raises(api.HTTPException) as exc:
        api.delete_turn_note(turn["track_id"], turn["car_id"], other_no, created["id"])
    assert exc.value.status_code == 404
