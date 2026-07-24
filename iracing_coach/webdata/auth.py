"""Состояние входа процесса — модульный синглтон.

«Аутентифицирован» для целей шлюза = в keyring лежит учётка (`has_credentials`).
Живой вход нужен для свежести онлайн-данных, но не блокирует локальный анализ:
`client()` при недоступном iRacing отдаёт `None`, а не бросает — потребители-
читатели деградируют. Единственный модуль `webdata/`, который импортирует
`api.py` (только ради шлюза).
"""

from __future__ import annotations

from . import client as _client_mod
from . import credentials

#: Закэшированный живой клиент и cust_id аутентифицированного пилота.
_client: object | None = None
_custid: int | None = None


def reset() -> None:
    """Сбросить кэш процесса (учётку в keyring не трогает). Для тестов и logout."""
    global _client, _custid
    _client = None
    _custid = None


def has_credentials() -> bool:
    """Есть ли сохранённая учётка. Проксирует в `credentials`; на нём guard."""
    return credentials.has_credentials()


def _extract_custid(live: object) -> int | None:
    try:
        return int(live.member_info().get("cust_id"))
    except Exception:  # noqa: BLE001 — нет cust_id не должно ронять вход
        return None


def online() -> bool:
    """Есть ли уже установленный живой клиент. НЕ инициирует вход — возвращает
    только факт закэшированного клиента, поэтому не делает сетевого обращения.
    Статус-ручку нельзя вешать на живой `client()`: она открытая и опрашивается
    фронтом на загрузке страницы, а credentialed-but-offline это подвесило бы её
    на таймаут SDK."""
    return _client is not None


def client() -> object | None:
    """Живой клиент: из памяти, иначе тихий вход из сохранённой учётки.

    Нет учётки или вход не удался (офлайн/iRacing лёг) → None. Не бросает.
    """
    global _client, _custid
    if _client is not None:
        return _client
    creds = credentials.get_credentials()
    if creds is None:
        return None
    try:
        live = _client_mod.authenticate(*creds)
    except _client_mod.WebDataError:
        return None
    _client = live
    _custid = _extract_custid(live)
    return _client


def login(email: str, password: str) -> None:
    """Живая проверка входа. Успех: сохранить учётку, закэшировать клиент+custid.

    Провал бросает `WebDataError`, и учётка НЕ сохраняется — на диске не остаётся
    заведомо нерабочей пары.
    """
    global _client, _custid
    live = _client_mod.authenticate(email, password)  # бросит WebDataError
    _client = live
    _custid = _extract_custid(live)
    credentials.set_credentials(email, password)


def logout() -> None:
    """Стереть учётку и сбросить состояние процесса."""
    credentials.clear_credentials()
    reset()


def member_custid() -> int | None:
    """cust_id аутентифицированного пилота (для профиля). Тихо логинится при нужде."""
    if _custid is not None:
        return _custid
    if client() is None:
        return None
    return _custid
