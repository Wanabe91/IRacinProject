"""Тонкая обёртка над `irDataClient` из `iracingdataapi`.

`iracingdataapi` импортируется лениво внутри функции (как SDK в
`ai/config.build_provider`): пакет подгружается на первом живом обращении, а не
на импорте приложения — иначе `api.py`, которому нужен лишь `auth.has_credentials`,
тянул бы SDK транзитивно.

Все сетевые и аутентификационные сбои SDK заворачиваются в `WebDataError`, чтобы
потребители ловили один тип, а не зоопарк исключений `requests`/библиотеки.
"""

from __future__ import annotations


class WebDataError(RuntimeError):
    """iRacing недоступен, учётка неверна или /data ответил ошибкой."""


def _ir_data_client():
    """Класс `irDataClient` — ленивый импорт. Вынесен, чтобы тест подменял его.

    ВНИМАНИЕ исполнителю: сверь конструктор и имена методов с установленной
    версией `iracingdataapi` (`irDataClient(username=..., password=...)`,
    `get_cars`, `get_tracks`, `get_tracks_assets`, `member_info`,
    `stats_member_career`, `member_profile`, `stats_member_recent_races`,
    `member_chart_data`, `lookup_licenses`). Спека фиксирует эти имена.
    """
    from iracingdataapi.client import irDataClient

    return irDataClient


def authenticate(email: str, password: str) -> object:
    """Живой клиент iRacing или `WebDataError`.

    Проверку входа форсируем вызовом `member_info()`: конструктор в разных
    версиях библиотеки логинится лениво, а нам нужен ранний внятный отказ на
    неверной паре/отсутствии сети.
    """
    try:
        ir_data_client = _ir_data_client()
        live = ir_data_client(username=email, password=password)
        live.member_info()
    except Exception as exc:  # noqa: BLE001 — любой сбой SDK/сети -> один тип
        raise WebDataError(f"вход в iRacing не удался: {exc}") from exc
    return live
