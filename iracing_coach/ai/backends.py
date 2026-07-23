"""Реальные провайдеры LLM: Anthropic и OpenAI-совместимый.

Отдельный модуль, а не `provider.py`: тот импортируется транзитивно из `api.py`
(через `config`) и должен остаться без SDK. Пакеты `anthropic`/`openai`
импортируются **лениво** внутри классов провайдеров, поэтому подгружаются на
первом запросе к инженеру, а не при старте приложения; `config.build_provider`
тоже импортирует этот модуль лениво.

Функции перевода нейтральных типов (`Message`, `ToolCall`) в форматы API —
чистые и SDK не требуют: на них держатся юнит-тесты без сети.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence

from .provider import Message, TextChunk, ToolCall, TurnEnd

#: Потолок токенов ответа за один ход. Ответ инженера короткий; цикл инструментов
#: всё равно делает несколько ходов.
DEFAULT_MAX_TOKENS = 4096


# -- перевод нейтральных типов -> Anthropic ----------------------------------


def to_anthropic_tools(tools: Sequence[dict]) -> list[dict]:
    return [
        {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
        for t in tools
    ]


def to_anthropic_messages(messages: Sequence[Message]) -> list[dict]:
    """Нейтральную историю — в messages Anthropic.

    Результаты инструментов, идущие подряд, собираются в одно сообщение
    пользователя: Anthropic требует все `tool_result` одного хода ассистента в
    одном сообщении.
    """
    out: list[dict] = []
    i = 0
    n = len(messages)
    while i < n:
        m = messages[i]
        if m.role == "tool":
            results = []
            while i < n and messages[i].role == "tool":
                t = messages[i]
                results.append({
                    "type": "tool_result",
                    "tool_use_id": t.tool_call_id,
                    "content": t.text,
                })
                i += 1
            out.append({"role": "user", "content": results})
            continue
        if m.role == "assistant" and m.tool_calls:
            content: list[dict] = []
            if m.text:
                content.append({"type": "text", "text": m.text})
            for tc in m.tool_calls:
                content.append({
                    "type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.arguments,
                })
            out.append({"role": "assistant", "content": content})
        else:
            out.append({"role": m.role, "content": m.text})
        i += 1
    return out


# -- перевод нейтральных типов -> OpenAI -------------------------------------


def to_openai_tools(tools: Sequence[dict]) -> list[dict]:
    return [
        {"type": "function",
         "function": {"name": t["name"], "description": t["description"],
                      "parameters": t["parameters"]}}
        for t in tools
    ]


def to_openai_messages(system: str, messages: Sequence[Message]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        if m.role == "tool":
            out.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.text})
        elif m.role == "assistant" and m.tool_calls:
            out.append({
                "role": "assistant",
                "content": m.text or None,
                "tool_calls": [
                    {"id": tc.id, "type": "function",
                     "function": {"name": tc.name, "arguments": json.dumps(tc.arguments, ensure_ascii=False)}}
                    for tc in m.tool_calls
                ],
            })
        else:
            out.append({"role": m.role, "content": m.text})
    return out
