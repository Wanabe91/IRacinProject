"""Живой движок с адвайзером: подсказки идут через провайдера (FakeProvider)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from iracing_coach import api
from iracing_coach.ai.provider import FakeProvider, TextChunk
from iracing_coach.realtime import source
from iracing_coach.realtime.advisor import Advisor
from iracing_coach.realtime.engine import Engine


def _sse_frames(text):
    return [json.loads(l[5:].strip()) for l in text.splitlines() if l.startswith("data:")]


def test_live_stream_advice_from_advisor(race_ibt):
    api.reset_live_engine()
    provider = FakeProvider(script=[[TextChunk("пит в окне")] for _ in range(100)])
    api._live = Engine(
        source.ReplaySource(race_ibt, interval_s=0.0),
        telemetry_hz=10.0,
        advisor=Advisor(provider),
    )
    client = TestClient(api.app)
    with client.stream("GET", "/api/live/stream") as r:
        body = "".join(r.iter_text())
    advice = [f for f in _sse_frames(body) if f["type"] == "advice"]
    assert any(a["text"] == "пит в окне" for a in advice)
    api.reset_live_engine()


def test_live_engine_gets_advisor_when_provider_configured(tmp_path, monkeypatch, fake_keyring):
    from iracing_coach.ai import config as ai_config

    api.reset_live_engine()
    ai_config.set_api_key("anthropic", "k")
    monkeypatch.setattr(ai_config, "load",
                        lambda *a, **k: ai_config.AiConfig(kind="anthropic", model="m"))
    # build_provider не должен реально ходить в сеть — подменяем фейком.
    monkeypatch.setattr(ai_config, "build_provider",
                        lambda *a, **k: FakeProvider(script=[[TextChunk("ok")]]))
    eng = api._get_live_engine()
    assert eng.advisor is not None
    api.reset_live_engine()


def test_live_engine_gets_fuel_settings_from_app_settings(monkeypatch, fake_keyring):
    from iracing_coach import settings as app_settings
    from iracing_coach.ai import config as ai_config

    api.reset_live_engine()
    monkeypatch.setattr(ai_config, "load", lambda *a, **k: None)
    monkeypatch.setattr(
        app_settings,
        "load",
        lambda *a, **k: app_settings.AppSettings(
            live_fuel_avg_laps=7, live_fuel_margin_laps=2.5
        ),
    )
    eng = api._get_live_engine()
    assert eng.state.avg_laps == 7
    assert eng.detectors.margin_laps == 2.5
    api.reset_live_engine()
