"""CLI live: headless-прогон движка, печать телеметрии/статуса в stdout."""

from __future__ import annotations

from iracing_coach import cli


def test_live_replay_prints_telemetry_and_finishes(race_ibt, capsys):
    rc = cli.main(["live", "--replay", str(race_ibt)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "топливо" in out          # хотя бы один телеметрийный кадр напечатан
    assert "стинт завершён" in out   # финальный статус


def test_live_without_replay_and_no_sim_reports_gracefully(capsys, monkeypatch):
    # Источник не подключён (сима нет) → корректное сообщение, код 1, не трейсбек.
    from iracing_coach.realtime import source

    monkeypatch.setattr(source.IrsdkSource, "connected", lambda self: False)
    rc = cli.main(["live"])
    assert rc == 1
    assert "сим не запущен" in capsys.readouterr().err


def test_live_replay_with_advisor_uses_provider(race_ibt, capsys, monkeypatch):
    from iracing_coach.ai import config as ai_config
    from iracing_coach.ai.provider import FakeProvider, TextChunk

    monkeypatch.setattr(ai_config, "load",
                        lambda *a, **k: ai_config.AiConfig(kind="anthropic", model="m"))
    monkeypatch.setattr(
        ai_config, "build_provider",
        lambda *a, **k: FakeProvider(script=[[TextChunk("реплика")] for _ in range(200)]),
    )
    rc = cli.main(["live", "--replay", str(race_ibt), "--advisor"])
    assert rc == 0
    assert "реплика" in capsys.readouterr().out
