"""Разбор секции CarSetup из session info.

В отличие от `session_info.py`, набор параметров сетапа заранее не известен: он
зависит от машины. У GT3 есть `DscSetting` и `ThrottleShape`, у формулы их нет,
зато есть свои. Поэтому блок разбирается обобщённо — как дерево по отступам — и
отдаётся плоскими путями вида `Chassis.LeftFront.Camber` -> "-3.5 deg". Не знать
заранее набор параметров здесь входит в постановку задачи, поэтому точечное
извлечение известных полей (как в `session_info.py`) тут не годится.

`raw` хранится рядом с разобранным `value`: единицы у iRacing разные для разных
машин и параметров, а показывать пилоту надо ровно ту строку, что он видит в
гараже.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: Одиночное «число [единица]»: 137 kPa, -3.5 deg, +0.10 deg, 50.0%, 175 N/mm, 3.
#: Перечисления через запятую («79C, 84C, 88C») и режимы («Medium») сюда не
#: подходят намеренно — у них нет единственного числового значения.
_NUMBER_UNIT = re.compile(r"^([-+]?\d+(?:\.\d+)?)\s*([^\s,][^,]*?)?$")


@dataclass(frozen=True)
class SetupParam:
    """Один параметр сетапа плоским путём."""

    #: Chassis.LeftFront.Camber
    path: str
    #: "-3.5 deg" — ровно как в файле, для показа пилоту.
    raw: str
    #: -3.5, либо None если значение не одиночное число (перечисление, режим).
    value: float | None
    #: "deg", "kPa", "%"; пусто для безразмерных и нечисловых.
    unit: str


def _split_value(raw: str) -> tuple[float | None, str]:
    """Разложить строку значения на число и единицу.

    Одиночное «число [единица]» -> (число, единица). Всё прочее —
    перечисления через запятую, нечисловые режимы -> (None, '').
    """
    match = _NUMBER_UNIT.match(raw.strip())
    if match is None:
        return None, ""
    return float(match.group(1)), (match.group(2) or "").strip()


def _carsetup_block(text: str) -> str:
    """Секция CarSetup целиком, от заголовка до следующего ключа нулевого отступа.

    Тот же приём, что и `_drivers_block` в session_info: маркер конца документа
    («...») стоит в нулевом отступе, поэтому обрезка по `^\\S` его не захватит.
    """
    start = re.search(r"^CarSetup:\s*$", text, re.M)
    if start is None:
        return ""
    rest = text[start.end():]
    end = re.search(r"^\S", rest, re.M)
    return rest[: end.start()] if end else rest


def parse_setup(session_info: str) -> list[SetupParam]:
    """Разобрать секцию CarSetup в плоские пути параметров.

    Сетап образует дерево по отступам: ветви — строки без значения (`Chassis:`),
    листья — строки со значением (`Camber: -3.5 deg`). Путь листа собирается из
    ключей ветвей над ним. Отсутствие секции — не ошибка: у сессии, снятой без
    сетапа в файле, её просто нет.
    """
    block = _carsetup_block(session_info)
    if not block:
        return []

    params: list[SetupParam] = []
    stack: list[tuple[int, str]] = []  # (отступ, ключ) активных ветвей
    for line in block.splitlines():
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        key, sep, rest = line.strip().partition(":")
        if not sep:
            continue  # не «ключ: ...», разметке не принадлежит

        # Свернуть ветви глубже или равные текущему уровню: мы вышли из них.
        while stack and stack[-1][0] >= indent:
            stack.pop()

        value = rest.strip()
        if value:
            prefix = ".".join(k for _, k in stack)
            path = f"{prefix}.{key}" if prefix else key
            number, unit = _split_value(value)
            params.append(SetupParam(path, value, number, unit))
        else:
            stack.append((indent, key))
    return params
