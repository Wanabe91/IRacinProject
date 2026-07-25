"""Адвайзер: событие + числа стратегии → короткая реплика радио-инженера.

LLM здесь ничего не считает — числа уже посчитал `strategy.py`, адвайзер их только
озвучивает (аналог `facts.py` vs модель в подсистеме A). Одна короткая генерация
на событие через существующий провайдер (`ai/provider.py`), без инструментов и
многораундового цикла — дубля кода провайдеров нет.

Границы данных записаны в системный промпт ДОСЛОВНО: незаписанное модель заполнит
уверенной выдумкой — режим отказа, снаружи неотличимый от компетентности.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..ai.provider import LlmProvider, Message, TextChunk
from .events import Event

SYSTEM_PROMPT = """\
Ты — гоночный инженер на радио. Коротко, по делу, как в эфире: одна-две фразы.

Жёсткие границы, нарушать нельзя:

1. Не считай арифметику и не вычисляй. Все числа (расход, кругов до сухого, до
   конца, сколько долить, дельта) уже посчитаны на бэкенде — цитируй их, не
   пересчитывай.
2. Трафик и соперники тебе не видны. Массивов по машинам в данных нет — про
   позицию, отрывы и «держи место» не говори.
3. Живых температур и износа шин у тебя нет (обновляются только на пит-стопе).
   Шинных советов по текущим температурам не давай.
4. Ты советуешь, а не командуешь. Заправку выполняет пилот (Auto Fuel) — ты
   называешь, сколько долить, но пит не «включаешь».

Отвечай по-русски, коротко, со ссылкой на числа.\
"""

#: Ниже этого остатка (в кругах) — жёстко-критично: реплика идёт шаблоном мимо
#: LLM, мгновенно и без риска задержки генерации.
_CRITICAL_LAPS_OF_FUEL = 1.0


def critical_text(event: Event) -> str | None:
    """Шаблон для жёстко-критичного (сухой бак вот-вот), иначе None."""
    if event.name != "fuel_marginal":
        return None
    of_fuel = event.snapshot.get("laps_of_fuel")
    if of_fuel is not None and of_fuel < _CRITICAL_LAPS_OF_FUEL:
        return f"Топливо на нуле — меньше круга ({of_fuel:.1f}). Пит немедленно."
    return None


def _prompt(event: Event) -> str:
    """Компактный снимок ситуации для модели: тип события + числа стратегии."""
    lines = [f"Событие: {event.name}."]
    for key, value in event.snapshot.items():
        if value is None:
            continue
        lines.append(f"{key} = {value}")
    lines.append("Дай короткую реплику инженера по этой ситуации.")
    return "\n".join(lines)


@dataclass
class Advisor:
    provider: LlmProvider

    def compose(self, event: Event) -> str:
        """Одна короткая генерация: стрим провайдера дренится в строку."""
        parts: list[str] = []
        for chunk in self.provider.stream(SYSTEM_PROMPT, [Message(role="user", text=_prompt(event))], ()):
            if isinstance(chunk, TextChunk):
                parts.append(chunk.text)
        return "".join(parts).strip()
