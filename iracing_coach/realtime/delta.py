"""Непрерывная дельта к эталонному кругу.

Сколько секунд набрано или потеряно относительно эталона В ЭТОЙ ЖЕ точке
трассы. Ось сравнения — `lap_dist_pct`, та же, что у офлайн-анализа: сравнивать
круги по времени бессмысленно, один и тот же поворот проезжается в разные
моменты.

Модуль знает только про `Frame` и `Reference` — ни про сим, ни про базу, ни про
HTTP. Поэтому и проверяется на голых числах.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .reference import Reference
from .source import Frame

#: Пороги настоящего разворота процента на линии. Простого падения значения
#: мало: откат в боксы (tow, телепорт) тоже роняет lap_dist_pct, но кругом не
#: является — а ложный отсчёт испортил бы дельту до конца стинта.
_WRAP_BEFORE = 0.9
_WRAP_AFTER = 0.1


@dataclass(frozen=True)
class DeltaFrame:
    """То, что уезжает в телеметрийный кадр.

    Числа заполнены только в состоянии `ok`; `ref_lap_s` — всегда, когда эталон
    загружен, потому что подпись «эталон 1:32.1» осмысленна и до первого
    пересечения линии.
    """

    state: str
    delta_s: float | None = None
    predicted_lap_s: float | None = None
    ref_lap_s: float | None = None


class DeltaTracker:
    """Состояние текущего круга: кривая эталона, точка отсчёта, флаг пита."""

    def __init__(self) -> None:
        self._ref: Reference | None = None
        self._t0: float | None = None
        self._pit_this_lap = False
        self._prev_pct: float | None = None
        self._prev_time: float | None = None

    def set_reference(self, reference: Reference | None) -> None:
        """Новый заход в источник: другой эталон и круг с чистого листа."""
        self._ref = reference
        self._t0 = None
        self._pit_this_lap = False
        self._prev_pct = None
        self._prev_time = None

    def update(self, frame: Frame) -> None:
        """Один кадр источника: ловит линию и держит флаг пита.

        Зовётся на КАЖДОМ кадре (60 Гц), в отличие от `snapshot` — линию нельзя
        пропустить через прорежение до 20 Гц.
        """
        pct = float(frame.lap_dist_pct)
        now = float(frame.session_time)

        if (
            self._prev_pct is not None
            and self._prev_time is not None
            and self._prev_pct > _WRAP_BEFORE
            and pct < _WRAP_AFTER
        ):
            self._t0 = _line_time(self._prev_pct, self._prev_time, pct, now)
            self._pit_this_lap = False

        # ПОСЛЕ сброса на линии: выезд с питов часто заканчивается уже за ней,
        # и круг выезда обязан остаться закрытым.
        if frame.on_pit_road:
            self._pit_this_lap = True

        self._prev_pct = pct
        self._prev_time = now

    def snapshot(self) -> DeltaFrame:
        """Числа по последнему увиденному кадру. Приоритет состояний:
        `no_ref` → `warmup` → `pit` → `ok`."""
        ref = self._ref
        if ref is None:
            return DeltaFrame(state="no_ref")
        if self._t0 is None or self._prev_pct is None or self._prev_time is None:
            return DeltaFrame(state="warmup", ref_lap_s=ref.lap_time_s)
        if self._pit_this_lap:
            return DeltaFrame(state="pit", ref_lap_s=ref.lap_time_s)

        elapsed = self._prev_time - self._t0
        delta = elapsed - float(np.interp(self._prev_pct, ref.dist_pct, ref.t))
        return DeltaFrame(
            state="ok",
            delta_s=round(delta, 3),
            predicted_lap_s=round(ref.lap_time_s + delta, 3),
            ref_lap_s=ref.lap_time_s,
        )


def _line_time(prev_pct: float, prev_time: float, pct: float, now: float) -> float:
    """Момент пересечения линии между двумя кадрами.

    Кадр на 60 Гц — это несколько метров пути, а дельта показывается с точностью
    до тысячных (см. `round(delta, 3)` в `snapshot`). Без интерполяции точка
    отсчёта гуляла бы в последнем разряде на каждом круге, и число дёргалось бы
    там, где пилот ехал ровно.
    """
    span = (1.0 - prev_pct) + pct
    if span <= 0:
        return now
    return prev_time + (1.0 - prev_pct) / span * (now - prev_time)
