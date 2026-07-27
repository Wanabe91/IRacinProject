"""ИИ-слой: факты как единственный источник чисел, досье, цикл инженера, конфиг.

Сеть не нужна: провайдер здесь фейковый и проигрывает записанный сценарий.
"""

from __future__ import annotations

import numpy as np
import pytest

from conftest import build_ibt, synth_session
from iracing_coach import db, ingest
from iracing_coach.ai import config, dossier, engineer
from iracing_coach.ai.facts import SessionFacts
from iracing_coach.ai.provider import FakeProvider, Message, ProviderError, TextChunk, ToolCall
from iracing_coach.ai.tools import run_tool, tool_specs, TOOLS

CORNERS = ("LF", "RF", "LR", "RR")


def _engineer_channels() -> dict[str, np.ndarray]:
    """Синтетика пилотажа плюс поканальные каналы шин/шасси/условий."""
    data = synth_session()
    n = len(data["Speed"])
    speed = data["Speed"]
    for i, corner in enumerate(CORNERS):
        data[f"{corner}tempL"] = np.full(n, 80.0 + i, np.float32)
        data[f"{corner}tempM"] = np.full(n, 84.0 + i, np.float32)
        data[f"{corner}tempR"] = np.full(n, 88.0 + i, np.float32)
        data[f"{corner}tempCL"] = np.full(n, 82.0 + i, np.float32)
        data[f"{corner}tempCM"] = np.full(n, 86.0 + i, np.float32)
        data[f"{corner}tempCR"] = np.full(n, 90.0 + i, np.float32)
        data[f"{corner}wearL"] = np.full(n, 98.0, np.float32)
        data[f"{corner}wearM"] = np.full(n, 97.0, np.float32)
        data[f"{corner}wearR"] = np.full(n, 96.0, np.float32)
        data[f"{corner}pressure"] = np.full(n, 150.0 + i, np.float32)
        data[f"{corner}coldPressure"] = np.full(n, 137.0, np.float32)
        data[f"{corner}shockVel"] = (
            0.08 * np.sin(np.linspace(0.0, 20.0 * np.pi, n))
        ).astype(np.float32)
        data[f"{corner}shockDefl"] = np.full(n, 30.0, np.float32)
        data[f"{corner}rideHeight"] = np.full(n, 50.0 - i, np.float32)
        data[f"{corner}speed"] = speed.copy()
    data["TrackTemp"] = np.full(n, 30.0, np.float32)
    data["AirTemp"] = np.full(n, 22.0, np.float32)
    data["TrackWetness"] = np.full(n, 1.0, np.float32)
    return data


@pytest.fixture
def facts(tmp_path) -> SessionFacts:
    conn = db.connect(tmp_path / "test.db")
    ibt = build_ibt(tmp_path / "eng.ibt", _engineer_channels())
    result = ingest.import_file(conn, ibt, tmp_path / "laps")
    return SessionFacts(conn, result.session_id)


# -- Инвариант 2: досье и инструменты дают одни и те же числа -----------------


def test_dossier_and_tool_agree_on_tyre_numbers(facts):
    doss = dossier.build(facts)
    from_dossier = doss["tyres"]["LF"]["temp_spread"]

    from_tool = run_tool(facts, "tyre_detail", {"corner": "LF"})["temp_spread"]
    assert from_tool == from_dossier


def test_dossier_and_tool_agree_on_damper_numbers(facts):
    doss = dossier.build(facts)
    from_dossier = doss["dampers"]["RR"]
    from_tool = run_tool(facts, "damper_detail", {"corner": "RR"})
    # Инструмент и досье читают один кэш фактов — числа обязаны совпасть все.
    for key, value in from_dossier.items():
        assert from_tool[key] == value


def test_temp_spread_sign_matches_synthetic_input(facts):
    # Левый угол: внутренняя кромка (зона R) = 88, внешняя (L) = 80 -> +8.
    detail = facts.tyre_detail("LF")
    assert detail["temp_spread"] == pytest.approx(8.0, abs=0.1)


# -- досье -------------------------------------------------------------------


def test_dossier_renders_all_sections(facts):
    text = dossier.render(dossier.build(facts))
    for header in ("Контекст", "Сетап", "Круги", "Шины", "Амортизаторы", "Баланс", "Заметки"):
        assert header in text
    # Сетап из CarSetup синтетической session info попал в досье.
    assert "Chassis.LeftFront.Camber" in text


def test_context_reads_environment_from_trace(facts):
    ctx = facts.context()
    assert ctx["air_temp_c"] == pytest.approx(22.0, abs=0.1)
    assert ctx["track_temp_c"] == pytest.approx(30.0, abs=0.1)
    assert ctx["clean_laps"] >= 1


