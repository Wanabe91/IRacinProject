"""Детекторы событий: эджевые предикаты на переходах состояния.

Триггер LLM/озвучки — по событиям, не по расписанию (бережёт токены, не
тарахтит). Каждый детектор превращает уровневое условие в эджевое: хранит, о чём
уже сообщал, и молчит, пока условие не сбросится и не возникнет заново. Снимок
чисел кладётся в событие — из него собирается и подсказка, и лог для обучения.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import strategy
from .source import SURFACE_NOT_IN_WORLD, SURFACE_OFF_TRACK, phase_of
from .state import StintState


@dataclass(frozen=True)
class Event:
    name: str
    snapshot: dict


def _snapshot(state: StintState) -> dict:
    snap = state.snapshot()
    snap["fuel_per_lap"] = strategy.fuel_per_lap(state)
    snap["laps_of_fuel"] = strategy.laps_of_fuel(state)
    snap["laps_remaining"] = strategy.laps_remaining(state)
    snap["pace_delta"] = strategy.pace_delta(state)
    return snap


class Detectors:
    """Набор эджевых детекторов с общим анти-дребезгом состояния."""

    def __init__(self, margin_laps: float = 1.0) -> None:
        self.margin_laps = margin_laps
        self._last_lap_completed: int | None = None
        self._fuel_marginal_reported = False
        self._last_phase: str | None = None
        self._off_track_reported = False

    def poll(self, state: StintState) -> list[Event]:
        events: list[Event] = []

        # Круг закрыт. Первый poll — только опорная точка (как первый кадр в
        # StintState): baseline устанавливается, событие не выдаётся. Срабатывает
        # лишь на реально наблюдённом инкременте — без ложного события при
        # подключении к сессии, уже идущей (lap_completed уже > 0 на входе).
        if self._last_lap_completed is None:
            self._last_lap_completed = state.lap_completed
        elif state.lap_completed > self._last_lap_completed:
            self._last_lap_completed = state.lap_completed
            events.append(Event("lap_completed", _snapshot(state)))

        # Топливо впритык: хватает не больше, чем на оставшиеся круги + запас.
        of_fuel = strategy.laps_of_fuel(state)
        remaining = strategy.laps_remaining(state)
        if of_fuel is not None and remaining is not None:
            marginal = of_fuel < remaining + self.margin_laps
            if marginal and not self._fuel_marginal_reported:
                self._fuel_marginal_reported = True
                events.append(Event("fuel_marginal", _snapshot(state)))
            elif not marginal:
                self._fuel_marginal_reported = False  # условие ушло — можно снова

        # Смена фазы (флаг).
        phase = phase_of(state.session_flags)
        if self._last_phase is None:
            self._last_phase = phase
        elif phase != self._last_phase:
            self._last_phase = phase
            events.append(Event("flag_change", {**_snapshot(state), "phase": phase}))

        # Сход с трассы. Именно `OFF_TRACK`, а не «всё, что не трасса»: боксы и
        # подъезд к ним — тоже не трасса, и по прежнему условию инженер кричал
        # «вылетел» на каждом заезде в боксы. Хуже того, детектор эджевый: после
        # ложного срабатывания он защёлкивается, и настоящий вылет уже молчит.
        off = state.track_surface in (SURFACE_OFF_TRACK, SURFACE_NOT_IN_WORLD)
        if off and not self._off_track_reported:
            self._off_track_reported = True
            events.append(Event("off_track", _snapshot(state)))
        elif not off:
            self._off_track_reported = False

        return events
