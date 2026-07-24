"""Учётка iRacing: email в settings.json, пароль в OS credential store.

Пароль хранится ровно как ключ LLM-провайдера (`ai/config.py`): через `keyring`,
адрес — пара (service="iracing-coach", username="iracing_password"). Email —
не секрет, поэтому лежит в `data/settings.json` рядом с прочими настройками.

`has_credentials` не ходит в сеть и не тянет `iracingdataapi`: на нём стоит guard
HTTP-слоя, а он не должен подтягивать SDK на импорте `api.py` (Инвариант).
"""

from __future__ import annotations

import keyring
from keyring.errors import PasswordDeleteError

from .. import settings as app_settings

#: Тот же сервис, что и у ключа провайдера; ключи различаются username.
_SERVICE = "iracing-coach"
_PASSWORD_KEY = "iracing_password"


def set_credentials(email: str, password: str) -> None:
    """Сохранить учётку: email в настройки, пароль в OS credential store."""
    settings = app_settings.load()
    settings.iracing_email = email
    app_settings.save(settings)
    keyring.set_password(_SERVICE, _PASSWORD_KEY, password)


def get_credentials() -> tuple[str, str] | None:
    """(email, password) или None, если чего-то из пары нет."""
    email = app_settings.load().iracing_email
    if not email:
        return None
    password = keyring.get_password(_SERVICE, _PASSWORD_KEY)
    if not password:
        return None
    return email, password


def clear_credentials() -> None:
    """Стереть учётку целиком. Молча ок, если её и не было."""
    settings = app_settings.load()
    settings.iracing_email = ""
    app_settings.save(settings)
    try:
        keyring.delete_password(_SERVICE, _PASSWORD_KEY)
    except PasswordDeleteError:
        pass


def has_credentials() -> bool:
    """Есть ли сохранённая учётка. Без сети и без SDK — только keyring+settings."""
    return get_credentials() is not None
