"""Реестр инструментов инженера: описания для модели и исполнение.

Каждый инструмент — тонкая обёртка над методом `SessionFacts`: числа приходят
только оттуда (Инвариант 2). Исполнение никогда не бросает наружу — ошибка
(несуществующий инструмент, кривые аргументы, нет данных) возвращается модели
как результат вызова, пусть переигрывает. Это прямо предусмотрено спекой в
разделе «Отказы».
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .facts import FactsError, SessionFacts


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    handler: Callable[[SessionFacts, dict], object]


def _lap_list(facts: SessionFacts, args: dict) -> object:
    return facts.lap_list()


def _turn_table(facts: SessionFacts, args: dict) -> object:
    return facts.turn_table(int(args["lap"]))


def _trace(facts: SessionFacts, args: dict) -> object:
    channels = args["channels"]
    if isinstance(channels, str):
        channels = [c.strip() for c in channels.split(",") if c.strip()]
    return facts.trace(
        int(args["lap"]), list(channels),
        float(args.get("from_pct", 0.0)), float(args.get("to_pct", 1.0)),
    )


def _tyre_detail(facts: SessionFacts, args: dict) -> object:
    return facts.tyre_detail(str(args["corner"]))


def _damper_detail(facts: SessionFacts, args: dict) -> object:
    return facts.damper_detail(str(args["corner"]))


def _compare_laps(facts: SessionFacts, args: dict) -> object:
    return facts.compare_laps(int(args["lap_a"]), int(args["lap_b"]))


def _setup_diff(facts: SessionFacts, args: dict) -> object:
    other = args.get("other_session_id")
    return facts.setup_diff(int(other) if other is not None else None)


def _notes(facts: SessionFacts, args: dict) -> object:
    return facts.notes()


def _community_setup(facts: SessionFacts, args: dict) -> object:
    return facts.community_setup_references()


_CORNER = {"type": "string", "enum": ["LF", "RF", "LR", "RR"]}
_LAP = {"type": "integer", "description": "номер круга"}

TOOLS: tuple[Tool, ...] = (
    Tool("lap_list", "Список кругов сессии с временами и флагами чистоты.",
         {"type": "object", "properties": {}}, _lap_list),
    Tool("turn_table", "Метрики всех поворотов на указанном круге.",
         {"type": "object", "properties": {"lap": _LAP}, "required": ["lap"]}, _turn_table),
    Tool("trace",
         "Прореженная выборка каналов на участке круга (порядка 50 точек плюс"
         " экстремумы). Каналы — списком или строкой через запятую.",
         {"type": "object", "properties": {
             "lap": _LAP,
             "channels": {"type": "array", "items": {"type": "string"}},
             "from_pct": {"type": "number", "description": "начало участка, доля круга"},
             "to_pct": {"type": "number", "description": "конец участка, доля круга"},
         }, "required": ["lap", "channels"]}, _trace),
    Tool("tyre_detail", "Температуры, давления и износ одного угла (среднее по кругам).",
         {"type": "object", "properties": {"corner": _CORNER}, "required": ["corner"]}, _tyre_detail),
    Tool("damper_detail", "Работа амортизатора и клиренс одного угла (среднее по кругам).",
         {"type": "object", "properties": {"corner": _CORNER}, "required": ["corner"]}, _damper_detail),
    Tool("compare_laps", "Разложение разницы времени двух кругов по поворотам.",
         {"type": "object", "properties": {"lap_a": _LAP, "lap_b": _LAP},
          "required": ["lap_a", "lap_b"]}, _compare_laps),
    Tool("setup_diff",
         "Разница сетапа с другой сессией той же связки трасса+машина"
         " (по умолчанию — с предыдущей).",
         {"type": "object", "properties": {
             "other_session_id": {"type": "integer"}}}, _setup_diff),
    Tool("notes", "Заметки пилота по поворотам этой связки трасса+машина.",
         {"type": "object", "properties": {}}, _notes),
    Tool("community_setup",
         "Чужие сетапы под эту связку трасса+машина, ранжированные по близости"
         " условий (температура трассы/воздуха, влажность) к текущей сессии."
         " Каждый — со своим lap_time и условиями круга-источника. Выбери"
         " ближайший по условиям и сравни с своим.",
         {"type": "object", "properties": {}}, _community_setup),
)

_BY_NAME = {tool.name: tool for tool in TOOLS}


def tool_specs() -> list[dict]:
    """Описания инструментов для провайдера: имя, описание, схема параметров."""
    return [
        {"name": t.name, "description": t.description, "parameters": t.parameters}
        for t in TOOLS
    ]


def run_tool(facts: SessionFacts, name: str, arguments: dict) -> object:
    """Выполнить инструмент. Любая ошибка возвращается как результат, не бросается.

    Модель, промахнувшаяся мимо имени или аргументов, должна увидеть, что не так,
    и переиграть — а не уронить весь ход.
    """
    tool = _BY_NAME.get(name)
    if tool is None:
        return {"error": f"инструмента '{name}' нет; доступны: {', '.join(_BY_NAME)}"}
    try:
        return tool.handler(facts, arguments or {})
    except FactsError as exc:
        return {"error": str(exc)}
    except (KeyError, ValueError, TypeError) as exc:
        return {"error": f"неверные аргументы для '{name}': {exc}"}
