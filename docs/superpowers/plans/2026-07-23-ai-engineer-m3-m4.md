# ИИ-инженер: реальные провайдеры и панель — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Довести подсистему A (ИИ-инженер по сетапу) до конца: реальные провайдеры LLM (Anthropic + OpenAI-совместимый) и панель инженера в дашборде анализа.

**Architecture:** Нейтральный протокол `LlmProvider` уже есть; добавляем две SDK-реализации в новом `ai/backends.py` (ленивый импорт SDK). `config.build_provider` выбирает реализацию. `engineer.py` получает продолжение треда. `api.py` отдаёт пять ручек, две из них — SSE-стрим поверх `engineer`. Панель в `web/analysis.html` читает стрим через `fetch()`+`ReadableStream`. Схема БД не меняется.

**Tech Stack:** Python 3.14, FastAPI, `anthropic` SDK, `openai` SDK, SQLite, Vue 3 (без сборки), pytest.

## Прогресс (остановлено 2026-07-23)

Выполняется субагентами (superpowers:subagent-driven-development), ветка `feat/ai-engineer`. Каждая задача — свой коммит, проверена ревью-субагентом.

- ✅ **Task 1** — зависимости `anthropic`/`openai` (`511072f`)
- ✅ **Task 2** — функции перевода нейтральных типов (`3c9fb04`)
- ✅ **Task 3** — классы провайдеров `AnthropicProvider`/`OpenAICompatProvider` и разбор стрима (`1066bdc`)
- ✅ **Task 4** — `config.build_provider` (`9f62c1e`; усиление теста ключа `1b5ea48`)
- ⬜ **Task 5** — рефактор `engineer.py` (`_run_loop` + `continue_thread`)
- ⬜ **Task 6** — CLI-команда `engineer <session_id>`
- ⬜ **Task 7** — ручки `/api/ai/status` и `/api/sessions/{id}/setup`
- ⬜ **Task 8** — SSE `POST /api/sessions/{id}/engineer`
- ⬜ **Task 9** — дозапрос `POST /api/threads/{id}/messages` и история `GET /api/threads/{id}`
- ⬜ **Task 10** — панель инженера в `web/analysis.html`

M3-остаток (реальные провайдеры) готов и покрыт тестами; осталось подключить цикл дозапроса в `engineer.py`, CLI-команду и весь M4 (HTTP + фронт). **Возобновлять с Task 5.**

## Global Constraints

- Python `>= 3.14`, менеджер пакетов `uv`; тесты — `uv run pytest`.
- ИИ-слой строго надстроечный: `api.py` не импортирует `ai/backends`; `backends` подгружается **лениво только внутри `config.build_provider`**.
- `facts.py` — единственная дорога к числам (Инвариант 2). Провайдеры и ручки ИИ только читают БД/Parquet, пилотское (`turns.source='manual'`, `turn_notes`) не трогают.
- Тесты не ходят в сеть: провайдеры тестируются на подставных клиентах и `FakeProvider`; SDK в тестах не конструируются с реальными вызовами.
- Схема БД версии 4 не меняется; `setups`, `ai_threads`, `ai_messages` уже существуют.
- Ключ API никогда не хранится в файле — только имя переменной окружения (`ai.toml`).
- Комментарии и текст — по-русски, как в остальном коде.
- Модель провайдера берётся из `ai.toml` — не зашивать модель в код.

---

## Файловая структура

- Create: `iracing_coach/ai/backends.py` — `AnthropicProvider`, `OpenAICompatProvider`, чистые функции перевода нейтральных типов в форматы API. Ленивый импорт `anthropic`/`openai` внутри классов; сами функции перевода SDK не требуют.
- Modify: `iracing_coach/ai/config.py` — реализовать `build_provider`.
- Modify: `iracing_coach/ai/engineer.py` — выделить `_run_loop`, добавить `continue_thread`.
- Modify: `iracing_coach/cli.py` — команда `engineer`.
- Modify: `iracing_coach/api.py` — пять ручек ИИ + SSE-помощники.
- Modify: `web/analysis.html` — панель инженера.
- Modify: `pyproject.toml` — зависимости `anthropic`, `openai`.
- Create test: `tests/test_backends.py` — перевод и стрим провайдеров.
- Modify test: `tests/test_ai.py` — `continue_thread`, `build_provider`.
- Create test: `tests/test_ai_http.py` — ручки ИИ (status, setup, engineer, messages, thread).

---

### Task 1: Зависимости

**Files:**
- Modify: `pyproject.toml:6-14`

**Interfaces:**
- Produces: пакеты `anthropic` и `openai` доступны для импорта в рантайме.

- [ ] **Step 1: Добавить зависимости**

В `pyproject.toml` в список `dependencies` (после `"scipy>=1.18.0",`) добавить две строки:

```toml
    "anthropic>=0.69.0",
    "openai>=1.60.0",
```

- [ ] **Step 2: Установить**

Run: `uv sync`
Expected: локбез ошибок; в выводе видно, что `anthropic` и `openai` (и их зависимости) добавлены.

- [ ] **Step 3: Проверить импорт**

Run: `uv run python -c "import anthropic, openai; print(anthropic.__version__, openai.__version__)"`
Expected: печатает две версии, без трейсбека.

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml uv.lock
git commit -m "chore: добавить anthropic и openai SDK для провайдеров ИИ-инженера"
```

---

### Task 2: Функции перевода нейтральных типов (backends.py)

Чистые функции перевода — ядро провайдеров и самая багоопасная часть. Тестируются без SDK и без сети.

**Files:**
- Create: `iracing_coach/ai/backends.py`
- Test: `tests/test_backends.py`

**Interfaces:**
- Consumes: `iracing_coach.ai.provider.Message`, `ToolCall`.
- Produces:
  - `to_anthropic_messages(messages: Sequence[Message]) -> list[dict]`
  - `to_anthropic_tools(tools: Sequence[dict]) -> list[dict]`
  - `to_openai_messages(system: str, messages: Sequence[Message]) -> list[dict]`
  - `to_openai_tools(tools: Sequence[dict]) -> list[dict]`

- [ ] **Step 1: Написать падающие тесты**

Create `tests/test_backends.py`:

```python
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
```

- [ ] **Step 2: Запустить — тесты падают**

Run: `uv run pytest tests/test_backends.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'iracing_coach.ai.backends'`.

- [ ] **Step 3: Написать функции перевода**

Create `iracing_coach/ai/backends.py`:

```python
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
```

- [ ] **Step 4: Запустить — тесты проходят**

Run: `uv run pytest tests/test_backends.py -q`
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/ai/backends.py tests/test_backends.py
git commit -m "feat: перевод нейтральных типов провайдера в форматы Anthropic и OpenAI"
```

---

### Task 3: Классы провайдеров и разбор стрима

**Files:**
- Modify: `iracing_coach/ai/backends.py`
- Test: `tests/test_backends.py`

