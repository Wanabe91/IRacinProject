"""Досье сессии — компактная сводка для первого хода модели.

Досье здесь страховка: архитектура, целиком стоящая на дисциплине вызова
инструментов, не заработает на слабой локальной модели, а именно её сюда однажды
подключат. Поэтому первый ход всегда несёт готовую сводку, а инструменты — для
углубления.

Все числа берутся только из `SessionFacts` (Инвариант 2). `build` отдаёт
структуру для хранения в `ai_threads.dossier` ровно в том виде, что видит модель;
`render` переводит её в текст промпта. Обе функции детерминированы — на этом
держится golden-тест.
"""

from __future__ import annotations

from .facts import SessionFacts


def build(facts: SessionFacts) -> dict:
    """Структура досье. Каждый блок — вызов одного метода фактов."""
    return {
        "context": facts.context(),
        "setup": facts.setup(),
        "laps": facts.lap_summary(),
        "tyres": facts.tyres(),
        "dampers": facts.dampers(),
        "balance": facts.balance(),
        "notes": facts.notes(),
        "past_summaries": facts.past_engineer_summaries(),
        "community_setups": facts.community_setup_references(),
    }


def _render_context(ctx: dict) -> str:
    bits = [
        f"Трасса: {ctx['track']}",
        f"Машина: {ctx['car']}",
        f"Тип сессии: {ctx['session_type']}",
        f"Чистых кругов: {ctx['clean_laps']}",
    ]
    if ctx.get("air_temp_c") is not None:
        bits.append(f"Воздух: {ctx['air_temp_c']} °C")
    if ctx.get("track_temp_c") is not None:
        bits.append(f"Трасса: {ctx['track_temp_c']} °C")
    if ctx.get("track_wetness") is not None:
        bits.append(f"Влажность: {ctx['track_wetness']}")
    return "\n".join(bits)


def _render_setup(setup: list[dict]) -> str:
    if not setup:
        return "Сетап: нет в файле (импортирован до reparse)."
    return "\n".join(f"  {p['path']}: {p['raw']}" for p in setup)


def _render_laps(laps: dict) -> str:
    head = (
        f"Лучший: {laps['best_time']} с, медиана: {laps['median_time']} с,"
        f" разброс: {laps['spread_s']} с"
    )
    rows = [
        f"  круг {lap['lap_no']}: {lap['lap_time']} с"
        f" (с поправкой на топливо {lap['fuel_corrected_time']} с,"
        f" бак {lap['fuel_start_l']} л)"
        for lap in laps["laps"]
    ]
    return head + "\n" + "\n".join(rows)


def _render_corners(grouped: dict[str, dict[str, float]]) -> str:
    if not grouped:
        return "  нет данных (сессия до reparse)"
    lines = []
    for corner in ("LF", "RF", "LR", "RR"):
        metrics = grouped.get(corner)
        if not metrics:
            continue
        body = ", ".join(f"{key}={value}" for key, value in sorted(metrics.items()))
        lines.append(f"  {corner}: {body}")
    return "\n".join(lines)


def _render_balance(balance: dict[str, float]) -> str:
    if not balance:
        return "  нет данных (сессия до reparse)"
    return "\n".join(f"  {key}={value}" for key, value in sorted(balance.items()))


def _render_notes(notes: list[dict]) -> str:
    if not notes:
        return "  нет"
    return "\n".join(f"  поворот {n['turn_no']}: {n['note']}" for n in notes)


def _render_past_summaries(summaries: list[dict]) -> str:
    if not summaries:
        return "  нет предыдущих разборов для этой машины и трассы"
    lines = []
    for s in summaries:
        lines.append(
            f"  Сессия {s['session_id']} ({s['session_type']} {s['started_at']}):\n    {s['summary']}"
        )
    return "\n".join(lines)


def _render_community_setups(setups: list[dict]) -> str:
    """Топ-2 ближайших по условиям community-сетапа.

    Досье идёт в контекст модели, поэтому экономим токены: водитель + время +
    краткая сводка условий. ``distance`` включаем как «близость 0..1» — меньше
    значит ближе к текущей сессии. ``None`` (общих осей условий нет) — пишем
    «условия не сравнить», чтобы модель не делала вид, что ранжирование строгое.
    """
    if not setups:
        return "  нет community-сетапов под эту связку"
    lines = []
    for s in setups[:2]:
        conds = s.get("conditions") or {}
        bits = []
        if conds.get("track_temp") is not None:
            bits.append(f"трасса {conds['track_temp']}°C")
        if conds.get("air_temp") is not None:
            bits.append(f"воздух {conds['air_temp']}°C")
        if conds.get("track_wetness") is not None:
            bits.append(f"влажность {conds['track_wetness']}")
        cond_str = ", ".join(bits) or "условия неизвестны"
        distance = s.get("distance")
        closeness = (
            f"близость {distance:.2f}" if distance is not None else "условия не сравнить"
        )
        lines.append(
            f"  {s['driver_name']}, {s['lap_time']} с ({cond_str}; {closeness})"
        )
    return "\n".join(lines)


def render(dossier: dict) -> str:
    """Досье в текст промпта. Порядок и формат фиксированы."""
    return "\n\n".join([
        "# Досье сессии",
        "## Контекст\n" + _render_context(dossier["context"]),
        "## Сетап\n" + _render_setup(dossier["setup"]),
        "## Круги\n" + _render_laps(dossier["laps"]),
        "## Шины (среднее по чистым кругам)\n" + _render_corners(dossier["tyres"]),
        "## Амортизаторы и клиренс\n" + _render_corners(dossier["dampers"]),
        "## Баланс\n" + _render_balance(dossier["balance"]),
        "## Заметки пилота\n" + _render_notes(dossier["notes"]),
        "## Прошлые разборы (эта трасса и машина)\n" + _render_past_summaries(dossier.get("past_summaries", [])),
        "## Ориентир по сетапу (community)\n" + _render_community_setups(dossier.get("community_setups", [])),
    ])

