"""Обёртка над irDataClient: ленивый импорт, построение по access-токену."""

from __future__ import annotations

from iracing_coach.webdata import client, oauth


def test_webdataerror_is_the_oauth_type():
    # Единый тип ошибки на весь слой; старые ссылки client.WebDataError живы.
    assert client.WebDataError is oauth.WebDataError


def test_build_client_passes_access_token(monkeypatch):
    captured = {}

    class FakeIr:
        def __init__(self, access_token=None, use_pydantic=None, silent=None):
            captured["access_token"] = access_token
            captured["use_pydantic"] = use_pydantic
            captured["silent"] = silent

    monkeypatch.setattr(client, "_ir_data_client", lambda: FakeIr)
    live = client.build_client("AT-123")
    assert isinstance(live, FakeIr)
    assert captured == {"access_token": "AT-123", "use_pydantic": False, "silent": True}


def test_authenticate_is_gone():
    # Легаси-вход по паролю удалён вместе с /auth.
    assert not hasattr(client, "authenticate")
