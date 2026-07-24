"""CLI iracing-coach stats: строка-предупреждение о сроке жизни refresh-токена."""

from __future__ import annotations

import datetime as dt

import pytest

from iracing_coach import cli, db, settings as app_settings
from iracing_coach.webdata import credentials


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    db_path = tmp_path / "iracing.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    return db_path


def _run(db_path):
    return cli.main(["--db", str(db_path), "stats"])


def test_stats_silent_without_expiry(isolated, capsys):
    assert _run(isolated) == 0
    out = capsys.readouterr().out
    assert "iRacing" not in out


def test_stats_shows_future_expiry(isolated, capsys):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    future = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=3)
    credentials.set_refresh_expiry(future.isoformat())
    assert _run(isolated) == 0
    out = capsys.readouterr().out
    assert "iRacing" in out
    assert str(future.year) in out


def test_stats_flags_past_expiry(isolated, capsys):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    past = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)
    credentials.set_refresh_expiry(past.isoformat())
    assert _run(isolated) == 0
    out = capsys.readouterr().out
    assert "истёк" in out


def test_stats_degrades_on_naive_expiry(isolated, capsys):
    """Регрессия: наивная (без tzinfo) дата в settings не должна ронять cmd_stats.

    Сравнение aware/naive datetime бросает TypeError, а не ValueError — этот
    случай ловил только `except ValueError`. Битые данные должны деградировать
    молча (как отсутствующий/непарсимый срок), а не падать."""
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    credentials.set_refresh_expiry("2027-01-01T00:00:00")
    assert _run(isolated) == 0
    out = capsys.readouterr().out
    assert "база пуста" in out