**Interfaces:**
- Consumes: функции перевода из Task 2; `TextChunk`, `ToolCall`, `TurnEnd`.
- Produces:
  - `AnthropicProvider(model: str, api_key: str, max_tokens: int = DEFAULT_MAX_TOKENS, client=None)` с `name="anthropic"`, атрибутом `model`, методом `stream(system, messages, tools) -> Iterator[ProviderEvent]`.
  - `OpenAICompatProvider(model: str, api_key: str | None = None, base_url: str | None = None, max_tokens: int = DEFAULT_MAX_TOKENS, client=None)` с `name="openai_compat"`, `model`, `stream(...)`.
  - Оба принимают готовый `client` (для тестов) — тогда SDK не импортируется.

- [ ] **Step 1: Написать падающие тесты стрима**

Добавить в конец `tests/test_backends.py`:

```python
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
```

- [ ] **Step 2: Запустить — новые тесты падают**

Run: `uv run pytest tests/test_backends.py -q`
Expected: FAIL — `AttributeError: module 'iracing_coach.ai.backends' has no attribute 'AnthropicProvider'`.

- [ ] **Step 3: Написать классы провайдеров**

Добавить в конец `iracing_coach/ai/backends.py`:

```python
# -- провайдеры --------------------------------------------------------------


class AnthropicProvider:
    """Claude через официальный SDK. `client` можно передать (для тестов)."""

    name = "anthropic"

    def __init__(self, model: str, api_key: str, max_tokens: int = DEFAULT_MAX_TOKENS,
                 client=None) -> None:
        self.model = model
        self._max_tokens = max_tokens
        if client is None:
            import anthropic  # ленивый импорт: без запроса к инженеру SDK не нужен
            client = anthropic.Anthropic(api_key=api_key)
        self._client = client

    def stream(self, system: str, messages, tools) -> Iterator:
        kwargs = {
            "model": self.model,
            "max_tokens": self._max_tokens,
            "system": system,
            "messages": to_anthropic_messages(messages),
        }
        if tools:
            kwargs["tools"] = to_anthropic_tools(tools)
        with self._client.messages.stream(**kwargs) as stream:
            for text in stream.text_stream:
                yield TextChunk(text)
            final = stream.get_final_message()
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
                 max_tokens: int = DEFAULT_MAX_TOKENS, client=None) -> None:
        self.model = model
        self._max_tokens = max_tokens
        if client is None:
            import openai  # ленивый импорт
            client = openai.OpenAI(api_key=api_key or "not-needed", base_url=base_url)
        self._client = client

    def stream(self, system: str, messages, tools) -> Iterator:
        kwargs = {
            "model": self.model,
            "max_tokens": self._max_tokens,
            "messages": to_openai_messages(system, messages),
            "stream": True,
        }
        if tools:
            kwargs["tools"] = to_openai_tools(tools)
            kwargs["tool_choice"] = "auto"

        frags: dict[int, dict] = {}
        for chunk in self._client.chat.completions.create(**kwargs):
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
```

- [ ] **Step 4: Запустить — тесты проходят**

Run: `uv run pytest tests/test_backends.py -q`
Expected: 7 passed.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/ai/backends.py tests/test_backends.py
git commit -m "feat: провайдеры AnthropicProvider и OpenAICompatProvider со стримингом"
```

---

### Task 4: `config.build_provider`

**Files:**
- Modify: `iracing_coach/ai/config.py:102-113`
- Test: `tests/test_ai.py`

**Interfaces:**
- Consumes: `AiConfig`, `api_key`, `backends.AnthropicProvider`/`OpenAICompatProvider`.
- Produces: `build_provider(config: AiConfig) -> LlmProvider` — возвращает провайдер нужного типа; `ProviderError`, если для `anthropic` не задан ключ или `kind` неизвестен.

- [ ] **Step 1: Написать падающие тесты**

Добавить в конец `tests/test_ai.py`:

```python
# -- сборка реального провайдера ---------------------------------------------


def test_build_provider_openai_compat(monkeypatch):
    cfg = config.AiConfig(kind="openai_compat", model="local", base_url="http://localhost:11434/v1")
    provider = config.build_provider(cfg)
    assert provider.name == "openai_compat" and provider.model == "local"


def test_build_provider_anthropic_needs_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_KEY_TEST", raising=False)
    cfg = config.AiConfig(kind="anthropic", model="claude-sonnet-5", api_key_env="ANTHROPIC_KEY_TEST")
    with pytest.raises(ProviderError, match="ключ"):
        config.build_provider(cfg)


def test_build_provider_anthropic_with_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_KEY_TEST", "sk-test")
    cfg = config.AiConfig(kind="anthropic", model="claude-sonnet-5", api_key_env="ANTHROPIC_KEY_TEST")
    provider = config.build_provider(cfg)
    assert provider.name == "anthropic" and provider.model == "claude-sonnet-5"
```

- [ ] **Step 2: Запустить — тесты падают**

Run: `uv run pytest tests/test_ai.py -k build_provider -q`
Expected: FAIL — `build_provider` бросает заглушку `ProviderError("провайдер ... ещё не подключён ...")`.

- [ ] **Step 3: Реализовать build_provider**

Заменить тело `build_provider` в `iracing_coach/ai/config.py` (строки 102-113):

```python
def build_provider(config: AiConfig) -> LlmProvider:
    """Собрать провайдер по конфигу.

    `backends` импортируется лениво: без реального запроса к инженеру SDK не
    нужны, а `api.py` не должен тянуть их транзитивно (Инвариант надстроечности).
    """
    if config.kind == "anthropic":
        from .backends import AnthropicProvider
        key = api_key(config)
        if not key:
            env = config.api_key_env or "(имя переменной не задано в ai.toml)"
            raise ProviderError(
                f"ключ Anthropic не найден: задай переменную окружения {env}"
            )
        return AnthropicProvider(model=config.model, api_key=key)
    if config.kind == "openai_compat":
        from .backends import OpenAICompatProvider
        return OpenAICompatProvider(
            model=config.model, api_key=api_key(config), base_url=config.base_url or None
        )
    raise ProviderError(f"неизвестный провайдер {config.kind!r}")
```

- [ ] **Step 4: Запустить — тесты проходят**

Run: `uv run pytest tests/test_ai.py -k build_provider -q`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/ai/config.py tests/test_ai.py
git commit -m "feat: config.build_provider собирает реальный провайдер по ai.toml"
```

---

### Task 5: Продолжение треда в engineer.py

**Files:**
- Modify: `iracing_coach/ai/engineer.py:108-151`
- Test: `tests/test_ai.py`

