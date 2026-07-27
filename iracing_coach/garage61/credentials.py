"""Учётка Garage61 (OAuth2 authorization_code+PKCE): часть в settings.json,
секреты — в OS credential store.

``client_id`` и ``redirect_uri`` — не секреты, лежат в ``data/settings.json``
рядом с настройками iRacing. ``client_secret`` и ``refresh_token`` — секреты,
в ``keyring`` (тот же сервис ``"iracing-coach"``, что и ключ LLM-провайдера и
учётки iRacing, РАЗНЫЕ ``username``: ``garage61_client_secret``,
``garage61_refresh_token``). Разделять сервисы нет смысла: backend у один, а
пространство username даёт независимые «слоты».

``has_credentials`` не ходит в сеть и не тянет ``garage61api``: на нём стоит
guard HTTP-слоя (Инвариант). ``clear_tokens`` стирает только refresh — этого
достаточно, чтобы шлюз увёл на вход, не заставляя заново вводить параметры
приложения (``client_id``/``client_secret`` остаются для быстрого повторного
входа).
"""

from __future__ import annotations

from dataclasses import dataclass

import keyring
from keyring.errors import PasswordDeleteError

from .. import settings as app_settings

_SERVICE = "iracing-coach"
_SECRET_KEY = "garage61_client_secret"
_REFRESH_KEY = "garage61_refresh_token"


@dataclass(frozen=True)
class OAuthCredentials:
    """Полная учётка для refresh-grant. Все четыре поля непустые."""

    client_id: str
    redirect_uri: str
    client_secret: str
    refresh_token: str


def set_app_credentials(client_id: str, redirect_uri: str,
                        client_secret: str) -> None:
    """Сохранить ТОЛЬКО параметры приложения (до получения refresh-токена).

    Для первичной настройки: ``client_id``/``redirect_uri`` — в settings,
    ``client_secret`` — в keyring. ``refresh_token`` появится после успешного
    OAuth-обмена — тогда ``set_login`` допишет и его. Без этой раздельной записи
    первичный вход (CLI/web) не с чего было бы начинать: ``set_login`` требует
    refresh, которого ещё нет.
    """
    settings = app_settings.load()
    settings.garage61_client_id = client_id
    settings.garage61_redirect_uri = redirect_uri
    app_settings.save(settings)
    keyring.set_password(_SERVICE, _SECRET_KEY, client_secret)


def get_client_secret() -> str | None:
    """Только ``client_secret`` из keyring (для callback до полной учётки)."""
    return keyring.get_password(_SERVICE, _SECRET_KEY)


def set_login(client_id: str, redirect_uri: str, client_secret: str,
              refresh_token: str) -> None:
    """Сохранить полную учётку после успешного OAuth-обмена."""
    settings = app_settings.load()
    settings.garage61_client_id = client_id
    settings.garage61_redirect_uri = redirect_uri
    app_settings.save(settings)
    keyring.set_password(_SERVICE, _SECRET_KEY, client_secret)
    keyring.set_password(_SERVICE, _REFRESH_KEY, refresh_token)


def set_refresh_token(refresh_token: str) -> None:
    """Обновить только refresh-токен (ротация после каждого refresh-grant)."""
    keyring.set_password(_SERVICE, _REFRESH_KEY, refresh_token)


def set_refresh_expiry(expires_at_iso: str) -> None:
    """Сохранить момент истечения текущего refresh-токена (ISO-время, UTC).

    Не секрет — лежит в settings.json рядом с ``client_id``/``redirect_uri``.
    Garage61 может не присылать срок жизни вовсе; тогда эта функция просто не
    вызывается, и поле остаётся пустым (не выдумываем значение)."""
    settings = app_settings.load()
    settings.garage61_refresh_expires_at = expires_at_iso
    app_settings.save(settings)


def load() -> OAuthCredentials | None:
    """Полная учётка или ``None``, если чего-то из четырёх нет."""
    settings = app_settings.load()
    client_id = settings.garage61_client_id
    redirect_uri = settings.garage61_redirect_uri
    client_secret = keyring.get_password(_SERVICE, _SECRET_KEY)
    refresh_token = keyring.get_password(_SERVICE, _REFRESH_KEY)
    if not (client_id and redirect_uri and client_secret and refresh_token):
        return None
    return OAuthCredentials(client_id, redirect_uri, client_secret, refresh_token)


def clear_tokens() -> None:
    """Стереть только refresh-токен: шлюз уведёт на вход. Молча ок, если его нет.

    Заодно стирает сохранённый срок его жизни — токена больше нет, показывать
    старый дедлайн в ``status`` было бы враньём."""
    try:
        keyring.delete_password(_SERVICE, _REFRESH_KEY)
    except PasswordDeleteError:
        pass
    settings = app_settings.load()
    if settings.garage61_refresh_expires_at:
        settings.garage61_refresh_expires_at = ""
        app_settings.save(settings)


def clear() -> None:
    """Полный выход: стереть ``client_id``, оба секрета и срок жизни.

    ``redirect_uri`` НЕ трогаем: это конфиг приложения (с дефолтом), а не секрет
    и не часть учётки конкретного пилота — пригодится для повторного входа без
    повторного ввода. После ``clear`` ``has_credentials`` = ``False``, т.к.
    ``client_id`` и секреты пусты."""
    settings = app_settings.load()
    settings.garage61_client_id = ""
    settings.garage61_refresh_expires_at = ""
    app_settings.save(settings)
    for key in (_SECRET_KEY, _REFRESH_KEY):
        try:
            keyring.delete_password(_SERVICE, key)
        except PasswordDeleteError:
            pass


def has_credentials() -> bool:
    """Есть ли полная учётка (наличие, не валидность). Без сети и без SDK."""
    return load() is not None
