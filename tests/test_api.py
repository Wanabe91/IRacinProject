"""Проверки HTTP-слоя на синтетической базе.

Ручки вызываются как обычные функции: FastAPI-декоратор возвращает исходную
функцию, а соединение открывается через `_conn()` по `db.DEFAULT_DB_PATH` —
поэтому достаточно подменить путь к базе на временную.
"""

from __future__ import annotations

from pathlib import Path
import pytest

from iracing_coach import api, db, ingest
from conftest import build_ibt, synth_session


def test_missing_build_says_what_to_do(monkeypatch, client):
    """Страница без собранного фронтенда объясняет, что делать.

    Без сборки `web/dist/index.html` нет, и раньше FileResponse падал
    внутренней 500 без текста: выглядело как поломка API, а не как забытый
    `npm run build`.
    """
    monkeypatch.setattr(api, "DIST_DIR", Path("/nonexistent"))
    response = client.get("/main")
    assert response.status_code == 503
    assert "npm run build" in response.text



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


def _link(db_path):
    """Связка (track_id, car_id) первой сессии и trace_path одного локального круга.

    trace_path нужен, чтобы подсунуть community_laps валидный parquet (синтетика
    synth_session даёт одинаковые круги — переиспользуем файл локального).
    """
    conn = db.connect(db_path, ensure_schema=False)
    row = conn.execute(
        "SELECT s.track_id, s.car_id, l.trace_path"
        " FROM sessions s JOIN laps l ON l.session_id = s.id"
        " WHERE l.is_clean = 1 ORDER BY l.id LIMIT 1"
    ).fetchone()
    conn.close()
    return int(row["track_id"]), int(row["car_id"]), row["trace_path"]


def _add_community_lap(
    db_path,
    *,
    g61_id: str = "g61-test",
    lap_time: float = 55.0,
    duration: float = 55.0,
    driver: str = "Community Racer",
):
    """Вставить community-круг связки (trace переиспользует локальный файл).

    Возвращает (track_id, car_id). refs kind='community' НЕ пишется — для этого
    надо запустить ingest.analyse (он и отвечает за поддержку refs в синке).
    """
    track_id, car_id, local_trace = _link(db_path)
    conn = db.connect(db_path, ensure_schema=False)
    conn.execute(
        "INSERT INTO community_laps"
        " (track_id, car_id, g61_lap_id, driver_name, lap_time, duration_s, trace_path)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (track_id, car_id, g61_id, driver, lap_time, duration, local_trace),
    )
    conn.commit()
    conn.close()
    return track_id, car_id


def _reanalyse(db_path):
    """Перезапустить ingest.analyse — допишет refs kind='community' при наличии кругов."""
    conn = db.connect(db_path, ensure_schema=False)
    ingest.analyse(conn)
    conn.close()


def _another_clean_lap_id(db_path, not_this: int) -> int:
    conn = db.connect(db_path, ensure_schema=False)
    row = conn.execute(
        "SELECT id FROM laps WHERE is_clean = 1 AND id != ? ORDER BY id LIMIT 1",
        (not_this,),
    ).fetchone()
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


def test_import_telemetry_endpoint_success(tmp_path, monkeypatch):
    db_path = tmp_path / "import_test.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    telem_dir = tmp_path / "telemetry"
    telem_dir.mkdir()
    build_ibt(telem_dir / "session.ibt", synth_session())

    res = api.import_telemetry(api.ImportRequest(path=str(telem_dir)))
    assert res["ok"] is True
    assert res["imported_files"] == 1
    assert res["laps_imported"] > 0
    assert res["stats"] is not None


def test_import_telemetry_endpoint_missing_dir(tmp_path, monkeypatch):
    db_path = tmp_path / "import_test.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    with pytest.raises(api.HTTPException) as exc:
        api.import_telemetry(api.ImportRequest(path=str(tmp_path / "nonexistent")))
    assert exc.value.status_code == 400


