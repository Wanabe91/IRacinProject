"""Разбор блока session info из .ibt.

iRacing называет этот блок YAML, но валидным YAML он не является: имена пилотов
и названия команд регулярно содержат двоеточия, кавычки и юникод, на которых
строгий парсер падает. Нам нужно оттуда меньше десятка полей, поэтому вместо
зависимости на PyYAML — точечное извлечение по структуре, которая у iRacing
стабильна много лет.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class SessionInfo:
    """Метаданные заезда: что за трасса, что за машина, какие сессии."""

    track_name: str
    track_display_name: str
    track_config: str
    track_length_m: float
    track_num_turns: int
    car_path: str
    car_screen_name: str
    driver_car_idx: int
    #: Идентичность пилота из блока Drivers его же CarIdx. Пустые/нулевые
    #: значения — поля в файле нет (старая запись, приватный профиль).
    driver_name: str = ""
    driver_custid: int = 0
    irating: int = 0
    license: str = ""
    sessions: dict[int, str] = field(default_factory=dict)
    sector_start_pcts: tuple[float, ...] = ()

    @property
    def track_key(self) -> str:
        """Уникальный ключ трассы: имя конфигурации входит в имя, но не всегда."""
        return self.track_name


def _scalar(text: str, key: str) -> str | None:
    m = re.search(rf"^\s*{re.escape(key)}:\s*(.*?)\s*$", text, re.M)
    if m is None:
        return None
    value = m.group(1)
    return value or None


def _number(text: str, key: str) -> float | None:
    raw = _scalar(text, key)
    if raw is None:
        return None
    m = re.match(r"[-+]?\d*\.?\d+", raw)
    return float(m.group(0)) if m else None


def _drivers_block(text: str) -> str:
    """Секция Drivers целиком, от заголовка до следующего ключа нулевого отступа."""
    start = re.search(r"^\s*Drivers:\s*$", text, re.M)
    if start is None:
        return ""
    rest = text[start.end():]
    end = re.search(r"^\S", rest, re.M)
    return rest[: end.start()] if end else rest


#: Что достаём из записи пилота: машина плюс идентичность.
_PlayerEntry = tuple[str, str, str, int, int, str]


def _player_entry(text: str, driver_car_idx: int) -> _PlayerEntry:
    """Запись игрока целиком, а не первая попавшаяся.

    В ростере до сотни пилотов, поэтому берём запись с CarIdx == DriverCarIdx и
    вытаскиваем из неё машину и идентичность (имя, cust id, iRating, лицензия).
    Отсутствующие поля получают пустые значения — файл мог их не нести.
    """
    empty: _PlayerEntry = ("unknown", "Unknown car", "", 0, 0, "")
    block = _drivers_block(text)
    entries = list(re.finditer(r"^\s*-\s*CarIdx:\s*(\d+)\s*$", block, re.M))
    for i, m in enumerate(entries):
        if int(m.group(1)) != driver_car_idx:
            continue
        stop = entries[i + 1].start() if i + 1 < len(entries) else len(block)
        chunk = block[m.end(): stop]
        return (
            _scalar(chunk, "CarPath") or "unknown",
            _scalar(chunk, "CarScreenName") or "Unknown car",
            _scalar(chunk, "UserName") or "",
            int(_number(chunk, "UserID") or 0),
            int(_number(chunk, "IRating") or 0),
            _scalar(chunk, "LicString") or "",
        )
    return empty


def _sessions(text: str) -> dict[int, str]:
    """Отображение SessionNum -> SessionType (Practice / Qualify / Race)."""
    # Первый ключ элемента списка идёт следом за дефисом: " - SessionNum: 0".
    nums = re.findall(r"^\s*-?\s*SessionNum:\s*(\d+)\s*$", text, re.M)
    types = re.findall(r"^\s*SessionType:\s*(.+?)\s*$", text, re.M)
    return {int(n): t for n, t in zip(nums, types)}


def parse(text: str) -> SessionInfo:
    """Разобрать session info в структуру. Отсутствующие поля получают заглушки."""
    driver_car_idx = int(_number(text, "DriverCarIdx") or 0)
    car_path, car_screen_name, driver_name, driver_custid, irating, license = _player_entry(
        text, driver_car_idx
    )

    length_km = _number(text, "TrackLength") or 0.0
    # Блок тянется до следующего ключа нулевого отступа либо до конца документа:
    # маркер конца YAML («...») ключом не является.
    split = re.search(r"SplitTimeInfo:.*?(?=^\w|\Z)", text, re.S | re.M)
    sectors = tuple(
        float(v) for v in re.findall(r"SectorStartPct:\s*([\d.]+)", split.group(0))
    ) if split else ()

    return SessionInfo(
        track_name=_scalar(text, "TrackName") or "unknown",
        track_display_name=_scalar(text, "TrackDisplayName") or "Unknown track",
        track_config=_scalar(text, "TrackConfigName") or "",
        track_length_m=length_km * 1000.0,
        track_num_turns=int(_number(text, "TrackNumTurns") or 0),
        car_path=car_path,
        car_screen_name=car_screen_name,
        driver_car_idx=driver_car_idx,
        driver_name=driver_name,
        driver_custid=driver_custid,
        irating=irating,
        license=license,
        sessions=_sessions(text),
        sector_start_pcts=sectors,
    )
