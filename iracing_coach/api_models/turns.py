from __future__ import annotations

from pydantic import BaseModel


class TurnResponse(BaseModel):
    """Один поворот связки трасса+машина — ответ PATCH .../turns/{turn_no}.

    Форма 1:1 повторяет `dict(row)` от `SELECT * FROM turns`: те же колонки и те
    же типы, что отдаёт sqlite3 (int/float/str). Все колонки NOT NULL, поэтому
    полей с `| None` здесь нет.
    """

    id: int
    track_id: int
    car_id: int
    turn_no: int
    start_pct: float
    apex_pct: float
    end_pct: float
    direction: str
    radius_m: float
    source: str


class TurnNoteRow(BaseModel):
    """Заметка пилота к повороту — элемент списка GET .../notes и ответ POST.

    Совпадает с `SELECT id, note, created_at FROM turn_notes`. `created_at`
    намеренно `str`, а не `datetime`: sqlite хранит его текстом
    ('YYYY-MM-DD HH:MM:SS'), а парсинг в datetime поменял бы сериализацию
    (разделитель 'T') и сломал бы JSON-форму ответа.
    """

    id: int
    note: str
    created_at: str


class DeletedResponse(BaseModel):
    """Подтверждение удаления — ответ DELETE .../notes/{note_id}.

    Форма `{"deleted": note_id}`, где note_id — целочисленный id удалённой заметки.
    """

    deleted: int
