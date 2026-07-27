"""Pydantic Response-модели ручек метрик и трассировок (`iracing_coach.api`).

Подэтап 1A плана `AGENTS_Plan/web-typesafety-no-nextjs.md`. Модели описывают
фактическую JSON-форму dict-ответов четырёх ручек и обязаны её сохранять: поля
идут 1:1 с тем, что FastAPI отдаёт сейчас, без `alias`/`alias_generator` и без
переименований — иначе оркестратор не сможет просто поставить `response_model=`.

`Reference` из списка вложенных моделей плана здесь не появился: ни одна из
четырёх ручек не вкладывает эталон в отдельный объект — `lap_detail` и `compare`
несут его плоскими полями (`reference_lap_id`, `reference_time`,
`reference_duration`). Заворачивать их в подобъект значило бы поменять JSON-форму,
что нарушает главный инвариант этапа.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class Finding(BaseModel):
    """Одна подсказка по кругу — строка `findings` LEFT JOIN `turns` в `lap_detail`."""

    rule_key: str
    severity: str
    time_loss_s: float
    message: str
    turn_no: int | None = None


class TrackMap(BaseModel):
    """Карта трассы из каталога (`lap_detail.track_map`)."""

    base: str
    layers: dict[str, Any]


class LapDetailResponse(BaseModel):
    """`GET /api/laps/{lap_id}` — детализация круга с метриками и подсказками."""

    lap: dict[str, Any]
    metrics: dict[str, float | None]
    findings: list[Finding]
    reference_lap_id: int | None = None
    track_map: TrackMap | None = None


class LapTraceResponse(BaseModel):
    """`GET /api/laps/{lap_id}/trace` — трассировка круга, приведённая к сетке."""

    dist_pct: list[float]
    t: list[float]
    channels: dict[str, list[float]]


class TurnDelta(BaseModel):
    """Отставание круга на счёту одного поворота (`compare.per_turn`)."""

    turn_no: int
    delta_s: float


class CompareResponse(BaseModel):
    """`GET /api/compare` — дельта круга к эталону: кривая и разложение по поворотам."""

    lap_id: int
    reference_lap_id: int
    lap_time: float
    reference_time: float
    lap_duration: float
    reference_duration: float
    total_delta: float
    dist_pct: list[float]
    delta: list[float]
    per_turn: list[TurnDelta]


class IdealSegment(BaseModel):
    """Лучший участок идеального круга (`lap_ideal.segments`).

    Это JSON-форма ответа, а не `IdealSegment` из `metrics/delta.py`: наружу
    уходят `start_pct` (доля круга) и `source_lap_id` (id в БД), а не внутренние
    `start_idx`/`source`.
    """

    turn_no: int | None = None
    start_pct: float
    duration_s: float
    source_lap_id: int


class IdealLapResponse(BaseModel):
    """`GET /api/laps/{lap_id}/ideal` — идеальный круг из лучших участков чистых."""

    scope: str
    lap_count: int
    ideal_time: float
    best_real_duration: float
    best_real_lap_id: int
    gain_available: float
    segments: list[IdealSegment]