**Interfaces:**
- Consumes: `Message`, `_first_message`, `_drain_turn`, `run_tool`, события.
- Produces:
  - `_run_loop(provider, facts, messages: list[Message], max_tool_rounds) -> Iterator[EngineerEvent]`
  - `run(provider, facts, dossier_text, question=None, max_tool_rounds=8)` — поведение прежнее.
  - `continue_thread(provider, facts, history: list[Message], question: str, max_tool_rounds=8) -> Iterator[EngineerEvent]` — засевает `history + [user question]`.

- [ ] **Step 1: Написать падающий тест**

Добавить в `tests/test_ai.py` (рядом с тестами инженера). В начале файла к импорту из `provider` добавить `Message`:

```python
from iracing_coach.ai.provider import FakeProvider, Message, ProviderError, TextChunk, ToolCall
```

Тест:

```python
def test_continue_thread_appends_question_to_history(facts):
    provider = FakeProvider(script=[[TextChunk("Задние в порядке.")]])
    history = [
        Message(role="user", text="ДОСЬЕ\n\n---\nчто с машиной?"),
        Message(role="assistant", text="Перед перегрет."),
    ]
    events = list(engineer.continue_thread(provider, facts, history, "а задние?"))

    said = "".join(e.text for e in events if isinstance(e, engineer.Say))
    done = [e for e in events if isinstance(e, engineer.Done)]
    assert "Задние" in said and done
    # Провайдер увидел историю плюс новый вопрос последним сообщением.
    seen = provider.seen[0]
    assert seen[-1].role == "user" and seen[-1].text == "а задние?"
    assert len(seen) == 3
    # Done несёт всю историю; ручка сохранит хвост после len(history).
    assert len(done[0].messages) == len(history) + 2  # +вопрос +ответ ассистента
```

- [ ] **Step 2: Запустить — тест падает**

Run: `uv run pytest tests/test_ai.py -k continue_thread -q`
Expected: FAIL — `AttributeError: module 'iracing_coach.ai.engineer' has no attribute 'continue_thread'`.

- [ ] **Step 3: Рефактор + continue_thread**

Заменить `run` в `iracing_coach/ai/engineer.py` (строки 108-151) на общий цикл и две обёртки:

```python
def _run_loop(
    provider: LlmProvider,
    facts,
    messages: list[Message],
    max_tool_rounds: int,
) -> Iterator[EngineerEvent]:
    """Гонять «спросить модель → выполнить инструменты → вернуть результаты».

    `messages` дополняется по ходу и отдаётся в `Done` для сохранения.
    """
    rounds = 0
    while True:
        text = ""
        calls: tuple[ToolCall, ...] = ()
        for item in _drain_turn(provider, SYSTEM_PROMPT, messages):
            if isinstance(item, Say):
                yield item
            else:
                text, calls = item

        messages.append(Message(role="assistant", text=text, tool_calls=calls))

        if not calls:
            break

        for call in calls:
            result = run_tool(facts, call.name, call.arguments)
            messages.append(Message(
                role="tool", text=repr(result),
                tool_call_id=call.id, tool_name=call.name,
            ))
            yield ToolInvoked(call.name, call.arguments, result)

        rounds += 1
        if rounds >= max_tool_rounds:
            yield Truncated(rounds)
            break

    yield Done(messages)


def run(
    provider: LlmProvider,
    facts,
    dossier_text: str,
    question: str | None = None,
    max_tool_rounds: int = 8,
) -> Iterator[EngineerEvent]:
    """Первый разбор сессии: досье в первом ходе, дальше — цикл инструментов.

    `facts` — `SessionFacts` той же сессии, что и досье.
    """
    messages: list[Message] = [_first_message(dossier_text, question)]
    yield from _run_loop(provider, facts, messages, max_tool_rounds)


def continue_thread(
    provider: LlmProvider,
    facts,
    history: list[Message],
    question: str,
    max_tool_rounds: int = 8,
) -> Iterator[EngineerEvent]:
    """Дозапрос в существующем треде: к истории добавляется новый вопрос.

    История приходит сплющенной до текстовых ходов (см. api._load_history):
    досье уже в первом сообщении, инструменты модель при нужде зовёт заново.
    """
    messages: list[Message] = list(history) + [Message(role="user", text=question)]
    yield from _run_loop(provider, facts, messages, max_tool_rounds)
```

- [ ] **Step 4: Запустить — новый и старые тесты инженера проходят**

Run: `uv run pytest tests/test_ai.py -q`
Expected: все прежние тесты инженера плюс `test_continue_thread_appends_question_to_history` — passed.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/ai/engineer.py tests/test_ai.py
git commit -m "feat: engineer.continue_thread для дозапросов в треде"
```

---

### Task 6: CLI-команда `engineer`

**Files:**
- Modify: `iracing_coach/cli.py`
- Test: `tests/test_ai.py`

**Interfaces:**
- Consumes: `db.connect`, `ai.config.load`/`build_provider`, `ai.dossier`, `ai.engineer.run`, `SessionFacts`.
- Produces: `cmd_engineer(args) -> int`; подкоманда `engineer <session_id>`.

- [ ] **Step 1: Написать падающий тест**

Добавить в `tests/test_ai.py`. Импорт вверху:

```python
from iracing_coach import cli
from iracing_coach.ai import config as ai_config
```

Тест (использует уже существующую фикстуру `facts`, чтобы получить готовую БД и id сессии; берём путь БД и сессию из неё):

```python
def test_cli_engineer_streams_to_stdout(facts, monkeypatch, capsys, tmp_path):
    # У facts своя БД; переиспользуем её путь и сессию.
    db_path = tmp_path / "test.db"
    session_id = facts.session_id

    monkeypatch.setattr(ai_config, "load", lambda path=None: ai_config.AiConfig(
        kind="openai_compat", model="local"))
    monkeypatch.setattr(ai_config, "build_provider",
                        lambda cfg: FakeProvider(script=[[TextChunk("Перед перегрет.")]]))

    args = cli.build_parser().parse_args(["--db", str(db_path), "engineer", str(session_id)])
    code = cli.cmd_engineer(args)

    out = capsys.readouterr().out
    assert code == 0 and "Перед перегрет." in out
