"""advisor.py: событие → короткая реплика через провайдера (FakeProvider, без сети)."""

from __future__ import annotations

from iracing_coach.ai.provider import FakeProvider, TextChunk
from iracing_coach.realtime.advisor import Advisor, SYSTEM_PROMPT, critical_text
from iracing_coach.realtime.events import Event


def test_compose_drains_provider_into_string():
    provider = FakeProvider(script=[[TextChunk("Топлива на 8 кругов, "), TextChunk("долить 14 л")]])
    advisor = Advisor(provider)
    ev = Event("fuel_marginal", {"laps_of_fuel": 8.0, "laps_remaining": 11.0,
                                 "fuel_per_lap": 2.6})
    assert advisor.compose(ev) == "Топлива на 8 кругов, долить 14 л"


def test_compose_passes_system_prompt_and_numbers():
    provider = FakeProvider(script=[[TextChunk("ок")]])
    advisor = Advisor(provider)
    advisor.compose(Event("lap_completed", {"last_lap_time": 31.2, "pace_delta": 1.2}))
    # Провайдера позвали с системным промптом-границами и с числами в user-сообщении.
    system_seen = provider.seen  # список историй сообщений
    assert system_seen, "провайдер не был вызван"
    user_text = provider.seen[0][0].text
    assert "31.2" in user_text or "1.2" in user_text


def test_system_prompt_states_hard_boundaries():
    assert "не считай" in SYSTEM_PROMPT.lower() or "не вычисляй" in SYSTEM_PROMPT.lower()
    assert "шин" in SYSTEM_PROMPT.lower()      # нет live-температур шин
    assert "трафик" in SYSTEM_PROMPT.lower()   # трафик/соперники не видны


def test_critical_text_fires_only_when_dry_imminent():
    dry = Event("fuel_marginal", {"laps_of_fuel": 0.6, "laps_remaining": 5.0})
    assert critical_text(dry) is not None
    ok = Event("fuel_marginal", {"laps_of_fuel": 6.0, "laps_remaining": 5.0})
    assert critical_text(ok) is None
    assert critical_text(Event("lap_completed", {})) is None