# -- инструменты: ошибки возвращаются, не бросаются --------------------------


def test_unknown_tool_returns_error(facts):
    result = run_tool(facts, "does_not_exist", {})
    assert "error" in result


def test_tool_with_bad_args_returns_error(facts):
    result = run_tool(facts, "tyre_detail", {})  # нет corner
    assert "error" in result


def test_trace_tool_downsamples(facts):
    lap_no = facts.lap_list()[0]["lap_no"]
    out = run_tool(facts, "trace", {"lap": lap_no, "channels": ["Speed"], "from_pct": 0.0, "to_pct": 1.0})
    assert len(out["dist_pct"]) <= 50
    assert "min" in out["Speed"] and "max" in out["Speed"]


# -- инструмент community_setup ---------------------------------------------


def test_community_setup_tool_is_registered():
    """Инструмент community_setup есть в реестре TOOLS и в tool_specs()."""
    assert any(t.name == "community_setup" for t in TOOLS)
    specs = {s["name"]: s for s in tool_specs()}
    assert "community_setup" in specs
    # Без обязательных параметров — выбирает всю связку как есть.
    assert specs["community_setup"]["parameters"] == {"type": "object", "properties": {}}


def test_community_setup_tool_returns_empty_list_when_no_setups(facts):
    """Без community_setups в БД инструмент отдаёт пустой список, не ошибку."""
    out = run_tool(facts, "community_setup", {})
    assert out == []


def test_community_setup_tool_returns_setups(facts):
    """С сетапом в БД инструмент отдаёт ранжированный список драйвер+lap_time."""
    import json
    facts._conn.execute(
        "INSERT INTO community_setups"
        " (track_id, car_id, g61_lap_id, driver_name, lap_time, setup_json, conditions)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            facts.track_id, facts.car_id, "lap-1", "Carol", 83.2,
            json.dumps({"Tires.LF.Pressure": {"raw": "140 kPa", "value": 140.0}}),
            json.dumps({"track_temp": 30.0}),
        ),
    )
    facts._conn.commit()
    out = run_tool(facts, "community_setup", {})
    assert isinstance(out, list) and len(out) == 1
    assert out[0]["driver_name"] == "Carol"
    assert out[0]["lap_time"] == pytest.approx(83.2, abs=0.001)
    assert out[0]["setup"]["Tires.LF.Pressure"]["value"] == 140.0


# -- досье: секция community-сетапа -----------------------------------------


def test_dossier_renders_community_setup_section_when_present(facts):
    """Досье включает «Ориентир по сетапу (community)», когда community_setups есть."""
    import json
    facts._conn.execute(
        "INSERT INTO community_setups"
        " (track_id, car_id, g61_lap_id, driver_name, lap_time, setup_json, conditions)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            facts.track_id, facts.car_id, "lap-1", "Carol", 83.2,
            json.dumps({}),
            json.dumps({"track_temp": 30.0, "air_temp": 20.0}),
        ),
    )
    facts._conn.commit()
    text = dossier.render(dossier.build(facts))
    assert "Ориентир по сетапу (community)" in text
    assert "Carol" in text and "83.2" in text


def test_dossier_community_setup_section_absent_when_empty(facts):
    """Без community_setups секция тоже есть, но сообщает, что их нет."""
    text = dossier.render(dossier.build(facts))
    assert "Ориентир по сетапу (community)" in text
    assert "нет community-сетапов" in text


# -- цикл инженера на фейковом провайдере -------------------------------------


def test_engineer_runs_tools_then_answers(facts):
    provider = FakeProvider(script=[
        [TextChunk("Смотрю шины. "), ToolCall("c1", "tyre_detail", {"corner": "LF"})],
        [TextChunk("Внутренняя кромка горячее — убери развала.")],
    ])
    events = list(engineer.run(provider, facts, dossier_text="ДОСЬЕ", question="что с машиной?"))

    said = "".join(e.text for e in events if isinstance(e, engineer.Say))
    invoked = [e for e in events if isinstance(e, engineer.ToolInvoked)]
    done = [e for e in events if isinstance(e, engineer.Done)]

    assert "Смотрю шины" in said and "развал" in said
    assert len(invoked) == 1 and invoked[0].name == "tyre_detail"
    assert "error" not in invoked[0].result  # инструмент отработал, не ошибка
    assert done, "цикл должен завершиться Done"
    # Результат инструмента ушёл обратно модели вторым вызовом.
    assert any(m.role == "tool" for m in provider.seen[1])


