"""Обёртка над Garage61Client: ленивый импорт, построение по access-токену.

Зеркало ``tests/test_webdata_client.py``.
"""

from __future__ import annotations

from iracing_coach.garage61 import client, oauth


def test_garage61error_is_the_oauth_type():
    # Единый тип ошибки на весь слой; client.Garage61Error живёт в oauth.
    assert client.Garage61Error is oauth.Garage61Error


def test_build_client_passes_token_as_token_kwarg(monkeypatch):
    """SDK принимает ``token=`` (НЕ ``access_token=``); фиксируем это как контракт."""
    captured = {}

    class FakeG61Cls:
        def __init__(self, token=None):
            captured["token"] = token

    monkeypatch.setattr(client, "_garage61_client", lambda: FakeG61Cls)
    live = client.build_client("AT-123")
    assert isinstance(live, FakeG61Cls)
    assert captured == {"token": "AT-123"}


def test_build_client_does_not_import_sdk_until_called(monkeypatch):
    """Ленивый импорт: ``_garage61_client`` зовётся только внутри build_client."""
    called = {"n": 0}

    class FakeG61Cls:
        def __init__(self, token=None):
            pass

    def factory():
        called["n"] += 1
        return FakeG61Cls

    monkeypatch.setattr(client, "_garage61_client", factory)
    assert called["n"] == 0  # импорт модуля ничего не подтянул
    client.build_client("AT")
    assert called["n"] == 1