```

- [ ] **Step 2: Запустить — тест падает**

Run: `uv run pytest tests/test_ai.py -k cli_engineer -q`
Expected: FAIL — `AttributeError: module 'iracing_coach.cli' has no attribute 'cmd_engineer'`.

- [ ] **Step 3: Реализовать команду**

В `iracing_coach/cli.py` добавить импорты вверху (после `from . import db, ingest`):

```python
from .ai import config as ai_config, dossier as ai_dossier, engineer as ai_engineer
from .ai.engineer import Say, ToolInvoked, Truncated, Done
from .ai.facts import FactsError, SessionFacts
from .ai.provider import ProviderError
```

Добавить функцию (перед `build_parser`):

```python
def cmd_engineer(args: argparse.Namespace) -> int:
    """Разбор сессии инженером в терминал; сохраняет тред как HTTP-ручка."""
    try:
        cfg = ai_config.load()
    except ProviderError as exc:
        print(f"провайдер не настроен: {exc}", file=sys.stderr)
        return 2
    if cfg is None:
        print("провайдер не настроен — заполни ai.toml (см. ai.example.toml)", file=sys.stderr)
        return 2

    conn = db.connect(args.db, ensure_schema=False)
    try:
        db.check_version(conn)
        facts = SessionFacts(conn, args.session_id)
        doss = ai_dossier.build(facts)
        dossier_text = ai_dossier.render(doss)
    except FactsError as exc:
        print(f"нет данных: {exc}", file=sys.stderr)
        conn.close()
        return 2

    import json as _json
    cur = conn.execute(
        "INSERT INTO ai_threads (session_id, provider, model, dossier) VALUES (?, ?, ?, ?)",
        (args.session_id, cfg.kind, cfg.model, _json.dumps(doss, ensure_ascii=False)),
    )
    conn.commit()
    thread_id = int(cur.lastrowid)

    try:
        provider = ai_config.build_provider(cfg)
    except ProviderError as exc:
        print(f"провайдер не готов: {exc}", file=sys.stderr)
        conn.close()
        return 2

    try:
        for ev in ai_engineer.run(provider, facts, dossier_text, None, cfg.max_tool_rounds):
            if isinstance(ev, Say):
                print(ev.text, end="", flush=True)
            elif isinstance(ev, ToolInvoked):
                print(f"\n  · {ev.name}({ev.arguments})", file=sys.stderr)
            elif isinstance(ev, Truncated):
                print(f"\n  · достигнут потолок раундов ({ev.rounds})", file=sys.stderr)
            elif isinstance(ev, Done):
                for m in ev.messages:
                    conn.execute(
                        "INSERT INTO ai_messages (thread_id, role, content, tool_name)"
                        " VALUES (?, ?, ?, ?)",
                        (thread_id, m.role, m.text, m.tool_name),
                    )
                conn.commit()
        print()
    except ProviderError as exc:
        print(f"\nпровайдер отвалился: {exc}", file=sys.stderr)
        conn.close()
        return 1
    conn.close()
    return 0
```

В `build_parser` добавить подкоманду (перед `return parser`):

```python
    engineer = sub.add_parser("engineer", help="разбор сессии ИИ-инженером в терминал")
    engineer.add_argument("session_id", type=int, help="id сессии из stats/дашборда")
    engineer.set_defaults(func=cmd_engineer)
```

- [ ] **Step 4: Запустить — тест проходит**

Run: `uv run pytest tests/test_ai.py -k cli_engineer -q`
Expected: 1 passed.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/cli.py tests/test_ai.py
git commit -m "feat: CLI-команда engineer — разбор сессии в терминал"
```

---

### Task 7: Ручки статуса и сетапа

**Files:**
- Modify: `iracing_coach/api.py`
- Test: `tests/test_ai_http.py`

**Interfaces:**
- Consumes: `_provider_view()` (уже есть), `_conn()`, `SessionFacts`.
- Produces:
  - `GET /api/ai/status` → `ai_status() -> dict` (форма как у `_provider_view`).
  - `GET /api/sessions/{id}/setup` → `session_setup(session_id) -> dict` = `{"session_id", "setup": [...]}`.

- [ ] **Step 1: Написать падающие тесты**

Create `tests/test_ai_http.py`:

```python
"""Ручки ИИ-слоя на синтетической базе.

Ручки вызываются как обычные функции (декоратор FastAPI отдаёт исходную).
Провайдер подменяется на FakeProvider — сеть не нужна. Стрим SSE читается прямо
из StreamingResponse.body_iterator: это синхронный генератор, TestClient не нужен.
"""

from __future__ import annotations

import json

import pytest

from conftest import build_ibt, synth_session
from iracing_coach import api, db, ingest
from iracing_coach.ai import config as ai_config
from iracing_coach.ai.provider import FakeProvider, TextChunk, ToolCall


@pytest.fixture
def api_db(tmp_path, monkeypatch):
    db_path = tmp_path / "iracing.db"
    conn = db.connect(db_path)
    ibt = build_ibt(tmp_path / "synth.ibt", synth_session())
    ingest.import_file(conn, ibt, tmp_path / "laps")
    ingest.analyse(conn)
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    return db_path


def _session_id(db_path) -> int:
    conn = db.connect(db_path, ensure_schema=False)
    row = conn.execute("SELECT id FROM sessions ORDER BY id LIMIT 1").fetchone()
    conn.close()
    return int(row["id"])


def test_ai_status_reports_not_configured(api_db, monkeypatch):
    monkeypatch.setattr(ai_config, "load", lambda path=None: None)
    out = api.ai_status()
    assert out["configured"] is False


def test_session_setup_returns_flat_paths(api_db):
    out = api.session_setup(_session_id(api_db))
    assert out["session_id"] == _session_id(api_db)
    # CarSetup из SAMPLE_SESSION_INFO разобран в плоские пути.
    paths = {p["path"] for p in out["setup"]}
    assert "Chassis.LeftFront.Camber" in paths


def test_session_setup_missing_session_404(api_db):
    with pytest.raises(api.HTTPException) as exc:
        api.session_setup(999999)
    assert exc.value.status_code == 404
```

- [ ] **Step 2: Запустить — тесты падают**

Run: `uv run pytest tests/test_ai_http.py -q`
Expected: FAIL — `AttributeError: module 'iracing_coach.api' has no attribute 'ai_status'`.

- [ ] **Step 3: Добавить ручки**

В `iracing_coach/api.py` добавить импорты (рядом с существующими импортами `ai`):

```python
from .ai import dossier as ai_dossier, engineer as ai_engineer
from .ai.engineer import Done, Say, ToolInvoked, Truncated
from .ai.facts import FactsError, SessionFacts
from .ai.provider import Message
```

(У файла уже есть `from .ai import config as ai_config` и `from .ai.provider import ProviderError`.)

Добавить в конец `api.py` (перед `if WEB_DIR.exists():`), секцию ИИ:

```python
# -- ИИ-инженер --------------------------------------------------------------


@app.get("/api/ai/status")
def ai_status() -> dict:
    """Настроен ли провайдер: фронт по этому решает, рисовать ли панель."""
    return _provider_view()


@app.get("/api/sessions/{session_id}/setup")
def session_setup(session_id: int) -> dict:
    """Сетап сессии плоскими путями. Пустой список ⇒ фронт предложит reparse."""
    with _conn() as conn:
        try:
            facts = SessionFacts(conn, session_id)
        except FactsError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {"session_id": session_id, "setup": facts.setup()}
```

- [ ] **Step 4: Запустить — тесты проходят**

