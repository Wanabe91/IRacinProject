"""Канал доставки подсказок и шаблонные реплики.

`AdviceChannel` — точка подключения внебраузерной доставки: `TextChannel` пишет
подсказку в `live_advice` (лог для обучения локальной модели), `VoiceChannel`
(M4) озвучит её тем же интерфейсом `deliver`. SSE-текст в браузер идёт отдельно —
это встроенный транспорт движка (`Engine._broadcast`).

`template_text` даёт детерминированную реплику из уже посчитанных чисел — без
LLM. В M3 движок для большинства событий заменит её на генерацию адвайзера, но
жёстко-критичное (сухой бак вот-вот) останется на шаблоне: мгновенно и без риска
задержки.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .events import Event


@dataclass(frozen=True)
class Advice:
    event: str
    text: str
    snapshot: dict


@runtime_checkable
class AdviceChannel(Protocol):
    def deliver(self, advice: Advice) -> None: ...


class NullChannel:
    """Ничего не доставляет — движок без БД (CLI-реплей без записи) и тесты."""

    def deliver(self, advice: Advice) -> None:  # noqa: D401 — намеренно пусто
        return None


class TextChannel:
    """Пишет подсказку в `live_advice`. `session_ref` — метка источника стинта.

    Соединение пишется из ДВУХ потоков: цикла чтения движка (шаблонные и
    критичные реплики) и воркера LLM (`_compose_async`). `_lock` не даёт им
    перемежать INSERT/commit на одном sqlite-соединении."""

    def __init__(self, conn: sqlite3.Connection, session_ref: str = "") -> None:
        self._conn = conn
        self._session_ref = session_ref
        self._lock = threading.Lock()

    def deliver(self, advice: Advice) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO live_advice (session_ref, event, snapshot, text)"
                " VALUES (?, ?, ?, ?)",
                (
                    self._session_ref,
                    advice.event,
                    json.dumps(advice.snapshot, ensure_ascii=False),
                    advice.text,
                ),
            )
            self._conn.commit()


def _num(value, digits: int = 1) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def _lap_time(value) -> str:
    """Время круга так, как его читает пилот: минуты отдельно. Сырые секунды
    («74.905») в шлеме никто не переводит, а дашборд рядом показывает минуты."""
    if value is None or value <= 0:
        return "—"
    minutes, seconds = divmod(float(value), 60.0)
    if not minutes:
        return f"{seconds:.3f}"
    return f"{int(minutes)}:{seconds:06.3f}"


def template_text(event: Event) -> str:
    """Детерминированная реплика радио-инженера из чисел снимка события."""
    s = event.snapshot
    if event.name == "fuel_marginal":
        return (
            f"Топлива на {_num(s.get('laps_of_fuel'))} кругов,"
            f" до конца {_num(s.get('laps_remaining'))} — топливо впритык, готовь пит."
        )
    if event.name == "lap_completed":
        return (
            f"Круг {_lap_time(s.get('last_lap_time'))},"
            f" дельта {_num(s.get('pace_delta'), 3)}."
        )
    if event.name == "flag_change":
        return f"Флаг: {s.get('phase', '—')}."
    if event.name == "off_track":
        return "Сход с трассы — аккуратно возвращайся."
    return event.name
