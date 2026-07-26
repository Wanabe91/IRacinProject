"""Запись тредов и сообщений ИИ-слоя.

Единственная пишущая точка ИИ-слоя: и HTTP-ручка, и CLI сохраняют разбор
одинаково, поэтому логика тут, а не продублирована в двух местах. Разделение
обязанностей ИИ-слоя держится так: `facts.py` читает числа, `journal.py`
экспортирует тройки для обучения (тоже только читает), `store.py` — пишет.

Историю для дозапроса читаем здесь же и сплющиваем до текстовых ходов: `ai_messages`
не хранит id и аргументы вызовов инструментов, поэтому дословно переиграть пары
tool_use/tool_result нельзя (см. раздел 3 спеки M4). Берём только строки
`user`/`assistant`; инструменты модель при необходимости зовёт заново, а первая
строка `user` уже несёт полный текст досье — контекст сохраняется без миграции схемы.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence

from .provider import Message


def create_thread(
    conn: sqlite3.Connection,
    session_id: int,
    provider_name: str,
    model: str,
    dossier: dict,
) -> int:
    """Создать тред и вернуть его id. `dossier` пишется ровно в том виде, что видит
    модель, — из него собирается журнал для будущего обучения."""
    cursor = conn.execute(
        "INSERT INTO ai_threads (session_id, provider, model, dossier) VALUES (?, ?, ?, ?)",
        (session_id, provider_name, model, json.dumps(dossier, ensure_ascii=False)),
    )
    conn.commit()
    return int(cursor.lastrowid)


def save_messages(conn: sqlite3.Connection, thread_id: int, messages: Sequence[Message]) -> None:
    """Дописать сообщения в тред. Аргументы и id вызовов инструментов не хранятся
    (схема их не держит) — только роль, текст и имя инструмента."""
    conn.executemany(
        "INSERT INTO ai_messages (thread_id, role, content, tool_name) VALUES (?, ?, ?, ?)",
        [(thread_id, m.role, m.text, m.tool_name) for m in messages],
    )
    conn.commit()


def set_title(conn: sqlite3.Connection, thread_id: int, title: str) -> None:
    """Записать тему треда — один раз, при первом ответе.

    Условие «ещё не названо» стоит в самом `UPDATE`, а не в вызывающем коде:
    дозапросы идут по тому же треду, и каждый мог бы переименовать чат под свою
    реплику — пилот увидел бы, как ветка в списке меняет название под ним.
    Проверка на стороне вызова разъехалась бы между HTTP-ручкой и CLI, а
    `store.py` — единственная пишущая точка слоя. Пустая тема не записывается
    вовсе: она не название, а лишь заняла бы место настоящему.
    """
    title = title.strip()
    if not title:
        return
    conn.execute(
        "UPDATE ai_threads SET title = ? WHERE id = ? AND title = ''",
        (title, thread_id),
    )
    conn.commit()


def load_history(conn: sqlite3.Connection, thread_id: int) -> list[Message]:
    """Сплющенная история треда для дозапроса: только текстовые ходы user/assistant.

    Строки `tool` и пустые ходы ассистента (чистый вызов инструмента без текста)
    пропускаются — переигрывать их нечем и незачем.
    """
    rows = conn.execute(
        "SELECT role, content FROM ai_messages WHERE thread_id = ?"
        " AND role IN ('user', 'assistant') ORDER BY id",
        (thread_id,),
    ).fetchall()
    return [Message(role=r["role"], text=r["content"]) for r in rows if r["content"].strip()]
