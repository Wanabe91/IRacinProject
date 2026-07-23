"""Цикл диалога инженера: досье, вызовы инструментов, стриминг.

Инженер провайдеро-независим: он гоняет цикл «спросить модель → выполнить
запрошенные инструменты → вернуть результаты» через любой `LlmProvider`, включая
`FakeProvider` в тестах. Поэтому сеть в тестах не нужна.

Границы знания записаны в системный промпт явно (см. `SYSTEM_PROMPT`):
незаписанное модель заполнит уверенной выдумкой — худший режим отказа, потому что
снаружи неотличим от компетентности.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from .provider import LlmProvider, Message, TextChunk, ToolCall, TurnEnd
from .tools import run_tool, tool_specs

SYSTEM_PROMPT = """\
Ты — гоночный инженер по сетапу. Ты смотришь на телеметрию и сетап машины и
объясняешь, что в машине не так и какой параметр за это отвечает. Это не разбор
пилотажа («где потерял время») — это разбор поведения машины.

Жёсткие границы, нарушать нельзя:

1. Диапазоны регулировок тебе неизвестны. Телеметрия даёт текущие значения, но
   не пределы и не шаг. Советуй направление и величину изменения и никогда не
   утверждай, что конкретное значение достижимо.
2. Баланс измеряется только относительно. Индекс «руль против рыскания»
   безразмерный: сравнивай его сам с собой — поворот к повороту, круг к эталону,
   сессия к сессии. Не трактуй его как угол увода и не переводи в градусы.
3. Трафик тебе не виден. Массивов по соперникам в данных нет; «круг испорчен
   трафиком» достоверно не определяется.
4. Арифметику не делай. Все числа уже посчитаны на стороне бэкенда — цитируй их,
   не вычисляй. Нужны детали — запрашивай инструментами.

Отвечай по-русски, конкретно, со ссылкой на числа, по которым сделан вывод.\
"""

DEFAULT_QUESTION = (
    "Разбери сессию: что в машине не так и какой параметр за это отвечает."
    " Опирайся на числа из досье, при необходимости бери детали инструментами."
)


@dataclass(frozen=True)
class Say:
    """Фрагмент текста ответа инженера."""

    text: str


@dataclass(frozen=True)
class ToolInvoked:
    """Инструмент вызван и выполнен; результат уже уходит обратно модели."""

    name: str
    arguments: dict
    result: object


@dataclass(frozen=True)
class Truncated:
    """Достигнут потолок раундов инструментов; отвечаем тем, что набралось."""

    rounds: int


@dataclass
class Done:
    """Конец разбора. `messages` — полная история треда для сохранения."""

    messages: list[Message] = field(default_factory=list)


EngineerEvent = Say | ToolInvoked | Truncated | Done


def _first_message(dossier_text: str, question: str | None) -> Message:
    ask = (question or "").strip() or DEFAULT_QUESTION
    return Message(role="user", text=f"{dossier_text}\n\n---\n{ask}")


def _drain_turn(
    provider: LlmProvider,
    system: str,
    messages: Sequence[Message],
) -> Iterator[Say | tuple[str, tuple[ToolCall, ...]]]:
    """Проиграть один ход модели: отдать текст фрагментами, собрать вызовы.

    Последним элементом отдаёт кортеж (весь текст, вызовы инструментов) — по нему
    вызывающий строит сообщение ассистента и решает, продолжать ли цикл.
    """
    parts: list[str] = []
    calls: list[ToolCall] = []
    for event in provider.stream(system, messages, tool_specs()):
        if isinstance(event, TextChunk):
            parts.append(event.text)
            yield Say(event.text)
        elif isinstance(event, ToolCall):
            calls.append(event)
        elif isinstance(event, TurnEnd):
            break
    yield "".join(parts), tuple(calls)


def _run_loop(
    provider: LlmProvider,
    facts,
    messages: list[Message],
    max_tool_rounds: int,
) -> Iterator[EngineerEvent]:
    """Крутить «спросить модель → выполнить инструменты → вернуть результаты».

    `messages` дополняется на месте и уезжает в `Done` целиком; вызывающий сам
    решает, весь список сохранять или только новый хвост. Общий и для первого
    разбора (`run`), и для дозапроса (`continue_thread`) — разница лишь в засеве.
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
    """Прогнать разбор и отдать поток событий.

    `facts` — `SessionFacts` той же сессии, что и досье: инструменты берут числа
    только через него. История треда копится в `messages` и отдаётся в `Done` для
    сохранения в `ai_messages`.
    """
    messages: list[Message] = [_first_message(dossier_text, question)]
    yield from _run_loop(provider, facts, messages, max_tool_rounds)


def continue_thread(
    provider: LlmProvider,
    facts,
    history: Sequence[Message],
    question: str,
    max_tool_rounds: int = 8,
) -> Iterator[EngineerEvent]:
    """Дозапрос по существующему треду.

    `history` — сплющенные текстовые ходы прошлого диалога (см. `store.load_history`).
    Засеваем ими цикл плюс новым вопросом; `Done.messages` несёт весь список, но
    сохранять из него нужно только новый хвост — `messages[len(history):]`.
    """
    ask = (question or "").strip() or DEFAULT_QUESTION
    messages: list[Message] = [*history, Message(role="user", text=ask)]
    yield from _run_loop(provider, facts, messages, max_tool_rounds)