def test_continue_thread_flattens_history_and_saves_only_tail(facts):
    """Дозапрос: старая история дошла до модели, а сохранять надо только хвост."""
    history = [
        Message(role="user", text="ДОСЬЕ\n\n---\nвопрос1"),
        Message(role="assistant", text="ответ1"),
    ]
    provider = FakeProvider(script=[[TextChunk("ответ2")]])
    events = list(engineer.continue_thread(provider, facts, history, "вопрос2"))

    # До модели уехала вся история плюс новый вопрос.
    assert [m.text for m in provider.seen[0]] == [
        "ДОСЬЕ\n\n---\nвопрос1", "ответ1", "вопрос2",
    ]
    # `Done.messages` несёт весь список, но новый хвост — только вопрос и ответ.
    done = next(e for e in events if isinstance(e, engineer.Done))
    tail = done.messages[len(history):]
    assert [(m.role, m.text) for m in tail] == [("user", "вопрос2"), ("assistant", "ответ2")]


def test_engineer_stops_at_max_tool_rounds(facts):
    # Провайдер всегда просит инструмент — без потолка цикл был бы бесконечным.
    provider = FakeProvider(script=[
        [ToolCall("c1", "lap_list", {})],
        [ToolCall("c2", "lap_list", {})],
        [ToolCall("c3", "lap_list", {})],
    ])
    events = list(engineer.run(provider, facts, dossier_text="ДОСЬЕ", max_tool_rounds=2))

    truncated = [e for e in events if isinstance(e, engineer.Truncated)]
    assert truncated and truncated[0].rounds == 2
    assert len(provider.seen) == 2  # провайдер вызван ровно потолок раз


# -- конфиг ------------------------------------------------------------------


def test_config_absent_is_none(tmp_path):
    assert config.load(tmp_path / "nope.toml") is None
    assert config.is_configured(tmp_path / "nope.toml") is False


def test_config_parsed(tmp_path):
    path = tmp_path / "ai.toml"
    path.write_text(
        'kind = "anthropic"\nmodel = "claude-sonnet-5"\nmax_tool_rounds = 5\n',
        encoding="utf-8",
    )
    cfg = config.load(path)
    assert cfg.kind == "anthropic" and cfg.model == "claude-sonnet-5"
    assert cfg.max_tool_rounds == 5
    assert config.is_configured(path) is True


def test_config_parsed_ignores_stale_api_key_env(tmp_path):
    """Файл, записанный старой версией (с api_key_env), всё ещё читается."""
    path = tmp_path / "ai.toml"
    path.write_text(
        'kind = "anthropic"\nmodel = "claude-sonnet-5"\n'
        'api_key_env = "ANTHROPIC_API_KEY"\nmax_tool_rounds = 5\n',
        encoding="utf-8",
    )
    cfg = config.load(path)
    assert cfg.kind == "anthropic" and cfg.max_tool_rounds == 5


def test_config_bad_kind_raises(tmp_path):
    path = tmp_path / "ai.toml"
    path.write_text('kind = "grok"\nmodel = "x"\n', encoding="utf-8")
    with pytest.raises(ProviderError, match="kind"):
        config.load(path)
    assert config.is_configured(path) is False


# -- сборка реального провайдера ---------------------------------------------


def test_build_provider_openai_compat(monkeypatch):
    cfg = config.AiConfig(kind="openai_compat", model="local", base_url="http://localhost:11434/v1")
    provider = config.build_provider(cfg)
    assert provider.name == "openai_compat" and provider.model == "local"


def test_build_provider_anthropic_needs_key(fake_keyring):
    cfg = config.AiConfig(kind="anthropic", model="claude-sonnet-5")
    with pytest.raises(ProviderError, match=r"ключ Anthropic"):
        config.build_provider(cfg)


def test_build_provider_anthropic_with_key(fake_keyring):
    config.set_api_key("anthropic", "sk-test")
    cfg = config.AiConfig(kind="anthropic", model="claude-sonnet-5")
    provider = config.build_provider(cfg)
    assert provider.name == "anthropic" and provider.model == "claude-sonnet-5"


def test_build_provider_explicit_key_overrides_stored(fake_keyring):
    config.set_api_key("anthropic", "sk-stored")
    cfg = config.AiConfig(kind="anthropic", model="claude-sonnet-5")
    provider = config.build_provider(cfg, api_key="sk-typed")
    assert provider._client.api_key == "sk-typed"


def test_build_provider_forwards_timeout(fake_keyring):
    config.set_api_key("anthropic", "sk-test")
    cfg = config.AiConfig(kind="anthropic", model="claude-sonnet-5")
    provider = config.build_provider(cfg, timeout=9.0)
    assert provider._client.timeout == 9.0
