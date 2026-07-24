"""Учётка iRacing (OAuth2): часть в settings.json, секреты — в OS credential store.

Пароль пользователя НЕ хранится: он нужен один раз для `password_limited` grant, а
дальше живёт только refresh-токен. Email и client_id — не секреты, лежат в
`data/settings.json`. client_secret и refresh_token — секреты, в `keyring` (тот же
сервис, что и ключ LLM-провайдера, разные username).

`has_credentials` не ходит в сеть и не тянет `iracingdataapi`: на нём стоит guard
HTTP-слоя (Инвариант). `clear_tokens` стирает только refresh — этого достаточно,
чтобы шлюз увёл на вход, не заставляя заново вводить client_id/secret.
"""

from __future__ import annotations

from dataclasses import dataclass

import keyring
from keyring.errors import PasswordDeleteError

from .. import settings as app_settings

_SERVICE = "iracing-coach"
_SECRET_KEY = "iracing_client_secret"
_REFRESH_KEY = "iracing_refresh_token"


@dataclass(frozen=True)
class OAuthCredentials:
    """Полная учётка для refresh-grant. Все четыре поля непустые."""

    email: str
    client_id: str
    client_secret: str
    refresh_token: str


def set_login(email: str, client_id: str, client_secret: str,
              refresh_token: str) -> None:
    """Сохранить учётку после успешного входа. Пароль сюда не передаётся."""
    settings = app_settings.load()
    settings.iracing_email = email
    settings.iracing_client_id = client_id
    app_settings.save(settings)
    keyring.set_password(_SERVICE, _SECRET_KEY, client_secret)
    keyring.set_password(_SERVICE, _REFRESH_KEY, refresh_token)


def set_refresh_token(refresh_token: str) -> None:
    """Обновить только refresh-токен (ротация после каждого refresh-grant)."""
    keyring.set_password(_SERVICE, _REFRESH_KEY, refresh_token)


def load() -> OAuthCredentials | None:
    """Полная учётка или None, если чего-то из четырёх нет."""
    settings = app_settings.load()
    email = settings.iracing_email
    client_id = settings.iracing_client_id
    client_secret = keyring.get_password(_SERVICE, _SECRET_KEY)
    refresh_token = keyring.get_password(_SERVICE, _REFRESH_KEY)
    if not (email and client_id and client_secret and refresh_token):
        return None
    return OAuthCredentials(email, client_id, client_secret, refresh_token)


def clear_tokens() -> None:
    """Стереть только refresh-токен: шлюз уведёт на вход. Молча ок, если его нет."""
    try:
        keyring.delete_password(_SERVICE, _REFRESH_KEY)
    except PasswordDeleteError:
        pass


def clear() -> None:
    """Полный выход: стереть email, client_id и оба секрета. Молча ок при отсутствии."""
    settings = app_settings.load()
    settings.iracing_email = ""
    settings.iracing_client_id = ""
    app_settings.save(settings)
    for key in (_SECRET_KEY, _REFRESH_KEY):
        try:
            keyring.delete_password(_SERVICE, key)
        except PasswordDeleteError:
            pass


def has_credentials() -> bool:
    """Есть ли полная учётка (наличие, не валидность). Без сети и без SDK."""
    return load() is not None