Run: `uv run pytest tests/test_ai_http.py -q`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/api.py tests/test_ai_http.py
git commit -m "feat: ручки /api/ai/status и /api/sessions/{id}/setup"
```

---

### Task 8: Стрим разбора — `POST /api/sessions/{id}/engineer`

**Files:**
- Modify: `iracing_coach/api.py`
- Test: `tests/test_ai_http.py`

**Interfaces:**
- Consumes: `SessionFacts`, `ai_dossier.build/render`, `ai_config.build_provider`, `ai_engineer.run`, события инженера, `db.connect`.
- Produces:
  - `EngineerAsk(BaseModel)` с полем `question: str | None = None`.
  - `_require_provider() -> AiConfig` (или `HTTPException`).
  - `_sse(payload: dict) -> str`, `_create_thread(conn, session_id, cfg, dossier) -> int`, `_persist_messages(conn, thread_id, messages)`, `_engineer_sse(conn, thread_id, events, persist_from) -> Iterator[str]`.
  - `POST /api/sessions/{id}/engineer` → `start_engineer(session_id, body) -> StreamingResponse`.

- [ ] **Step 1: Написать падающие тесты**

Добавить в `tests/test_ai_http.py`:

```python
def _fake_provider(monkeypatch, script):
    monkeypatch.setattr(ai_config, "load",
                        lambda path=None: ai_config.AiConfig(kind="openai_compat", model="local"))
    monkeypatch.setattr(ai_config, "build_provider", lambda cfg: FakeProvider(script=script))


def _frames(response):
    """Разобрать SSE-кадры из StreamingResponse (синхронный генератор)."""
    out = []
    for chunk in response.body_iterator:
        for part in chunk.split("\n\n"):
            part = part.strip()
            if part.startswith("data: "):
                out.append(json.loads(part[len("data: "):]))
    return out


def test_engineer_streams_text_and_persists(api_db, monkeypatch):
    _fake_provider(monkeypatch, [[TextChunk("Перед перегрет.")]])
    sid = _session_id(api_db)
    resp = api.start_engineer(sid, api.EngineerAsk(question=None))
    frames = _frames(resp)

    kinds = [f["type"] for f in frames]
    assert kinds[0] == "thread" and "text" in kinds and kinds[-1] == "done"
    thread_id = frames[0]["thread_id"]

    # Сообщения сохранены в ai_messages.
    conn = db.connect(api_db, ensure_schema=False)
    rows = conn.execute(
        "SELECT role, content FROM ai_messages WHERE thread_id = ? ORDER BY id", (thread_id,)
    ).fetchall()
    conn.close()
    assert any(r["role"] == "assistant" and "Перед перегрет." in r["content"] for r in rows)


def test_engineer_runs_tool_and_reports_activity(api_db, monkeypatch):
    _fake_provider(monkeypatch, [
        [TextChunk("Смотрю."), ToolCall("c1", "lap_list", {})],
        [TextChunk("Готово.")],
    ])
    sid = _session_id(api_db)
    frames = _frames(api.start_engineer(sid, api.EngineerAsk(question=None)))
    assert any(f["type"] == "tool" and f["name"] == "lap_list" for f in frames)


def test_engineer_not_configured_503(api_db, monkeypatch):
    monkeypatch.setattr(ai_config, "load", lambda path=None: None)
    with pytest.raises(api.HTTPException) as exc:
        api.start_engineer(_session_id(api_db), api.EngineerAsk(question=None))
    assert exc.value.status_code == 503
```

- [ ] **Step 2: Запустить — тесты падают**

Run: `uv run pytest tests/test_ai_http.py -k engineer -q`
Expected: FAIL — `AttributeError: module 'iracing_coach.api' has no attribute 'start_engineer'`.

- [ ] **Step 3: Реализовать SSE-помощники и ручку**

В `iracing_coach/api.py` добавить импорт вверху:

```python
import json as _json
from fastapi.responses import FileResponse, StreamingResponse
```

(Строку `from fastapi.responses import FileResponse` заменить на форму с `StreamingResponse`.)

Добавить в секцию ИИ (после `session_setup`):

```python
class EngineerAsk(BaseModel):
    """Необязательный вопрос к инженеру. Пусто ⇒ дефолтный разбор."""

    question: str | None = None


def _require_provider() -> ai_config.AiConfig:
    """Провайдер настроен и готов — иначе HTTP-ошибка до открытия стрима."""
    try:
        cfg = ai_config.load()
    except ProviderError as exc:
        raise HTTPException(400, str(exc)) from exc
    if cfg is None:
        raise HTTPException(503, "провайдер LLM не настроен — задай его на странице настроек")
    if cfg.kind == "anthropic" and not ai_config.api_key(cfg):
        env = cfg.api_key_env or "(имя переменной не задано)"
        raise HTTPException(400, f"ключ Anthropic не найден: задай переменную окружения {env}")
    return cfg


def _sse(payload: dict) -> str:
    return f"data: {_json.dumps(payload, ensure_ascii=False)}\n\n"


def _create_thread(conn: sqlite3.Connection, session_id: int,
                   cfg: ai_config.AiConfig, dossier: dict) -> int:
    cur = conn.execute(
        "INSERT INTO ai_threads (session_id, provider, model, dossier) VALUES (?, ?, ?, ?)",
        (session_id, cfg.kind, cfg.model, _json.dumps(dossier, ensure_ascii=False)),
    )
    conn.commit()
    return int(cur.lastrowid)


def _persist_messages(conn: sqlite3.Connection, thread_id: int, messages) -> None:
    for m in messages:
        conn.execute(
            "INSERT INTO ai_messages (thread_id, role, content, tool_name) VALUES (?, ?, ?, ?)",
            (thread_id, m.role, m.text, m.tool_name),
        )
    conn.commit()


def _engineer_sse(conn: sqlite3.Connection, thread_id: int, events, persist_from: int):
    """Кадры SSE поверх событий инженера; сохранение хвоста на Done.

    Ошибку модели посреди стрима отдаём кадром `error`, а не 500: заголовки уже
    ушли, и единственный способ сообщить клиенту — кадр в теле. Поэтому широкий
    `except` здесь оправдан; поломку пишем в лог.
    """
    try:
        yield _sse({"type": "thread", "thread_id": thread_id})
        done = None
        for ev in events:
            if isinstance(ev, Say):
                yield _sse({"type": "text", "text": ev.text})
            elif isinstance(ev, ToolInvoked):
                yield _sse({"type": "tool", "name": ev.name, "arguments": ev.arguments})
            elif isinstance(ev, Truncated):
                yield _sse({"type": "truncated", "rounds": ev.rounds})
            elif isinstance(ev, Done):
                done = ev
        if done is not None:
            _persist_messages(conn, thread_id, done.messages[persist_from:])
            yield _sse({"type": "done", "thread_id": thread_id})
    except Exception as exc:  # noqa: BLE001 — см. docstring: сообщить клиенту в теле
        log.exception("разбор инженера оборвался")
        yield _sse({"type": "error", "detail": str(exc)})
    finally:
        conn.close()


