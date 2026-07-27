"""OAuth2 grants для Garage61 (``authorization_code`` + PKCE и ``refresh_token``).

Нижний слой ``garage61/``: только ``requests``/``hashlib``/``base64``/``secrets``,
БЕЗ ``garage61api`` (инвариант ленивого SDK). Токены здесь только добываются;
носителем access-токена служит ``client.build_client`` (SDK шлёт его как
``Authorization: Bearer``).

В отличие от ``webdata/oauth.py`` (iRacing: ``password_limited`` + маскировка
секрета через ``base64(sha256(secret + id))``), здесь standard OAuth2
authorization_code с PKCE (RFC 7636):

- ``client_secret`` и ``refresh_token`` уходят **открытым текстом** — никакой
  маскировки, как того требует сам Garage61 (standard OAuth);
- каждый обмен несёт ``code_verifier`` (PKCE), а ``exchange_code`` — ещё и ``code``;
- тело запроса (секрет/refresh/verifier) НИКОГДА не попадает в текст ошибки —
  только HTTP-код и поле ``error`` из JSON-ответа (как в ``webdata/oauth.py``).

SDK ``garage61api`` имеет свой ``refresh_token()``, но он зовёт
``raise_for_status`` и не различает ``invalid_grant`` и сетевой сбой — нам это
не подходит (контракт ``auth`` требует их различать). Поэтому пишем свой.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from urllib.parse import urlencode

import requests

#: Единая точка выдачи токенов. Подтверждено в методе ``refresh_token`` SDK
#: ``garage61api.client`` (``https://garage61.net/api/oauth/token``).
TOKEN_URL = "https://garage61.net/api/oauth/token"

#: Авторизационный endpoint: сюда браузер уходит за разрешением пилота.
#: (по аналогии с ``/token``; публичной документации endpoint-списка нет —
#: страница Garage61 для разработчиков SPA).
AUTHORIZE_URL = "https://garage61.net/api/oauth/authorize"

#: Таймаут HTTP-запроса к /token (сек).
_TIMEOUT_S = 10.0


class Garage61Error(RuntimeError):
    """Garage61 недоступен, учётка неверна или /oauth/token ответил ошибкой."""


class InvalidGrantError(Garage61Error):
    """``invalid_grant``: refresh истёк/отозван, код уже использован или пара неверна.

    Отдельный подтип, чтобы ``auth`` знал, когда стирать токены и слать на вход,
    а когда (сеть) — просто деградировать до ``None``.
    """


class PkceError(Garage61Error):
    """PKCE-сессия не найдена или истекла: state не сверяется, верификатор утерян.

    Своё исключение (не ``InvalidGrantError``): причина не в Garage61, а в том,
    что мы сами не дождались callback в TTL (300 с) или state подделан (CSRF).
    """


@dataclass(frozen=True)
class TokenResponse:
    """Разобранный ответ /token. ``refresh_token`` может отсутствовать в ответе."""

    access_token: str
    expires_in: int
    refresh_token: str | None
    refresh_token_expires_in: int | None = None


def _b64url(raw: bytes) -> str:
    """base64url без паддинга — кодировка PKCE-параметров (RFC 7636 § Appendix B)."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def new_code_verifier() -> str:
    """PKCE ``code_verifier``: 43 символа (base64url от 32 случайных байт).

    Длина попадает в допустимый RFC 7636 диапазон 43-128; 32 байта энтропии
    достаточно, чтобы угадать verifier было невозможно.
    """
    return _b64url(secrets.token_bytes(32))


def code_challenge(verifier: str) -> str:
    """S256 ``code_challenge``: ``base64url(sha256(verifier))`` без паддинга."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return _b64url(digest)


def new_state() -> str:
    """Случайный ``state`` для авторизационного редиректа (base64url от 16 байт).

    Связывает ``begin_authorize`` и ``complete_authorize`` в одном процессе;
    защищает от CSRF (чужой сайт не может подсунуть свой ``code`` — state не сойдётся).
    """
    return _b64url(secrets.token_bytes(16))


def authorize_url(client_id: str, redirect_uri: str, scope: str,
                  state: str, challenge: str) -> str:
    """Собрать URL авторизации: ``GET /oauth/authorize`` с PKCE-параметрами.

    Все параметры url-encoded через ``urlencode``: scope содержит пробелы, а
    redirect_uri — схему/хост/двоеточия, формировать строку руками опасно.
    """
    params = urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": scope,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    return f"{AUTHORIZE_URL}?{params}"


def _post(data: dict[str, str]) -> TokenResponse:
    """POST form к /token, разбор ответа в ``TokenResponse``.

    ``invalid_grant`` -> ``InvalidGrantError``; прочие не-200 и сетевые сбои ->
    ``Garage61Error``. В текст ошибки уходит только код и поле ``error``, но
    никогда само ``data`` (там открытые ``client_secret``/``refresh_token``/
    ``code_verifier``)."""
    try:
        r = requests.post(TOKEN_URL, data=data, timeout=_TIMEOUT_S)
    except requests.RequestException as exc:
        raise Garage61Error(f"сеть Garage61 недоступна: {type(exc).__name__}") from None

    if r.status_code != 200:
        error = ""
        try:
            error = str(r.json().get("error", ""))
        except ValueError:
            error = ""
        if error == "invalid_grant":
            raise InvalidGrantError(
                "Garage61 отклонил учётку/refresh/code (invalid_grant)"
            )
        raise Garage61Error(
            f"Garage61 /token вернул {r.status_code} ({error or 'без кода'})"
        )

    try:
        body = r.json()
    except ValueError:
        raise Garage61Error("Garage61 /token вернул нечитаемый ответ") from None
    if not isinstance(body, dict):
        raise Garage61Error("Garage61 /token вернул неожиданный ответ")
    access_token = body.get("access_token")
    if not access_token:
        raise Garage61Error("Garage61 /token не вернул access_token")
    try:
        expires_in = int(body.get("expires_in", 0))
    except (ValueError, TypeError):
        raise Garage61Error("Garage61 /token вернул нечисловой expires_in") from None
    return TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        refresh_token=body.get("refresh_token"),
        refresh_token_expires_in=body.get("refresh_token_expires_in"),
    )


def exchange_code(code: str, code_verifier: str, client_id: str,
                  client_secret: str, redirect_uri: str) -> TokenResponse:
    """``grant_type=authorization_code`` с PKCE.

    Секрет и верификатор уходят открытым текстом (standard OAuth, без маскировки
    как у iRacing). ``redirect_uri`` обязан совпадать с тем, что был в запросе
    авторизации — иначе Garage61 отклонит обмен.
    """
    return _post({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "client_secret": client_secret,
        "code_verifier": code_verifier,
    })


def refresh_grant(refresh_token: str, client_id: str, client_secret: str,
                  redirect_uri: str) -> TokenResponse:
    """``grant_type=refresh_token``. Секрет и refresh — открытым текстом.

    ``redirect_uri`` Garage61 требует даже для refresh (как и SDK); передаём
    как есть. Refresh одноразовый — ответ несёт новый ``refresh_token``.
    """
    return _post({
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
    })
