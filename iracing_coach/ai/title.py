"""Название чата по готовому ответу инженера.

Заголовок в боковой панели нужен, чтобы разборы отличались друг от друга не
только датой, но брать его неоткуда: вопрос пилота чаще всего пустой (разбор
запускается кнопкой, а не текстом), а досье у всех сессий выглядит одинаково.
Тема целиком содержится в ответе — в него и смотрим, и только в него: истории
треда модель здесь не видит, лишний контекст на входе ничего не уточняет.

Инструменты в этот вызов не даются намеренно: задача чисто текстовая, а раунд с
инструментами превратил бы украшение в ещё один цикл с обращениями к базе.

Название — украшение, и падать из-за него нечему: разбор к моменту вызова уже
готов и сохранён. Поэтому любая ошибка провайдера гасится в пустую строку, а
формат ответа модели нормализуется силой — просить «без кавычек и без точки»
можно, но полагаться на это нельзя.
"""

from __future__ import annotations

import logging
import re

from .provider import LlmProvider, Message, TextChunk, TurnEnd

logger = logging.getLogger(__name__)

#: Потолок длины заголовка: боковая панель узкая, длинное имя всё равно обрежется
#: многоточием, но уже посреди слова.
MAX_TITLE_CHARS = 40

SYSTEM_PROMPT = """\
Ты придумываешь короткое название темы разбора для списка чатов.

Правила, нарушать нельзя:

1. 3-5 слов, по-русски.
2. Именная группа, а не предложение и не пересказ: «Недостаточная
   поворачиваемость на входе», а не «Разбор сессии» и не «Инженер советует
   уменьшить развал».
3. Назови суть проблемы, о которой говорит ответ, а не жанр текста.
4. Без кавычек, без точки в конце, без пояснений — только сама строка.\
"""

#: Кавычки всех начертаний, которые модель ставит вокруг заголовка.
_QUOTES = "\"'`«»„“”‘’"


def _ask(provider: LlmProvider, answer_text: str) -> str:
    """Один ход модели; берём только текст, вызовы инструментов игнорируем."""
    parts: list[str] = []
    messages = [Message(role="user", text=answer_text)]
    for event in provider.stream(SYSTEM_PROMPT, messages, tools=[]):
        if isinstance(event, TextChunk):
            parts.append(event.text)
        elif isinstance(event, TurnEnd):
            break
    return "".join(parts)


def _clip(text: str) -> str:
    """Обрезать по границе слова, чтобы не оборвать слово на середине."""
    if len(text) <= MAX_TITLE_CHARS:
        return text
    head = text[:MAX_TITLE_CHARS]
    space = head.rfind(" ")
    if space > 0:
        head = head[:space]
    return head.rstrip(" ,;:-–—")


def normalise(raw: str) -> str:
    """Привести ответ модели к заголовку. Пусто — значит заголовка не вышло."""
    line = next((s for s in raw.splitlines() if s.strip()), "")
    line = re.sub(r"\s+", " ", line).strip()
    # Кавычки и точка снимаются по очереди, пока что-то снимается: «Тема». несёт
    # и то и другое, и в любом порядке остаток мешает следующему шагу.
    while line:
        stripped = line.strip(_QUOTES).strip().rstrip(".").strip()
        if stripped == line:
            break
        line = stripped
    return _clip(line)


def compose(provider: LlmProvider, answer_text: str) -> str:
    """Название темы по тексту ответа инженера; `""`, если названия не вышло."""
    text = (answer_text or "").strip()
    if not text:
        return ""
    try:
        raw = _ask(provider, text)
    except Exception as exc:  # включая ProviderError: заголовок не стоит падения
        logger.warning("не удалось назвать тему чата: %s", exc)
        return ""
    return normalise(raw)