def _open_read_conn() -> sqlite3.Connection:
    """Читающее соединение с проверкой версии; закрывает и бросает при расхождении."""
    conn = db.connect(db.DEFAULT_DB_PATH, ensure_schema=False)
    try:
        db.check_version(conn)
    except db.SchemaVersionError as exc:
        conn.close()
        raise HTTPException(500, str(exc)) from exc
    return conn


@app.post("/api/sessions/{session_id}/engineer")
def start_engineer(session_id: int, body: EngineerAsk | None = None) -> StreamingResponse:
    """Создать тред и стримить разбор сессии (SSE)."""
    cfg = _require_provider()
    conn = _open_read_conn()
    try:
        facts = SessionFacts(conn, session_id)
        dossier = ai_dossier.build(facts)
        dossier_text = ai_dossier.render(dossier)
    except FactsError as exc:
        conn.close()
        raise HTTPException(404, str(exc)) from exc

    thread_id = _create_thread(conn, session_id, cfg, dossier)
    provider = ai_config.build_provider(cfg)
    question = body.question if body else None
    events = ai_engineer.run(provider, facts, dossier_text, question, cfg.max_tool_rounds)
    return StreamingResponse(
        _engineer_sse(conn, thread_id, events, persist_from=0),
        media_type="text/event-stream",
    )
```

- [ ] **Step 4: Запустить — тесты проходят**

Run: `uv run pytest tests/test_ai_http.py -k engineer -q`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/api.py tests/test_ai_http.py
git commit -m "feat: SSE-ручка POST /api/sessions/{id}/engineer с сохранением треда"
```

---

### Task 9: Дозапрос и история треда

**Files:**
- Modify: `iracing_coach/api.py`
- Test: `tests/test_ai_http.py`

**Interfaces:**
- Consumes: `_require_provider`, `_open_read_conn`, `_engineer_sse`, `ai_engineer.continue_thread`, `Message`, `SessionFacts`.
- Produces:
  - `_load_history(conn, thread_id) -> list[Message]` — строки user/assistant, пустые ходы отброшены, подряд идущие одной роли слиты.
  - `POST /api/threads/{id}/messages` → `ask_thread(thread_id, body) -> StreamingResponse`.
  - `GET /api/threads/{id}` → `thread_detail(thread_id) -> dict`.

- [ ] **Step 1: Написать падающие тесты**

Добавить в `tests/test_ai_http.py`:

```python
def test_followup_continues_thread(api_db, monkeypatch):
    _fake_provider(monkeypatch, [[TextChunk("Перед перегрет.")]])
    sid = _session_id(api_db)
    first = _frames(api.start_engineer(sid, api.EngineerAsk(question=None)))
    thread_id = first[0]["thread_id"]

    _fake_provider(monkeypatch, [[TextChunk("Задние в норме.")]])
    frames = _frames(api.ask_thread(thread_id, api.EngineerAsk(question="а задние?")))
    said = "".join(f["text"] for f in frames if f["type"] == "text")
    assert "Задние в норме." in said

    detail = api.thread_detail(thread_id)
    roles = [m["role"] for m in detail["messages"]]
    # Первый разбор + вопрос + ответ: в истории есть новый вопрос пользователя.
    assert "а задние?" in "".join(m["content"] for m in detail["messages"] if m["role"] == "user")
    assert roles.count("assistant") >= 2


def test_followup_empty_question_422(api_db, monkeypatch):
    _fake_provider(monkeypatch, [[TextChunk("x")]])
    sid = _session_id(api_db)
    thread_id = _frames(api.start_engineer(sid, api.EngineerAsk(question=None)))[0]["thread_id"]
    with pytest.raises(api.HTTPException) as exc:
        api.ask_thread(thread_id, api.EngineerAsk(question="   "))
    assert exc.value.status_code == 422


def test_thread_detail_missing_404(api_db):
    with pytest.raises(api.HTTPException) as exc:
        api.thread_detail(999999)
    assert exc.value.status_code == 404
```

- [ ] **Step 2: Запустить — тесты падают**

Run: `uv run pytest tests/test_ai_http.py -k "followup or thread_detail" -q`
Expected: FAIL — `AttributeError: module 'iracing_coach.api' has no attribute 'ask_thread'`.

- [ ] **Step 3: Реализовать дозапрос и историю**

Добавить в секцию ИИ `iracing_coach/api.py` (после `start_engineer`):

```python
def _load_history(conn: sqlite3.Connection, thread_id: int) -> list[Message]:
    """История треда сплющенно: ходы user/assistant, пустые отброшены.

    Инструментальные ходы не восстанавливаются (id и аргументы не сохранены);
    досье уже лежит в первом сообщении, а детали модель дозапросит инструментами.
    Подряд идущие ходы одной роли слиты — так история остаётся чередующейся.
    """
    rows = conn.execute(
        "SELECT role, content FROM ai_messages"
        " WHERE thread_id = ? AND role IN ('user', 'assistant') ORDER BY id",
        (thread_id,),
    ).fetchall()
    history: list[Message] = []
    for r in rows:
        text = r["content"]
        if not text.strip():
            continue
        if history and history[-1].role == r["role"]:
            history[-1] = Message(role=r["role"], text=history[-1].text + "\n\n" + text)
        else:
            history.append(Message(role=r["role"], text=text))
    return history


@app.post("/api/threads/{thread_id}/messages")
def ask_thread(thread_id: int, body: EngineerAsk) -> StreamingResponse:
    """Дозапрос в существующем треде (SSE)."""
    question = (body.question or "").strip()
    if not question:
        raise HTTPException(422, "вопрос пустой")
    cfg = _require_provider()
    conn = _open_read_conn()
    try:
        thread = conn.execute(
            "SELECT id, session_id FROM ai_threads WHERE id = ?", (thread_id,)
        ).fetchone()
        if thread is None:
            raise HTTPException(404, "тред не найден")
        facts = SessionFacts(conn, int(thread["session_id"]))
        history = _load_history(conn, thread_id)
    except FactsError as exc:
        conn.close()
        raise HTTPException(404, str(exc)) from exc
    except HTTPException:
        conn.close()
        raise

    provider = ai_config.build_provider(cfg)
    events = ai_engineer.continue_thread(provider, facts, history, question, cfg.max_tool_rounds)
    return StreamingResponse(
        _engineer_sse(conn, thread_id, events, persist_from=len(history)),
        media_type="text/event-stream",
    )


@app.get("/api/threads/{thread_id}")
def thread_detail(thread_id: int) -> dict:
    """Метаданные треда и вся история сообщений."""
    with _conn() as conn:
        thread = conn.execute(
            "SELECT id, session_id, provider, model, created_at FROM ai_threads WHERE id = ?",
            (thread_id,),
        ).fetchone()
        if thread is None:
            raise HTTPException(404, "тред не найден")
        messages = [
            {"role": r["role"], "content": r["content"],
             "tool_name": r["tool_name"], "created_at": r["created_at"]}
            for r in conn.execute(
                "SELECT role, content, tool_name, created_at FROM ai_messages"
                " WHERE thread_id = ? ORDER BY id",
                (thread_id,),
            )
        ]
    return {"thread": dict(thread), "messages": messages}
```

