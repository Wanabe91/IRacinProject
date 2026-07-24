"""Состояние входа процесса — модульный синглтон с кэшем OAuth-токена.

«Аутентифицирован» для шлюза = в хранилище лежит полная учётка
(`has_credentials`), проверяется без сети. Живой клиент нужен для свежести
онлайн-данных, но не блокирует локальный анализ: `client()` при недоступном
iRacing отдаёт `None`, а не бросает.

Access-токен живёт ~600 с и только в памяти процесса; на диск не пишется никогда.
Refresh-токен одноразовый: каждый refresh-grant возвращает новый, и мы сохраняем
его СРАЗУ, до использования нового access-токена, — иначе обрыв между «старый
использован» и «новый сохранён» рвёт цепочку и требует повторного входа.
`invalid_grant` (refresh истёк/отозван) стирает refresh -> шлюз ведёт на вход;
сетевой сбой — просто `None` (деградируем, учётку не трогаем).
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from . import client as _client_mod
from . import credentials
from . import oauth as _oauth

#: Кэш процесса: живой клиент, access-токен, монотонный дедлайн, cust_id.
_client: object | None = None
_access_token: str | None = None
_expiry: float = 0.0
_custid: int | None = None

#: Источник времени (монотонный) — вынесен, чтобы тест управлял «часами».
_monotonic = time.monotonic
#: Источник времени по UTC (для абсолютного срока refresh-токена) — тоже
#: вынесен, чтобы тест мог зафиксировать «сейчас».
_utcnow = lambda: datetime.now(timezone.utc)
#: Запас до истечения: отдаём токен, если до конца больше этого (сек).
_SKEW_S = 60


def reset() -> None:
    """Сбросить кэш процесса (хранилище не трогает). Для тестов и logout."""
    global _client, _access_token, _expiry, _custid
    _client = None
    _access_token = None
    _expiry = 0.0
    _custid = None


def has_credentials() -> bool:
    """Есть ли сохранённая учётка. Проксирует в `credentials`; на нём guard."""
    return credentials.has_credentials()


def online() -> bool:
    """Есть ли уже установленный живой клиент. НЕ инициирует вход и сеть."""
    return _client is not None


def _extract_custid(live: object) -> int | None:
    try:
        return int(live.member_info().get("cust_id"))
    except Exception:  # noqa: BLE001 — нет cust_id/протухший токен не должны ронять
        return None


def _apply_token(token: _oauth.TokenResponse) -> None:
    global _access_token, _expiry
    _access_token = token.access_token
    _expiry = _monotonic() + token.expires_in - _SKEW_S


def _store_refresh_expiry(token: _oauth.TokenResponse) -> None:
    """Срок жизни refresh-токена — дефицитного ресурса — в settings, если известен.

    iRacing не всегда присылает `refresh_token_expires_in`; тогда молчим и
    ничего не пишем (не выдумываем значение)."""
    if token.refresh_token_expires_in is None:
        return
    expires_at = _utcnow() + timedelta(seconds=token.refresh_token_expires_in)
    credentials.set_refresh_expiry(expires_at.isoformat())


def client() -> object | None:
    """Живой клиент: из памяти при живом токене, иначе тихий refresh.

    Нет учётки / сеть легла -> None (не бросает). `invalid_grant` -> стираем
    refresh и None (шлюз уведёт на вход).
    """
    global _client, _custid
    if _client is not None and _monotonic() < _expiry:
        return _client

    creds = credentials.load()
    if creds is None:
        return None
    try:
        token = _oauth.refresh_grant(creds.refresh_token, creds.client_id,
                                     creds.client_secret)
    except _oauth.InvalidGrantError:
        credentials.clear_tokens()
        reset()
        return None
    except _oauth.WebDataError:
        return None  # сеть — деградируем, учётку не трогаем

    # Ротацию сохраняем ДО использования нового access-токена. Срок жизни
    # пишем только вместе с новым refresh-токеном — иначе он относится к
    # токену, которого мы не сохраняли.
    if token.refresh_token:
        credentials.set_refresh_token(token.refresh_token)
        _store_refresh_expiry(token)
    _apply_token(token)
    _client = _client_mod.build_client(_access_token)
    _custid = _extract_custid(_client)
    return _client


def login(email: str, password: str, client_id: str, client_secret: str) -> None:
    """Живая проверка входа (password_limited). Успех — сохранить учётку и кэш.

    Провал бросает `WebDataError`/`InvalidGrantError`, и учётка НЕ сохраняется.
    """
    global _client, _custid
    token = _oauth.password_grant(email, password, client_id, client_secret)
    if not token.refresh_token:
        raise _oauth.WebDataError("iRacing не вернул refresh-токен на входе")
    credentials.set_login(email, client_id, client_secret, token.refresh_token)
    _store_refresh_expiry(token)
    _apply_token(token)
    _client = _client_mod.build_client(_access_token)
    _custid = _extract_custid(_client)


def logout() -> None:
    """Полный выход: стереть учётку и сбросить состояние процесса."""
    credentials.clear()
    reset()


def member_custid() -> int | None:
    """cust_id аутентифицированного пилота. Тихо логинится/обновляется при нужде."""
    if _custid is not None:
        return _custid
    if client() is None:
        return None
    return _custid
