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


# -- разбор стрима на подставных клиентах -------------------------------------


class _FakeAnthropicStream:
    """Контекст-менеджер как у client.messages.stream: текст плюс финальное сообщение."""

    def __init__(self, texts, tool_uses):
        self._texts = texts
        self._final = SimpleNamespace(content=[
            SimpleNamespace(type="tool_use", id=tu[0], name=tu[1], input=tu[2])
            for tu in tool_uses
        ])
        self.seen = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    @property
    def text_stream(self):
        return iter(self._texts)

    def get_final_message(self):
        return self._final


class _FakeAnthropicClient:
    def __init__(self, texts, tool_uses):
        self._texts = texts
        self._tool_uses = tool_uses
        self.calls = []
        self.messages = SimpleNamespace(stream=self._stream)

    def _stream(self, **kwargs):
        self.calls.append(kwargs)
        return _FakeAnthropicStream(self._texts, self._tool_uses)


def test_anthropic_stream_yields_text_then_tool_then_end():
    client = _FakeAnthropicClient(
        texts=["Смотрю ", "шины."],
        tool_uses=[("c1", "tyre_detail", {"corner": "LF"})],
    )
    provider = backends.AnthropicProvider(model="claude-sonnet-5", api_key="x", client=client)
    events = list(provider.stream("СИСТЕМА", [Message(role="user", text="досье")],
                                  [{"name": "tyre_detail", "description": "d", "parameters": {}}]))

    assert [e.text for e in events if isinstance(e, TextChunk)] == ["Смотрю ", "шины."]
    calls = [e for e in events if isinstance(e, ToolCall)]
    assert len(calls) == 1 and calls[0].name == "tyre_detail" and calls[0].arguments == {"corner": "LF"}
    assert isinstance(events[-1], TurnEnd)
    # Системный промпт и инструменты дошли до клиента в формате Anthropic.
    assert client.calls[0]["system"] == "СИСТЕМА"
    assert client.calls[0]["tools"][0]["input_schema"] == {}


class _FakeOpenAIClient:
    def __init__(self, chunks):
        self._chunks = chunks
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        return iter(self._chunks)


def _openai_chunk(content=None, tool_calls=None):
    delta = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])


def _openai_tc(index, tc_id=None, name=None, args=None):
    return SimpleNamespace(index=index, id=tc_id,
                           function=SimpleNamespace(name=name, arguments=args))


def test_openai_stream_assembles_fragmented_tool_call():
    chunks = [
        _openai_chunk(content="Смотрю "),
        _openai_chunk(content="шины."),
        _openai_chunk(tool_calls=[_openai_tc(0, tc_id="c1", name="tyre_detail", args='{"cor')]),
        _openai_chunk(tool_calls=[_openai_tc(0, args='ner": "LF"}')]),
    ]
    client = _FakeOpenAIClient(chunks)
    provider = backends.OpenAICompatProvider(model="local", client=client)
    events = list(provider.stream("СИСТЕМА", [Message(role="user", text="досье")],
                                  [{"name": "tyre_detail", "description": "d", "parameters": {}}]))

    assert [e.text for e in events if isinstance(e, TextChunk)] == ["Смотрю ", "шины."]
    calls = [e for e in events if isinstance(e, ToolCall)]
    assert len(calls) == 1
    assert calls[0].id == "c1" and calls[0].name == "tyre_detail"
    assert calls[0].arguments == {"corner": "LF"}
    assert isinstance(events[-1], TurnEnd)
    # Инструменты переданы в формате OpenAI.
    assert client.calls[0]["tools"][0]["type"] == "function"


def test_openai_stream_without_tools_omits_tool_params():
    client = _FakeOpenAIClient([_openai_chunk(content="готово")])
    provider = backends.OpenAICompatProvider(model="local", client=client)
    list(provider.stream("С", [Message(role="user", text="д")], []))
    assert "tools" not in client.calls[0]
    assert "tool_choice" not in client.calls[0]


# -- timeout доходит до реального клиента SDK ---------------------------------


def test_anthropic_provider_forwards_timeout_to_client():
    provider = backends.AnthropicProvider(model="m", api_key="k", timeout=12.5)
    assert provider._client.timeout == 12.5


def test_openai_compat_provider_forwards_timeout_to_client():
    provider = backends.OpenAICompatProvider(model="m", timeout=12.5)
    assert provider._client.timeout == 12.5