- [ ] **Step 4: Запустить — тесты проходят**

Run: `uv run pytest tests/test_ai_http.py -q`
Expected: все тесты файла — passed.

- [ ] **Step 5: Прогнать весь набор**

Run: `uv run pytest -q`
Expected: всё зелёное (прежние 104 passed, 8 skipped плюс новые тесты).

- [ ] **Step 6: Commit**

```bash
git add iracing_coach/api.py tests/test_ai_http.py
git commit -m "feat: дозапрос POST /api/threads/{id}/messages и история GET /api/threads/{id}"
```

---

### Task 10: Панель инженера в дашборде

Фронт без юнит-тестов (Vue-страница без сборки) — проверяется в браузере через preview-инструменты.

**Files:**
- Modify: `web/analysis.html`

**Interfaces:**
- Consumes: ручки `GET /api/ai/status`, `GET /api/sessions/{id}/setup`, `POST /api/sessions/{id}/engineer`, `POST /api/threads/{id}/messages`.
- Produces: панель «AI Engineer» рядом с Time Suggestions, привязанная к выбранной сессии.

- [ ] **Step 1: Добавить CSS панели**

В `web/analysis.html` перед `@media (max-width: 900px)` (строка 435) вставить стили:

```css
  /* ---------- панель инженера ---------- */

  .ai-body { display: flex; flex-direction: column; gap: 12px; }

  .ai-answer {
    font-size: 14px;
    line-height: 1.45;
    color: var(--ink-2);
    white-space: pre-wrap;
    min-height: 20px;
  }

  .ai-tool {
    font-size: 12px;
    color: var(--muted);
    font-family: var(--display);
    letter-spacing: 1px;
  }

  .ai-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }

  .ai-btn {
    font-family: var(--display);
    font-weight: 600;
    font-size: 13px;
    letter-spacing: 1px;
    text-transform: uppercase;
    padding: 8px 16px;
    border-radius: 8px;
    cursor: pointer;
    background: rgba(255,45,45,.14);
    border: 1px solid rgba(255,45,45,.4);
    color: #ff7a7a;
  }

  .ai-btn.ghost { background: rgba(255,255,255,.03); border-color: rgba(255,255,255,.14); color: var(--ink-3); }
  .ai-btn:disabled { opacity: .5; cursor: default; }

  .ai-ask { display: flex; gap: 8px; }
  .ai-ask input {
    flex: 1;
    font-family: var(--body);
    font-size: 14px;
    color: var(--ink-2);
    background: rgba(255,255,255,.04);
    border: 1px solid rgba(255,255,255,.14);
    border-radius: 8px;
    padding: 8px 10px;
  }

  .ai-setup { max-height: 180px; overflow-y: auto; display: grid; grid-template-columns: 1fr auto; gap: 3px 12px; }
  .ai-setup-key { font-size: 12px; color: #9c9c9c; }
  .ai-setup-val { font-size: 12px; color: var(--ink-2); font-variant-numeric: tabular-nums; text-align: right; }

  .ai-hint { font-size: 13px; color: var(--muted); line-height: 1.4; }
  .ai-error { font-size: 13px; color: var(--bad); }
```

- [ ] **Step 2: Добавить разметку панели**

В `web/analysis.html` заменить открывающий тег ряда подсказок (строка 576) и вставить панель инженера как новый ряд сразу после ряда `row-wide` с Time Suggestions/Turns (после строки 618, перед комментарием «Ряд 4»). Вставить:

```html
  <!-- Ряд 3.5: ИИ-инженер по сетапу — привязан к сессии, не к кругу. -->
  <div class="panel accent" v-if="aiStatus">
    <div class="panel-head">
      <div class="panel-head" style="justify-content:flex-start;gap:8px;margin:0">
        <span class="title-dot"></span>
        <div class="panel-title lit">AI Engineer · Setup</div>
      </div>
      <button v-if="aiThreadId && !aiStreaming" type="button" class="ai-btn ghost" @click="resetEngineer">
        Пересобрать
      </button>
    </div>

    <div class="ai-body">
      <div v-if="!aiStatus.configured" class="ai-hint">
        Провайдер LLM не подключён. Задай его на
        <a href="/settings">странице настроек</a> — тогда инженер разберёт сессию.
      </div>

      <template v-else>
        <div v-if="!aiThreadId && !aiStreaming" class="ai-actions">
          <button type="button" class="ai-btn" @click="startEngineer">Разобрать сессию</button>
          <span class="panel-note">{{ aiStatus.model }} · {{ aiStatus.kind }}</span>
        </div>

        <div v-if="aiThreadId || aiStreaming">
          <div class="ai-answer">{{ aiAnswer || (aiStreaming ? '' : '—') }}</div>
          <div v-if="aiTool" class="ai-tool">· инженер смотрит: {{ aiTool }}</div>
        </div>

        <div v-if="aiError" class="ai-error">{{ aiError }}</div>

        <div v-if="aiThreadId && !aiStreaming" class="ai-ask">
          <input v-model="aiQuestion" type="text" placeholder="Спросить инженера…"
                 @keydown.enter="askEngineer" aria-label="Вопрос инженеру">
          <button type="button" class="ai-btn ghost" :disabled="!aiQuestion.trim()" @click="askEngineer">
            Спросить
          </button>
        </div>

        <div v-if="aiSetup.length">
          <div class="panel-note" style="margin:6px 0 4px">Сетап сессии</div>
          <div class="ai-setup">
            <template v-for="p in aiSetup" :key="p.path">
              <span class="ai-setup-key">{{ p.path }}</span>
              <span class="ai-setup-val">{{ p.raw }}</span>
            </template>
          </div>
        </div>
        <div v-else class="ai-hint">
          Сетап не найден — сессия импортирована до <code>reparse</code>.
          Выполни <code>uv run iracing-coach reparse</code>, чтобы инженер видел сетап.
        </div>
      </template>
    </div>
  </div>
```

- [ ] **Step 3: Добавить состояние и методы в setup()**

В `<script>` `web/analysis.html`, внутри `setup()`, после блока рефов (после строки 696, где `const refTrace = ref(null);`) добавить состояние:

```javascript
    // ---------- ИИ-инженер (привязан к сессии) ----------
    const aiStatus = ref(null);
    const aiThreadId = ref(null);
    const aiAnswer = ref("");
    const aiTool = ref("");
    const aiSetup = ref([]);
    const aiQuestion = ref("");
    const aiStreaming = ref(false);
    const aiError = ref(null);
    // Гонка стримов: события устаревшего треда/сессии отбрасываем.
    let aiSeq = 0;
```