def test_list_session_and_track_car_threads(api_db):
    from iracing_coach.ai import store
    conn = db.connect(api_db, ensure_schema=False)
    session = conn.execute("SELECT id, track_id, car_id FROM sessions LIMIT 1").fetchone()
    thread_id = store.create_thread(conn, session["id"], "openai_compat", "test-model", {"test": True})
    store.save_messages(conn, thread_id, [api.Message(role="assistant", text="Привет!")])
    conn.close()

    s_threads = api.list_session_threads(session["id"])
    assert len(s_threads) == 1
    assert s_threads[0]["id"] == thread_id
    assert s_threads[0]["message_count"] == 1

    tc_threads = api.list_track_car_threads(session["track_id"], session["car_id"])
    assert len(tc_threads) == 1
    assert tc_threads[0]["id"] == thread_id


def test_sessions_carry_track_and_car_ids(api_db):
    """Список сессий отдаёт обе половины связки трасса+машина.

    По ней `analysis.html` берёт историю чатов инженера
    (`/api/tracks/{track}/cars/{car}/threads`). Без `car_id` условие в
    `loadEngineerContext` не срабатывает и список молча падает на запасной путь
    «треды этой сессии» — кросс-сессионная история не показывается вовсе, а
    каждый пункт подписан «Эта сессия».
    """
    rows = api.sessions()
    assert rows
    for row in rows:
        assert row["track_id"] is not None
        assert row["car_id"] is not None


def test_ai_status_exposes_default_question():
    """Дефолтный вопрос отдаётся фронту, а не дублируется в разметке.

    `analysis.html` прячет из истории треда первый автосгенерированный вопрос,
    сравнивая его с дефолтом. Дефолт живёт в `engineer.DEFAULT_QUESTION`, и
    единственный способ узнать его в браузере — эта ручка: копия в JS разъедется
    с питоновской при первой же правке текста.
    """
    from iracing_coach.ai import engineer

    assert api.ai_status()["default_question"] == engineer.DEFAULT_QUESTION


