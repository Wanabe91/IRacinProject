"""Хранение сетапа при импорте и обратное заполнение через reparse."""

from __future__ import annotations

import numpy as np
import pytest

from conftest import build_ibt, synth_session
from iracing_coach import db, ingest
from iracing_coach.traces import read_trace


def _import(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    ibt = build_ibt(tmp_path / "synth.ibt", synth_session())
    result = ingest.import_file(conn, ibt, tmp_path / "laps")
    return conn, ibt, result


def test_import_stores_setup(tmp_path):
    conn, _, result = _import(tmp_path)
    rows = {
        row["path"]: row
        for row in conn.execute(
            "SELECT path, raw, value, unit FROM setups WHERE session_id = ?",
            (result.session_id,),
        )
    }
    conn.close()
    assert "Chassis.LeftFront.Camber" in rows
    assert rows["Chassis.LeftFront.Camber"]["value"] == -3.5
    assert rows["Chassis.LeftFront.Camber"]["unit"] == "deg"


def test_reparse_backfills_setup(tmp_path):
    conn, _, result = _import(tmp_path)
    # Сессия, как будто импортированная до появления сетапа.
    conn.execute("DELETE FROM setups WHERE session_id = ?", (result.session_id,))
    conn.commit()
    assert conn.execute("SELECT COUNT(*) AS n FROM setups").fetchone()["n"] == 0

    results = ingest.reparse(conn, tmp_path / "laps")
    restored = conn.execute("SELECT COUNT(*) AS n FROM setups").fetchone()["n"]
    conn.close()

    assert len(results) == 1 and not results[0].skipped
    assert results[0].setup_params > 0
    assert results[0].traces_rewritten == result.laps_imported
    assert restored > 0


def test_reparse_writes_new_channels_into_traces(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    channels = synth_session()
    total = len(channels["Speed"])
    channels["LFtempM"] = np.full(total, 85.0, dtype=np.float32)
    channels["LFshockVel"] = np.zeros(total, dtype=np.float32)
    ibt = build_ibt(tmp_path / "synth.ibt", channels)
    result = ingest.import_file(conn, ibt, tmp_path / "laps")

    ingest.reparse(conn, tmp_path / "laps")
    trace_path = conn.execute(
        "SELECT trace_path FROM laps WHERE session_id = ? LIMIT 1", (result.session_id,)
    ).fetchone()["trace_path"]
    conn.close()

    trace = read_trace(trace_path)
    assert "LFtempM" in trace
    assert trace["LFtempM"].mean() == pytest.approx(85.0, abs=0.5)


def test_reparse_skips_missing_file(tmp_path):
    conn, _, result = _import(tmp_path)
    conn.execute(
        "UPDATE sessions SET ibt_path = ? WHERE id = ?",
        (str(tmp_path / "gone.ibt"), result.session_id),
    )
    conn.commit()
    results = ingest.reparse(conn, tmp_path / "laps")
    conn.close()
    assert results[0].skipped
    assert "нет на диске" in results[0].reason


def test_reparse_skips_when_file_changed(tmp_path):
    conn, ibt, _ = _import(tmp_path)
    # Тот же путь, другое содержимое: хеш не совпадёт с сохранённым.
    build_ibt(ibt, synth_session(laps=4))
    results = ingest.reparse(conn, tmp_path / "laps")
    conn.close()
    assert results[0].skipped
    assert "изменилось" in results[0].reason
