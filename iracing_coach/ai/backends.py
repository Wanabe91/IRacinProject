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
DEFAULT_MAX_TOKENS = 8192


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


# -- провайдеры --------------------------------------------------------------


class AnthropicProvider:
    """Claude через официальный SDK. `client` можно передать (для тестов)."""

    name = "anthropic"

    def __init__(self, model: str, api_key: str, max_tokens: int = DEFAULT_MAX_TOKENS,
                 timeout: float | None = None, client=None) -> None:
        self.model = model
        self._max_tokens = max_tokens
        if client is None:
            import anthropic  # ленивый импорт: без запроса к инженеру SDK не нужен
            kwargs = {"api_key": api_key}
            if timeout is not None:
                kwargs["timeout"] = timeout
            client = anthropic.Anthropic(**kwargs)
        self._client = client

    def stream(self, system: str, messages, tools) -> Iterator:
        import time
        import anthropic

        kwargs = {
            "model": self.model,
            "max_tokens": self._max_tokens,
            "system": system,
            "messages": to_anthropic_messages(messages),
        }
        if tools:
            kwargs["tools"] = to_anthropic_tools(tools)

        max_retries = 3
        for attempt in range(max_retries):
            try:
                with self._client.messages.stream(**kwargs) as stream:
                    for text in stream.text_stream:
                        yield TextChunk(text)
                    final = stream.get_final_message()
                break
            except anthropic.RateLimitError as exc:
                if attempt == max_retries - 1:
                    raise
                time.sleep(3 * (attempt + 1))

        for block in final.content:
            if getattr(block, "type", None) == "tool_use":
                yield ToolCall(id=block.id, name=block.name, arguments=dict(block.input))
        yield TurnEnd()


class OpenAICompatProvider:
    """OpenAI-совместимый эндпоинт (в т.ч. локальная модель) через SDK openai.

    Ключ у локальных эндпоинтов часто не нужен, но `openai.OpenAI` требует
    непустой — подставляем заглушку, эндпоинт её игнорирует.
    """

    name = "openai_compat"

    def __init__(self, model: str, api_key: str | None = None, base_url: str | None = None,
                 max_tokens: int = DEFAULT_MAX_TOKENS, timeout: float | None = None,
                 client=None) -> None:
        self.model = model
        self._max_tokens = max_tokens
        if client is None:
            import openai  # ленивый импорт
            kwargs = {"api_key": api_key or "not-needed", "base_url": base_url}
            if timeout is not None:
                kwargs["timeout"] = timeout
            client = openai.OpenAI(**kwargs)
        self._client = client

    def stream(self, system: str, messages, tools) -> Iterator:
        import time
        import openai

        kwargs = {
            "model": self.model,
            "max_tokens": self._max_tokens,
            "messages": to_openai_messages(system, messages),
            "stream": True,
        }
        if tools:
            kwargs["tools"] = to_openai_tools(tools)
            kwargs["tool_choice"] = "auto"

        max_retries = 3
        chunks_stream = None
        for attempt in range(max_retries):
            try:
                chunks_stream = self._client.chat.completions.create(**kwargs)
                break
            except (openai.RateLimitError, Exception) as exc:
                is_rate_limit = isinstance(exc, openai.RateLimitError) or "429" in str(exc) or "overloaded" in str(exc).lower()
                if is_rate_limit and attempt < max_retries - 1:
                    time.sleep(3 * (attempt + 1))
                    continue
                raise

        frags: dict[int, dict] = {}
        for chunk in chunks_stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if getattr(delta, "content", None):
                yield TextChunk(delta.content)
            for tc in (getattr(delta, "tool_calls", None) or []):
                frag = frags.setdefault(tc.index, {"id": None, "name": None, "args": ""})
                if tc.id:
                    frag["id"] = tc.id
                if tc.function and tc.function.name:
                    frag["name"] = tc.function.name
                if tc.function and tc.function.arguments:
                    frag["args"] += tc.function.arguments

        for index in sorted(frags):
            frag = frags[index]
            args = json.loads(frag["args"]) if frag["args"].strip() else {}
            yield ToolCall(id=frag["id"] or f"call_{index}", name=frag["name"], arguments=args)
        yield TurnEnd()

