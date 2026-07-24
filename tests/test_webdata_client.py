"""Обёртка над irDataClient: ленивый импорт, типизированная ошибка."""

from __future__ import annotations

import pytest

from iracing_coach.webdata import client


def test_authenticate_wraps_failure_as_webdataerror(monkeypatch):
    """Провал конструктора/проверки — это WebDataError, а не сырое исключение SDK."""

    class Boom:
        def __init__(self, *a, **k):
            raise RuntimeError("Invalid login")

    monkeypatch.setattr(client, "_ir_data_client", lambda: Boom)
    with pytest.raises(client.WebDataError):
        client.authenticate("me@example.com", "wrong")


def test_authenticate_returns_live_client(monkeypatch):
    class Ok:
        def __init__(self, username, password):
            self.username = username

        def member_info(self):
            return {"cust_id": 42}

    monkeypatch.setattr(client, "_ir_data_client", lambda: Ok)
    live = client.authenticate("me@example.com", "right")
    assert live.member_info()["cust_id"] == 42
