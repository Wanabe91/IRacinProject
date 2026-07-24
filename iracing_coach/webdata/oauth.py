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

#: Таймаут HTTP-запроса к /token (сек).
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


def _post(data: dict[str, str]) -> TokenResponse:
    """POST form-encoded к /token, разбор ответа в TokenResponse.

    `invalid_grant` -> `InvalidGrantError`; прочие не-200 и сетевые сбои ->
    `WebDataError`. В текст ошибки уходит только код и поле `error`, но никогда
    само `data` (там маскированные пароль/секрет/refresh-токен)."""
    try:
        r = requests.post(TOKEN_URL, data=data, timeout=_TIMEOUT_S)
    except requests.RequestException as exc:
        # Только тип исключения, без repr(data).
        raise WebDataError(f"сеть iRacing недоступна: {type(exc).__name__}") from None

    if r.status_code != 200:
        error = ""
        try:
            error = str(r.json().get("error", ""))
        except ValueError:
            error = ""
        if error == "invalid_grant":
            raise InvalidGrantError("iRacing отклонил учётку/refresh (invalid_grant)")
        raise WebDataError(f"iRacing /token вернул {r.status_code} ({error or 'без кода'})")

    try:
        body = r.json()
    except ValueError:
        raise WebDataError("iRacing /token вернул нечитаемый ответ") from None
    if not isinstance(body, dict):
        raise WebDataError("iRacing /token вернул неожиданный ответ")
    access_token = body.get("access_token")
    if not access_token:
        raise WebDataError("iRacing /token не вернул access_token")
    try:
        expires_in = int(body.get("expires_in", 0))
    except (ValueError, TypeError):
        raise WebDataError("iRacing /token вернул нечисловой expires_in") from None
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        refresh_token=body.get("refresh_token"),
        refresh_token_expires_in=body.get("refresh_token_expires_in"),
    )


def password_grant(email: str, password: str, client_id: str,
                   client_secret: str) -> TokenResponse:
    """`grant_type=password_limited`. Пароль и секрет уходят маскированными."""
    return _post({
        "grant_type": "password_limited",
        "client_id": client_id,
        "client_secret": mask(client_secret, client_id),
        "username": email.strip(),
        "password": mask(password, email),
        "scope": "iracing.auth",
    })


def refresh_grant(refresh_token: str, client_id: str,
                  client_secret: str) -> TokenResponse:
    """`grant_type=refresh_token`. Refresh одноразовый — ответ несёт новый."""
    return _post({
        "grant_type": "refresh_token",
        "client_id": client_id,
        "client_secret": mask(client_secret, client_id),
        "refresh_token": refresh_token,
    })
