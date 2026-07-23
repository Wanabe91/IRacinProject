"""Провайдеры LLM: перевод нейтральных типов и разбор стрима.

Сеть не нужна: перевод — чистые функции, а стрим гоняется на подставном клиенте.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from iracing_coach.ai import backends
from iracing_coach.ai.provider import Message, TextChunk, ToolCall, TurnEnd


def test_to_anthropic_batches_tool_results_into_one_user_message():
    messages = [
        Message(role="user", text="досье"),
        Message(role="assistant", text="смотрю",
                tool_calls=(ToolCall("c1", "tyre_detail", {"corner": "LF"}),
                            ToolCall("c2", "notes", {}))),
        Message(role="tool", text="{'a': 1}", tool_call_id="c1", tool_name="tyre_detail"),
        Message(role="tool", text="[]", tool_call_id="c2", tool_name="notes"),
    ]
    out = backends.to_anthropic_messages(messages)

    assert out[0] == {"role": "user", "content": "досье"}
    # Ассистент: текстовый блок плюс два tool_use.
    assert out[1]["role"] == "assistant"
    kinds = [b["type"] for b in out[1]["content"]]
    assert kinds == ["text", "tool_use", "tool_use"]
    assert out[1]["content"][1] == {"type": "tool_use", "id": "c1",
                                    "name": "tyre_detail", "input": {"corner": "LF"}}
    # Два результата инструментов — в одном сообщении пользователя.
    assert out[2]["role"] == "user"
    result_ids = [b["tool_use_id"] for b in out[2]["content"]]
    assert result_ids == ["c1", "c2"]


def test_to_anthropic_tools_maps_parameters_to_input_schema():
    tools = [{"name": "notes", "description": "заметки",
              "parameters": {"type": "object", "properties": {}}}]
    assert backends.to_anthropic_tools(tools) == [
        {"name": "notes", "description": "заметки",
         "input_schema": {"type": "object", "properties": {}}}
    ]


def test_to_openai_messages_encodes_tool_calls_and_results():
    messages = [
        Message(role="user", text="досье"),
        Message(role="assistant", text="смотрю",
                tool_calls=(ToolCall("c1", "tyre_detail", {"corner": "LF"}),)),
        Message(role="tool", text="{'a': 1}", tool_call_id="c1", tool_name="tyre_detail"),
    ]
    out = backends.to_openai_messages("СИСТЕМА", messages)

    assert out[0] == {"role": "system", "content": "СИСТЕМА"}
    assert out[1]["role"] == "user"
    call = out[2]["tool_calls"][0]
    assert call["id"] == "c1" and call["type"] == "function"
    assert call["function"]["name"] == "tyre_detail"
    assert json.loads(call["function"]["arguments"]) == {"corner": "LF"}
    assert out[3] == {"role": "tool", "tool_call_id": "c1", "content": "{'a': 1}"}


def test_to_openai_tools_wraps_in_function():
    tools = [{"name": "notes", "description": "заметки", "parameters": {"type": "object"}}]
    assert backends.to_openai_tools(tools) == [
        {"type": "function",
         "function": {"name": "notes", "description": "заметки",
                      "parameters": {"type": "object"}}}
    ]
