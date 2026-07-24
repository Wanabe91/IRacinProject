"""Тонкая обёртка над `irDataClient` из `iracingdataapi` — носитель access-токена.

`iracingdataapi` импортируется лениво внутри функции: пакет подгружается на первом
живом обращении, а не на импорте приложения — иначе `api.py`, которому нужен лишь
`auth.has_credentials`, тянул бы SDK транзитивно (Инвариант).

Сам SDK 1.4.4 никакого OAuth не делает: он принимает готовый `access_token` и шлёт
его как `Authorization: Bearer`. Всё добывание/обновление токенов — в `oauth.py`.
`WebDataError` определён в `oauth.py` и реэкспортируется здесь ради старых ссылок.
"""

from __future__ import annotations

from .oauth import WebDataError  # реэкспорт: client.WebDataError по-прежнему валиден

__all__ = ["WebDataError", "build_client"]


def _ir_data_client():
    """Класс `irDataClient` — ленивый импорт. Вынесен, чтобы тест подменял его.

    ВНИМАНИЕ исполнителю: сверь конструктор с установленной версией
    `iracingdataapi` — `irDataClient(access_token=..., use_pydantic=False,
    silent=True)`. Имена методов данных не меняются: `get_cars`, `get_tracks`,
    `get_tracks_assets`, `member_info`, `stats_member_career`, `member_profile`,
    `stats_member_recent_races`, `member_chart_data`, `lookup_licenses`.
    """
    from iracingdataapi.client import irDataClient

    return irDataClient


def build_client(access_token: str) -> object:
    """Живой SDK-клиент на готовом access-токене (без сети на этом шаге).

    Токен валидируется лениво: SDK ставит `authenticated=True` сразу, а невалидность
    выясняется первым же обращением к /data (SDK бросит `AccessTokenInvalid`).
    Раннюю проверку делает `auth` пробным `member_info()`.
    """
    ir_data_client = _ir_data_client()
    return ir_data_client(access_token=access_token, use_pydantic=False, silent=True)
