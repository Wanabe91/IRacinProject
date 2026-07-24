"""OAuth2 grants для iRacing (`password_limited` + `refresh_token`).

Нижний слой `webdata/`: только `requests`/`hashlib`/`base64`, БЕЗ `iracingdataapi`
(инвариант ленивого SDK). Токены здесь только добываются; носителем access-токена
служит `client.build_client` (SDK шлёт его как `Authorization: Bearer`).

Маскировка секретов повторяет схему iRacing: и password, и client_secret идут не в
открытую, а как `base64(sha256(secret + identifier.strip().lower()))` — для пароля
identifier это email, для client_secret — client_id. Тело запроса (пароль/секрет/
refresh-токен) никогда не попадает в текст ошибки: только код и `error` из ответа.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass

import requests

#: Единая точка выдачи токенов (официальная документация iRacing).
TOKEN_URL = "https://oauth.iracing.com/oauth2/token"

#: Запас до истечения access-токена, чтобы не отдать почти протухший (сек).
_TIMEOUT_S = 10.0


class WebDataError(RuntimeError):
    """iRacing недоступен, учётка неверна или /token/data ответил ошибкой."""


class InvalidGrantError(WebDataError):
    """`invalid_grant`: refresh истёк/отозван или пара логина неверна.

    Отдельный подтип, чтобы `auth` знал, когда стирать токены и слать на вход,
    а когда (сеть) — просто деградировать.
    """


@dataclass(frozen=True)
class TokenResponse:
    """Разобранный ответ /token. `refresh_token` может отсутствовать в ответе."""

    access_token: str
    expires_in: int
    refresh_token: str | None
    refresh_token_expires_in: int | None = None


def mask(secret: str, identifier: str) -> str:
    """`base64(sha256(secret + identifier.strip().lower()))` — как требует iRacing."""
    normalized = identifier.strip().lower()
    digest = hashlib.sha256(f"{secret}{normalized}".encode("utf-8")).digest()
    return base64.b64encode(digest).decode("ascii")