Перед секцией «производные значения» (перед строкой 777 `const session = computed(...)`) добавить загрузку и методы:

```javascript
    // Статус провайдера — один раз при загрузке.
    onMounted(async () => {
      aiStatus.value = await optional(get("/api/ai/status"));
    });

    // Панель привязана к сессии: смена сессии сбрасывает тред и подтягивает сетап.
    watch(sessionId, async (id) => {
      aiThreadId.value = null;
      aiAnswer.value = "";
      aiTool.value = "";
      aiError.value = null;
      aiSetup.value = [];
      aiStreaming.value = false;
      aiSeq++;
      if (id == null) return;
      const s = await optional(get(`/api/sessions/${id}/setup`));
      aiSetup.value = s ? s.setup : [];
    });

    /** Прочитать SSE-поток POST-ручки. onFrame(obj) на каждый кадр data:. */
    async function streamSse(url, payload, seq, onFrame) {
      const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new ApiError(response.status, body?.detail ?? response.statusText);
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let sep;
        while ((sep = buffer.indexOf("\n\n")) !== -1) {
          const line = buffer.slice(0, sep).trim();
          buffer = buffer.slice(sep + 2);
          if (seq !== aiSeq) return; // тред устарел — бросаем
          if (line.startsWith("data: ")) onFrame(JSON.parse(line.slice(6)));
        }
      }
    }

    function _applyFrame(frame, seq) {
      if (seq !== aiSeq) return;
      if (frame.type === "thread") aiThreadId.value = frame.thread_id;
      else if (frame.type === "text") aiAnswer.value += frame.text;
      else if (frame.type === "tool") aiTool.value = frame.name;
      else if (frame.type === "truncated") aiTool.value = "";
      else if (frame.type === "done") aiTool.value = "";
      else if (frame.type === "error") aiError.value = frame.detail;
    }

    async function startEngineer() {
      const id = sessionId.value;
      if (id == null) return;
      const seq = ++aiSeq;
      aiThreadId.value = null;
      aiAnswer.value = "";
      aiTool.value = "";
      aiError.value = null;
      aiStreaming.value = true;
      try {
        await streamSse(`/api/sessions/${id}/engineer`, { question: null }, seq,
                        (f) => _applyFrame(f, seq));
      } catch (e) {
        if (seq === aiSeq) aiError.value = e.message ?? String(e);
      } finally {
        if (seq === aiSeq) aiStreaming.value = false;
      }
    }

    async function askEngineer() {
      const question = aiQuestion.value.trim();
      if (!question || !aiThreadId.value) return;
      const seq = ++aiSeq;
      aiQuestion.value = "";
      aiAnswer.value = "";
      aiTool.value = "";
      aiError.value = null;
      aiStreaming.value = true;
      try {
        await streamSse(`/api/threads/${aiThreadId.value}/messages`, { question }, seq,
                        (f) => _applyFrame(f, seq));
      } catch (e) {
        if (seq === aiSeq) aiError.value = e.message ?? String(e);
      } finally {
        if (seq === aiSeq) aiStreaming.value = false;
      }
    }

    function resetEngineer() {
      aiSeq++;
      aiThreadId.value = null;
      aiAnswer.value = "";
      aiTool.value = "";
      aiError.value = null;
      aiStreaming.value = false;
    }
```

- [ ] **Step 4: Экспортировать в return**

В объекте `return { ... }` внутри `setup()` (строки 934-943) добавить перед `fmtTime, fmtDelta, fmtNum,`:

```javascript
      aiStatus, aiThreadId, aiAnswer, aiTool, aiSetup, aiQuestion, aiStreaming, aiError,
      startEngineer, askEngineer, resetEngineer,
```

- [ ] **Step 5: Проверить в браузере**

Запустить сервер и открыть дашборд:

Run (preview_start): `{name: "iracing-coach"}` (см. `.claude/launch.json`).

Проверки через preview-инструменты:
1. `read_console_messages` — нет ошибок Vue/JS после загрузки `/analysis`.
2. `read_page` — панель «AI Engineer · Setup» присутствует. Без `ai.toml` показывает подсказку про страницу настроек; с настроенным провайдером — кнопку «Разобрать сессию» и таблицу сетапа (или подсказку про reparse).
3. Если провайдер настроен и есть ключ — нажать «Разобрать сессию» (`computer` click), убедиться, что текст ответа наполняется потоково (`read_page` спустя пару секунд), затем `computer` screenshot как доказательство.
4. `resize_window` desktop/mobile — панель не ломает верстку (проверить, что тело страницы не скроллит по горизонтали).

Если провайдер не настроен в среде разработки — проверки 1, 2, 4 достаточно; отметить, что стрим-путь проверен юнит-тестами ручек (Task 8-9).

- [ ] **Step 6: Commit**

```bash
git add web/analysis.html
git commit -m "feat: панель ИИ-инженера в дашборде анализа со стримом и дозапросами"
```

---

## Self-Review

**Spec coverage:**
- Транспорт (SDK) — Tasks 1-3. ✓
- `backends.py` отдельным модулем, ленивый импорт — Task 2/3 (классы), Task 4 (`build_provider` импортирует лениво). ✓
- Соединение во время стрима (читающее, до стрима — досье) — Task 8 (`_open_read_conn`, досье до `StreamingResponse`, `conn.close()` в `finally` генератора). ✓
- Дозапрос без миграции (сплющивание) — Task 5 (`continue_thread`), Task 9 (`_load_history`). ✓
- `engineer.py` рефактор — Task 5. ✓
- Ручки status/setup/engineer/messages/thread + формат SSE + отказы — Tasks 7-9. ✓
- Панель, `fetch`+`ReadableStream`, счётчик запросов, привязка к сессии, кнопки «Разобрать»/«Пересобрать»/«Спросить», подсказка про reparse — Task 10. ✓
- CLI `engineer` — Task 6. ✓
- Зависимости — Task 1. ✓
- Тесты провайдеров (без сети) и ручек (FakeProvider) — Tasks 2,3,4,8,9. ✓

**Placeholder scan:** нет TBD/«обработать ошибки»/«аналогично Task N» — весь код приведён.

**Type consistency:** `AiConfig(kind, model, api_key_env, base_url, max_tool_rounds)` — совпадает с `config.py`. `Message(role, text, tool_calls, tool_call_id, tool_name)` — как в `provider.py`. `ToolCall(id, name, arguments)` — как в `provider.py`. Событ��я `Say/ToolInvoked/Truncated/Done` — из `engineer.py`. Ручки: `ai_status`, `session_setup`, `start_engineer`, `ask_thread`, `thread_detail` — имена совпадают между реализацией и тестами. `EngineerAsk(question)` — единый тип в обеих ручках. SSE-типы (`thread/text/tool/truncated/done/error`) — согласованы между `_engineer_sse` и фронтом `_applyFrame`.
