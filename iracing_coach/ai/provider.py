"""Протокол провайдера LLM и события стрима.

Провайдер настраиваемый: Claude, любой OpenAI-совместимый эндпоинт или локальная
модель — переключается настройкой, не кодом (см. `config.py`). Здесь только
контракт: на вход системный промпт, история сообщений и описания инструментов, на
выход — поток событий (фрагмент текста, запрос вызова инструмента, конец хода).
Конкретные реализации переводят это в формат своего API; различие между ними —
формат, а не возможности.

`FakeProvider` проигрывает записанный сценарий и не ходит в сеть: на нём целиком
тестируется `engineer.py`, включая ветки с инструментами и исчерпанием лимита.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class TextChunk:
    """Фрагмент текста ответа модели."""

    text: str


@dataclass(frozen=True)
class ToolCall:
    """Запрос модели выполнить инструмент."""

    id: str
    name: str
    arguments: dict


@dataclass(frozen=True)
class TurnEnd:
    """Конец хода модели: либо ответ готов, либо ждём результатов инструментов."""


#: Что провайдер выдаёт в стриме одного хода.
ProviderEvent = TextChunk | ToolCall | TurnEnd


@dataclass
class Message:
    """Одно сообщение в истории треда, в нейтральном к провайдеру виде."""

    role: str  # user | assistant | tool
    text: str = ""
    #: У сообщения ассистента — какие инструменты он попросил вызвать.
    tool_calls: tuple[ToolCall, ...] = ()
    #: У сообщения-результата — к какому вызову он относится.
    tool_call_id: str = ""
    tool_name: str = ""


class ProviderError(RuntimeError):
    """Провайдер недоступен, не настроен или ответил ошибкой."""


@runtime_checkable
class LlmProvider(Protocol):
    """Минимальный контракт, который обязана выполнить любая реализация."""

    name: str
    model: str

    def stream(
        self,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[dict],
    ) -> Iterator[ProviderEvent]:
        """Проиграть один ход модели событиями. Ход завершается `TurnEnd`."""
        ...


@dataclass
class FakeProvider:
    """Провайдер, проигрывающий записанный сценарий. Только для тестов.

    `script` — список ходов, каждый ход — список событий. `TurnEnd` в конце хода
    добавляется автоматически, если его нет. `seen` копит истории, с которыми
    провайдера звали, чтобы тест мог проверить, что дошло до модели.
    """

    script: list[list[ProviderEvent]]
    model: str = "fake-1"
    name: str = "fake"
    seen: list[list[Message]] = field(default_factory=list)

    def stream(
        self,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[dict],
    ) -> Iterator[ProviderEvent]:
        self.seen.append(list(messages))
        events = self.script.pop(0) if self.script else []
        saw_end = False
        for event in events:
            saw_end = isinstance(event, TurnEnd)
            yield event
        if not saw_end:
            yield TurnEnd()