def test_analysis_page_does_not_use_python_only_names():
    """Разметка и JS не должны ссылаться на питоновские константы.

    `DEFAULT_QUESTION` — имя из `ai/engineer.py`; в браузере его нет, и обращение
    к нему валит `loadThread` с `ReferenceError`.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    web = root / "web"
    page = (web / "analysis.html").read_text("utf-8") if (web / "analysis.html").exists() else ""
    script = (web / "app" / "analysis.js").read_text("utf-8") if (web / "app" / "analysis.js").exists() else ""
    if page:
        assert "DEFAULT_QUESTION" not in page
    if script:
        assert "DEFAULT_QUESTION" not in script

    assert "DEFAULT_QUESTION" not in page
    assert "DEFAULT_QUESTION" not in script


# -- Этап 3 Garage61: compare / lap_ideal / lap_detail с community-эталоном -----


def test_compare_default_is_best_from_refs(api_db):
    """compare без параметра — против локального best из refs (обратная совместимость)."""
    out = api.compare(_clean_lap_id(api_db))
    assert out["reference_kind"] == "best"
    assert out["reference_lap_id"] is not None
    assert len(out["delta"]) > 0
    assert isinstance(out["per_turn"], list)


def test_compare_with_explicit_best_string(api_db):
    """compare?reference=best — эталон из refs (без laps-join)."""
    out = api.compare(_clean_lap_id(api_db), reference="best")
    assert out["reference_kind"] == "best"
    assert out["reference_lap_id"] is not None


def test_compare_with_int_reference_is_backward_compatible(api_db):
    """compare?reference=<lap_id> — int трактуется как lap_id, kind всегда 'best'."""
    lap_id = _clean_lap_id(api_db)
    other = _another_clean_lap_id(api_db, lap_id)
    out = api.compare(lap_id, reference=other)
    assert out["reference_kind"] == "best"
    assert out["reference_lap_id"] == other


def test_compare_with_community_reference(api_db):
    """compare?reference=community — эталон из refs, lap_id=None (чужой круг)."""
    _add_community_lap(api_db, lap_time=55.0, duration=55.0)
    _reanalyse(api_db)

    out = api.compare(_clean_lap_id(api_db), reference="community")
    assert out["reference_kind"] == "community"
    assert out["reference_lap_id"] is None
    assert out["reference_time"] == pytest.approx(55.0)
    assert out["reference_duration"] == pytest.approx(55.0)
    assert len(out["delta"]) > 0
    assert len(out["per_turn"]) == 3  # три поворота синтетической трассы


def test_compare_rejects_invalid_string_reference(api_db):
    """compare?reference=invalid — 422, понятное сообщение."""
    with pytest.raises(api.HTTPException) as exc:
        api.compare(_clean_lap_id(api_db), reference="invalid")
    assert exc.value.status_code == 422


def test_compare_community_404_when_no_ref(api_db):
    """community-эталона нет в refs — 404, а не падение с KeyError."""
    with pytest.raises(api.HTTPException) as exc:
        api.compare(_clean_lap_id(api_db), reference="community")
    assert exc.value.status_code == 404


def test_lap_detail_reference_kind_best_without_community(api_db):
    """Без community refs в lap_detail — reference_kind='best', lap_id указан."""
    out = api.lap_detail(_clean_lap_id(api_db))
    assert out["reference_kind"] == "best"
    assert out["reference_lap_id"] is not None


def test_lap_detail_reference_kind_community_has_priority(api_db):
    """Есть и best, и community refs — lap_detail отдаёт community (приоритет)."""
    _add_community_lap(api_db, lap_time=55.0, duration=55.0)
    _reanalyse(api_db)

    out = api.lap_detail(_clean_lap_id(api_db))
    assert out["reference_kind"] == "community"
    assert out["reference_lap_id"] is None  # чужой круг не лежит в laps


def test_lap_ideal_includes_community_segments(api_db):
    """include_community=True (по умолчанию) — сегмент через линию берётся из community.

    synth_session даёт 3 одинаковых локальных круга; community_duration=55 < local
    duration ~60. Третий сегмент (через линию старт-финиш) у community короче
    (segment_duration зависит от lap_time на участке через линию), поэтому
    хотя бы один сегмент идеала окажется community.
    """
    _add_community_lap(api_db, lap_time=55.0, duration=55.0, driver="Carol Fastest")
    out = api.lap_ideal(_clean_lap_id(api_db), scope="all", include_community=True)
    assert out["included_community"] is True
    community_segs = [s for s in out["segments"] if s["source_kind"] == "community"]
    assert community_segs, "должен быть хотя бы один сегмент из community"
    assert all(s["source_driver"] == "Carol Fastest" for s in community_segs)
    # best_real остаётся по local_rows — community не "мой" круг.
    assert all(s["source_kind"] == "local" or s["source_kind"] == "community"
               for s in out["segments"])


def test_lap_ideal_excludes_community_when_flag_false(api_db):
    """include_community=False — идеал только по своим кругам (прежнее поведение)."""
    _add_community_lap(api_db, lap_time=55.0, duration=55.0)
    out = api.lap_ideal(_clean_lap_id(api_db), scope="all", include_community=False)
    assert out["included_community"] is False
    assert all(s["source_kind"] == "local" for s in out["segments"])
    assert all(s["source_driver"] == "" for s in out["segments"])


def test_lap_ideal_session_scope_ignores_community(api_db):
    """scope='session' — community не включается (не привязаны к сессии)."""
    _add_community_lap(api_db, lap_time=55.0, duration=55.0)
    out = api.lap_ideal(_clean_lap_id(api_db), scope="session", include_community=True)
    assert out["included_community"] is False
    assert all(s["source_kind"] == "local" for s in out["segments"])



