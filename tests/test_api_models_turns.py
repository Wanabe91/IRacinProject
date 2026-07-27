from __future__ import annotations

from iracing_coach.api_models.turns import (
    DeletedResponse,
    TurnNoteRow,
    TurnResponse,
)


def test_turn_response_validates_select_star_row():
    """TurnResponse = dict(row) от `SELECT * FROM turns` после ручной правки."""
    row = {
        "id": 7,
        "track_id": 3,
        "car_id": 11,
        "turn_no": 2,
        "start_pct": 0.111,
        "apex_pct": 0.18,
        "end_pct": 0.25,
        "direction": "R",
        "radius_m": 42.5,
        "source": "manual",
    }
    m = TurnResponse.model_validate(row)
    assert m.source == "manual"
    assert m.direction == "R"
    assert m.start_pct == 0.111
    assert m.model_dump() == row


def test_turn_response_accepts_empty_direction_and_zero_radius():
    """direction TEXT NOT NULL DEFAULT '' — пустая строка валидна; radius_m=0 тоже."""
    row = {
        "id": 1,
        "track_id": 1,
        "car_id": 1,
        "turn_no": 1,
        "start_pct": 0.1,
        "apex_pct": 0.2,
        "end_pct": 0.3,
        "direction": "",
        "radius_m": 0.0,
        "source": "auto",
    }
    m = TurnResponse.model_validate(row)
    assert m.direction == ""
    assert m.radius_m == 0.0


def test_turn_note_row_validates_list_element():
    """TurnNoteRow = одна строка `SELECT id, note, created_at FROM turn_notes`."""
    row = {
        "id": 100,
        "note": "тормозить у 100-метровой доски",
        "created_at": "2026-07-27 12:34:56",
    }
    m = TurnNoteRow.model_validate(row)
    assert m.note == "тормозить у 100-метровой доски"
    assert m.created_at == "2026-07-27 12:34:56"
    assert m.model_dump() == row


def test_turn_notes_list_validates_as_list_of_rows():
    """GET .../notes отдаёт list[dict]; валидируется как list[TurnNoteRow]."""
    rows = [
        {"id": 1, "note": "первая", "created_at": "2026-07-27 10:00:00"},
        {"id": 2, "note": "вторая", "created_at": "2026-07-27 11:00:00"},
    ]
    notes = [TurnNoteRow.model_validate(r) for r in rows]
    assert [n.id for n in notes] == [1, 2]
    assert notes[1].note == "вторая"


def test_turn_note_row_created_at_is_string_not_iso_datetime():
    """created_at остаётся строкой 'YYYY-MM-DD HH:MM:SS' (с пробелом, без 'T').

    Регрессия на инвариант «JSON-форма не меняется»: если бы поле типизировалось
    как datetime, pydantic пересериализовал бы его в ISO с разделителем 'T'.
    """
    m = TurnNoteRow.model_validate(
        {"id": 1, "note": "x", "created_at": "2026-07-27 12:34:56"}
    )
    dumped = m.model_dump()
    assert dumped["created_at"] == "2026-07-27 12:34:56"
    assert "T" not in dumped["created_at"]


def test_deleted_response_validates_delete_payload():
    """DELETE .../notes/{note_id} отдаёт {"deleted": note_id} (note_id: int)."""
    payload = {"deleted": 42}
    m = DeletedResponse.model_validate(payload)
    assert m.deleted == 42
    assert m.model_dump() == payload
