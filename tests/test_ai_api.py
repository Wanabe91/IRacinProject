"""HTTP-ручки ИИ-слоя на TestClient.

Сеть не нужна: `build_provider` подменён на `FakeProvider` с записанным
сценарием, поэтому проверяется весь путь — досье, тред, разбор кадров SSE,
сохранение истории — без обращения к настоящему провайдеру.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from conftest import build_ibt, synth_session
from iracing_coach import api, db, ingest, settings as app_settings
from iracing_coach.ai import config as ai_config
from iracing_coach.ai.provider import FakeProvider, TextChunk, ToolCall


@pytest.fixture
def client(tmp_path, monkeypatch, fake_keyring):
    """Синтетическая база из одной сессии плюс TestClient поверх приложения."""
    db_path = tmp_path / "iracing.db"
    conn = db.connect(db_path)
    ibt = build_ibt(tmp_path / "synth.ibt", synth_session())
    ingest.import_file(conn, ibt, tmp_path / "laps")
    ingest.analyse(conn)
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    from iracing_coach.webdata import auth, credentials  # noqa: E402
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    auth.reset()
    return TestClient(api.app)


@pytest.fixture
def cfg():
    return ai_config.AiConfig(kind="openai_compat", model="fake-model", max_tool_rounds=4)


@pytest.fixture
def configured(monkeypatch, cfg):
    """Провайдер «настроен»: `load` отдаёт конфиг, ключ не требуется."""
    monkeypatch.setattr(api.ai_config, "load", lambda path=None: cfg)
    return cfg


def _use_script(monkeypatch, *turns):
    """Подменить build_provider фейком с заданным сценарием ходов."""
    monkeypatch.setattr(
        api.ai_config, "build_provider",
        lambda c: FakeProvider(script=[list(turn) for turn in turns], model=c.model),
    )


def _sse_frames(text: str) -> list[dict]:
    """Разобрать тело SSE в список полезных нагрузок кадров."""
    frames = []
    for block in text.split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data:"):
                frames.append(json.loads(line[len("data:"):].strip()))
    return frames


def _first_session_id(client: TestClient) -> int:
    return client.get("/api/sessions").json()[0]["id"]


# -- статус и сетап ----------------------------------------------------------


def test_status_reports_configured(client, configured):
    body = client.get("/api/ai/status").json()
    assert body["configured"] is True
    assert body["model"] == "fake-model"


def test_status_not_configured(client, monkeypatch):
    monkeypatch.setattr(api.ai_config, "load", lambda path=None: None)
    body = client.get("/api/ai/status").json()
    assert body["configured"] is False


def test_setup_endpoint_returns_flat_setup(client):
    sid = _first_session_id(client)
    resp = client.get(f"/api/sessions/{sid}/setup")
    assert resp.status_code == 200
    setup = resp.json()["setup"]
    # Сетап из CarSetup синтетической session info попал в ручку.
    assert any(p["path"] == "Chassis.LeftFront.Camber" for p in setup)


def test_setup_missing_session_is_404(client):
    assert client.get("/api/sessions/9999/setup").status_code == 404


# -- разбор сессии стримом ---------------------------------------------------


def test_engineer_streams_text_tool_and_persists(client, configured, monkeypatch):
    _use_script(
        monkeypatch,
        [TextChunk("Смотрю круги. "), ToolCall("c1", "lap_list", {})],
        [TextChunk("Готово.")],
    )
    sid = _first_session_id(client)
    resp = client.post(f"/api/sessions/{sid}/engineer", json={"question": "что с машиной?"})
    assert resp.status_code == 200

    frames = _sse_frames(resp.text)
    kinds = [f["type"] for f in frames]
    assert "text" in kinds and "tool" in kinds
    assert kinds[-1] == "done"

    text = "".join(f["text"] for f in frames if f["type"] == "text")
    assert "Смотрю круги" in text and "Готово" in text
    tool = next(f for f in frames if f["type"] == "tool")
    assert tool["name"] == "lap_list"

    # История треда сохранена: user (досье), ход ассистента, результат инструмента.
    thread_id = frames[-1]["thread_id"]
    hist = client.get(f"/api/threads/{thread_id}").json()
    roles = [m["role"] for m in hist["messages"]]
    assert roles[0] == "user" and "assistant" in roles and "tool" in roles
    assert hist["thread"]["model"] == "fake-model"


def test_engineer_not_configured_is_clean_error(client, monkeypatch):
    monkeypatch.setattr(api.ai_config, "load", lambda path=None: None)
    sid = _first_session_id(client)
    resp = client.post(f"/api/sessions/{sid}/engineer", json={"question": "x"})
    assert resp.status_code == 503
    assert resp.json()["detail"]


# -- дозапрос по треду -------------------------------------------------------


def test_followup_appends_tail_without_rewriting_history(client, configured, monkeypatch):
    _use_script(monkeypatch, [TextChunk("Первый разбор.")])
    sid = _first_session_id(client)
    first = _sse_frames(client.post(f"/api/sessions/{sid}/engineer", json={"question": "q1"}).text)
    thread_id = first[-1]["thread_id"]

    _use_script(monkeypatch, [TextChunk("Уточнение.")])
    resp = client.post(f"/api/threads/{thread_id}/messages", json={"question": "q2"})
    frames = _sse_frames(resp.text)
    assert frames[-1] == {"type": "done", "thread_id": thread_id}
    assert "Уточнение." in "".join(f["text"] for f in frames if f["type"] == "text")

    contents = [m["content"] for m in client.get(f"/api/threads/{thread_id}").json()["messages"]]
    assert "q2" in contents and "Уточнение." in contents
    # Первый разбор на месте — хвост дописан, старое не перезаписано.
    assert "Первый разбор." in contents


def test_followup_rejects_blank_question(client, configured, monkeypatch):
    _use_script(monkeypatch, [TextChunk("разбор")])
    sid = _first_session_id(client)
    first = _sse_frames(client.post(f"/api/sessions/{sid}/engineer", json={"question": "q"}).text)
    thread_id = first[-1]["thread_id"]
    resp = client.post(f"/api/threads/{thread_id}/messages", json={"question": "   "})
    assert resp.status_code == 422


def test_thread_not_found_is_404(client, configured, monkeypatch):
    _use_script(monkeypatch, [TextChunk("x")])
    assert client.post("/api/threads/9999/messages", json={"question": "q"}).status_code == 404


# -- название треда ----------------------------------------------------------
#
# Второй ход в сценарии достаётся вызову `ai.title.compose`: движок инженера
# останавливается на ходе без инструментов, а имя треда считается отдельным
# запросом уже после него.


def test_thread_is_named_after_the_answer(client, configured, monkeypatch):
    """Кадр `title` идёт ПОСЛЕ `done` и попадает в список чатов.

    Порядок важен: имя — ещё один поход к модели, и до него ответ уже дорисован.
    Иначе готовый разбор лишнюю секунду висит под спиннером ради подписи слева.
    """
    _use_script(
        monkeypatch,
        [TextChunk("Машина недоворачивает на входе в третий.")],
        [TextChunk("Недостаточная поворачиваемость")],
    )
    sid = _first_session_id(client)
    frames = _sse_frames(client.post(f"/api/sessions/{sid}/engineer", json={"question": "q"}).text)

    kinds = [f["type"] for f in frames]
    assert kinds[-2:] == ["done", "title"]
    thread_id = frames[-1]["thread_id"]
    assert frames[-1]["title"] == "Недостаточная поворачиваемость"

    threads = client.get(f"/api/sessions/{sid}/threads").json()
    assert [t["title"] for t in threads if t["id"] == thread_id] == ["Недостаточная поворачиваемость"]


def test_unnamed_thread_still_completes(client, configured, monkeypatch):
    """Модель не назвала тему — разбор всё равно готов и сохранён.

    Имя треда — украшение; товар это ответ, и пустой заголовок не повод рвать
    стрим или показывать пилоту ошибку.
    """
    _use_script(monkeypatch, [TextChunk("Разбор.")], [TextChunk("   ")])
    sid = _first_session_id(client)
    frames = _sse_frames(client.post(f"/api/sessions/{sid}/engineer", json={"question": "q"}).text)

    assert [f["type"] for f in frames][-1] == "done"
    assert not [f for f in frames if f["type"] == "title"]
    threads = client.get(f"/api/sessions/{sid}/threads").json()
    assert threads[0]["title"] == ""


def test_followup_does_not_rename_thread(client, configured, monkeypatch):
    """Тема считается один раз. Дозапрос её не пересчитывает — иначе пункт в
    списке переименовывается под руками, а на каждый вопрос уходит лишний вызов."""
    _use_script(monkeypatch, [TextChunk("Первый разбор.")], [TextChunk("Тема первая")])
    sid = _first_session_id(client)
    first = _sse_frames(client.post(f"/api/sessions/{sid}/engineer", json={"question": "q1"}).text)
    thread_id = first[-1]["thread_id"]

    _use_script(monkeypatch, [TextChunk("Уточнение.")], [TextChunk("Тема вторая")])
    frames = _sse_frames(client.post(f"/api/threads/{thread_id}/messages", json={"question": "q2"}).text)

    assert frames[-1] == {"type": "done", "thread_id": thread_id}
    threads = client.get(f"/api/sessions/{sid}/threads").json()
    assert [t["title"] for t in threads if t["id"] == thread_id] == ["Тема первая"]


def test_delete_thread(client, configured, monkeypatch):
    """Удаление треда через DELETE /api/threads/{thread_id} стирает его из истории."""
    _use_script(monkeypatch, [TextChunk("Тестовый разбор.")], [TextChunk("Тема для удаления")])
    sid = _first_session_id(client)
    first = _sse_frames(client.post(f"/api/sessions/{sid}/engineer", json={"question": "q1"}).text)
    thread_id = first[-1]["thread_id"]

    # Проверяем, что тред существует
    assert client.get(f"/api/threads/{thread_id}").status_code == 200

    # Удаляем тред
    del_resp = client.delete(f"/api/threads/{thread_id}")
    assert del_resp.status_code == 200
    assert del_resp.json() == {"status": "ok", "deleted_thread_id": thread_id}

    # Проверяем, что больше не найдется
    assert client.get(f"/api/threads/{thread_id}").status_code == 404
    threads = client.get(f"/api/sessions/{sid}/threads").json()
    assert not any(t["id"] == thread_id for t in threads)

    # Повторное удаление возвращает 404
    assert client.delete(f"/api/threads/{thread_id}").status_code == 404

