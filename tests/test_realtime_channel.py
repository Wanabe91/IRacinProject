"""channel.py: шаблонные реплики и запись подсказок в live_advice."""

from __future__ import annotations

from iracing_coach import db
from iracing_coach.realtime.channel import Advice, TextChannel, template_text
from iracing_coach.realtime.events import Event


def test_template_fuel_marginal_mentions_numbers():
    ev = Event("fuel_marginal", {
        "laps_of_fuel": 8.0, "laps_remaining": 11.0, "fuel_per_lap": 2.6,
    })
    text = template_text(ev)
    assert "8" in text and "11" in text


def test_template_lap_completed_reports_pace():
    ev = Event("lap_completed", {"last_lap_time": 31.2, "pace_delta": 1.2})
    assert "31.2" in template_text(ev) or "1.2" in template_text(ev)


def test_text_channel_persists_to_live_advice(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    ch = TextChannel(conn, session_ref="replay:demo")
    ch.deliver(Advice(event="fuel_marginal", text="долить 14 л", snapshot={"a": 1}))
    rows = conn.execute("SELECT event, text, session_ref FROM live_advice").fetchall()
    assert len(rows) == 1
    assert rows[0]["event"] == "fuel_marginal"
    assert rows[0]["text"] == "долить 14 л"
    assert rows[0]["session_ref"] == "replay:demo"
    conn.close()
