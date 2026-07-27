"""Тонкая обёртка над ``Garage61Client`` из ``garage61api`` — носитель access-токена.

``garage61api`` импортируется лениво внутри ``_garage61_client``: пакет
подгружается на первом живом обращении, а не на импорте приложения — иначе
``api.py``, которому нужен лишь ``auth.has_credentials``, тянул бы SDK
транзитивно (Инвариант, проверяется ``tests/test_garage61_isolation.py``).

Сам SDK никакого OAuth не делает: конструктор принимает готовый ``token`` и
шлёт его как ``Authorization: Bearer``. Всё добывание/обновление токенов — в
``oauth.py``. ``Garage61Error`` определён в ``oauth.py`` и реэкспортируется
здесь для удобства ссылок (``client.Garage61Error``).
"""

from __future__ import annotations

from .oauth import Garage61Error  # реэкспорт: client.Garage61Error по-прежнему валиден

__all__ = ["Garage61Error", "build_client"]


def _garage61_client():
    """Класс ``Garage61Client`` — ленивый импорт. Вынесен, чтобы тест подменял его.

    Конструктор установленной версии SDK: ``Garage61Client(token="ACCESS_TOKEN")``
    (имя аргумента именно ``token``, не ``access_token``). Методы данных, которые
    понадобятся дальше (Этапы 2/5): ``me()``, ``me_statistics(...)``, ``laps(...)``,
    ``lap_csv(lap_id)``, ``cars()``, ``tracks()``, ``set_token(new_token)``.
    """
    from garage61api.client import Garage61Client

    return Garage61Client


def build_client(access_token: str) -> object:
    """Живой SDK-клиент на готовом access-токене (без сети на этом шаге).

    SDK читает bundled ``ids.json`` (мост iRacing→Garage61 ID) в конструкторе —
    это чтение файла, не сеть. Токен валидируется лениво: SDK поставит его в
    заголовок, а невалидность выясняется первым же обращением к /v1/* (SDK
    бросит ``requests.HTTPError``).
    """
    client_cls = _garage61_client()
    return client_cls(token=access_token)
