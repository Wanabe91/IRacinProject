"""Название чата по ответу инженера: формат модели не гарантирован, сеть не нужна.

Провайдер везде фейковый и проигрывает записанный сценарий.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from iracing_coach.ai import title
from iracing_coach.ai.provider import (
    FakeProvider,
    Message,
    ProviderError,
    ProviderEvent,
    TextChunk,
    ToolCall,
)

ANSWER = "Машина не доворачивает на входе: индекс баланса вырос с 0.9 до 1.4."


@dataclass
class RecordingProvider(FakeProvider):
    """`FakeProvider`, дополнительно запоминающий системный промпт и инструменты."""

    systems: list[str] = field(default_factory=list)
    tools_seen: list[list] = field(default_factory=list)

    def stream(
        self,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[dict],
    ) -> Iterator[ProviderEvent]:
        self.systems.append(system)
        self.tools_seen.append(list(tools))
        yield from super().stream(system, messages, tools)


class BoomProvider:
    """Провайдер, недоступный или не настроенный."""

    name = "boom"
    model = "boom-1"

    def stream(self, system, messages, tools):
        raise ProviderError("провайдер не настроен")
        yield  # pragma: no cover - делает метод генератором


def _provider(*chunks: str) -> FakeProvider:
    return FakeProvider(script=[[TextChunk(c) for c in chunks]])


def test_clean_line_is_returned_as_is():
    provider = _provider("Недостаточная поворачиваемость на входе")
    assert title.compose(provider, ANSWER) == "Недостаточная поворачиваемость на входе"


def test_first_non_empty_line_wins():
    provider = _provider("\n  \nПерегрев передней оси\nПояснение: и так далее.\n")
    assert title.compose(provider, ANSWER) == "Перегрев передней оси"


def test_quotes_and_trailing_dot_are_stripped():
    for raw in ('"Снос передней оси."', "«Снос передней оси».", "'Снос передней оси'."):
        assert title.compose(_provider(raw), ANSWER) == "Снос передней оси"


def test_too_long_title_is_clipped_on_word_boundary():
    long = "Прогрессивная недостаточная поворачиваемость в медленных поворотах"
    result = title.compose(_provider(long), ANSWER)

    assert len(result) <= title.MAX_TITLE_CHARS
    assert long.startswith(result)  # обрезано, но ни одно слово не разрезано
    assert result.split() == long.split()[: len(result.split())]
    assert not result.endswith(" ")


def test_blank_model_answer_gives_empty_title():
    assert title.compose(_provider("   \n\n  "), ANSWER) == ""


def test_empty_answer_never_reaches_provider():
    provider = FakeProvider(script=[[TextChunk("Тема")]])
    assert title.compose(provider, "   \n ") == ""
    assert title.compose(provider, "") == ""
    assert provider.seen == []


def test_provider_error_is_swallowed():
    assert title.compose(BoomProvider(), ANSWER) == ""


def test_tool_calls_in_answer_are_ignored():
    provider = FakeProvider(script=[[
        ToolCall("c1", "lap_list", {}), TextChunk("Снос на торможении"),
    ]])
    assert title.compose(provider, ANSWER) == "Снос на торможении"


def test_only_answer_text_and_no_tools_reach_provider():
    provider = RecordingProvider(script=[[TextChunk("Снос на торможении")]])
    title.compose(provider, ANSWER)

    assert len(provider.seen) == 1
    assert [(m.role, m.text) for m in provider.seen[0]] == [("user", ANSWER)]
    assert provider.tools_seen == [[]]
    assert "3-5 слов" in provider.systems[0]
