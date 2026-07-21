"""Превращение метрик в конкретные подсказки.

Правила сравнивают поворот на разбираемом круге с тем же поворотом на эталоне.
Каждая подсказка несёт `time_loss_s` — сколько секунд реально лежит в этом
повороте, и список сортируется по этому числу: сначала то, где взять больше.

Важное ограничение: на поворот выдаётся одна подсказка. Если каждое сработавшее
правило будет нести полную дельту поворота, сумма потерь по списку окажется
кратно больше настоящего отставания, и приоритеты перестанут значить что-либо.
Поэтому дельта поворота — общий бюджет, а правила лишь объясняют её причину.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Дельта в повороте, ниже которой разбирать нечего — это шум пилотажа.
MIN_REPORT_DELTA_S = 0.05

#: Пороги срабатывания причин.
_BRAKE_EARLY_M = 6.0
_APEX_SPEED_KPH = 1.5
_THROTTLE_LATE_M = 6.0
_TRAIL_BRAKE_RATIO = 0.75
_EXTRA_REVERSALS = 2.0
_COASTING_EXCESS = 0.02


@dataclass(frozen=True)
class Finding:
    """Одна подсказка."""

    rule_key: str
    message: str
    time_loss_s: float
    turn_no: int | None = None
    severity: str = "info"


def _severity(time_loss: float) -> str:
    if time_loss >= 0.30:
        return "major"
    if time_loss >= 0.12:
        return "moderate"
    return "minor"


def _causes(lap: dict[str, float], ref: dict[str, float]) -> list[tuple[str, str, float]]:
    """Возможные причины потери в повороте: (ключ, формулировка, значимость)."""
    found: list[tuple[str, str, float]] = []

    brake_lap = lap.get("brake_to_apex_m")
    brake_ref = ref.get("brake_to_apex_m")
    if brake_lap is not None and brake_ref is not None:
        excess = brake_lap - brake_ref
        if excess > _BRAKE_EARLY_M:
            found.append(("brake_too_early", f"тормозишь на {excess:.0f} м раньше", excess / 10))

    apex_lap = lap.get("apex_speed_kph")
    apex_ref = ref.get("apex_speed_kph")
    if apex_lap is not None and apex_ref is not None:
        deficit = apex_ref - apex_lap
        if deficit > _APEX_SPEED_KPH:
            found.append(
                ("apex_speed_low", f"в апексе на {deficit:.1f} км/ч медленнее", deficit / 3)
            )

    throttle_lap = lap.get("apex_to_throttle_m")
    throttle_ref = ref.get("apex_to_throttle_m")
    if throttle_lap is not None and throttle_ref is not None:
        excess = throttle_lap - throttle_ref
        if excess > _THROTTLE_LATE_M:
            found.append(
                ("throttle_late", f"газ открываешь на {excess:.0f} м позже", excess / 10)
            )

    trail_lap = lap.get("trail_brake_index")
    trail_ref = ref.get("trail_brake_index")
    if trail_lap is not None and trail_ref and trail_lap < trail_ref * _TRAIL_BRAKE_RATIO:
        found.append(
            (
                "trail_brake_low",
                f"мало доводки тормоза в поворот ({trail_lap:.0%} против {trail_ref:.0%})",
                (trail_ref - trail_lap) * 3,
            )
        )

    rev_lap = lap.get("steering_reversals", 0.0)
    rev_ref = ref.get("steering_reversals", 0.0)
    if rev_lap - rev_ref > _EXTRA_REVERSALS:
        found.append(
            (
                "steering_busy",
                f"лишние поправки рулём ({rev_lap:.0f} против {rev_ref:.0f})",
                (rev_lap - rev_ref) / 3,
            )
        )

    found.sort(key=lambda item: item[2], reverse=True)
    return found


def analyse_turns(
    per_turn_delta: dict[int, float],
    lap_turn_metrics: dict[int, dict[str, float]],
    ref_turn_metrics: dict[int, dict[str, float]],
) -> list[Finding]:
    """Разобрать потери по поворотам."""
    findings: list[Finding] = []
    for turn_no, delta in per_turn_delta.items():
        if delta < MIN_REPORT_DELTA_S:
            continue
        causes = _causes(lap_turn_metrics.get(turn_no, {}), ref_turn_metrics.get(turn_no, {}))
        if causes:
            explanation = ", ".join(phrase for _, phrase, _ in causes[:2])
            rule_key = causes[0][0]
        else:
            explanation = "причина не разложилась на признаки — смотри графики"
            rule_key = "turn_slower"
        findings.append(
            Finding(
                rule_key=rule_key,
                message=f"Поворот {turn_no}: {explanation}",
                time_loss_s=delta,
                turn_no=turn_no,
                severity=_severity(delta),
            )
        )
    findings.sort(key=lambda f: f.time_loss_s, reverse=True)
    return findings


def analyse_lap(
    lap_metrics: dict[str, float], ref_metrics: dict[str, float]
) -> list[Finding]:
    """Подсказки уровня круга — то, что не привязано к конкретному повороту."""
    findings: list[Finding] = []

    coasting = lap_metrics.get("coasting_pct", 0.0)
    coasting_ref = ref_metrics.get("coasting_pct", 0.0)
    if coasting - coasting_ref > _COASTING_EXCESS:
        findings.append(
            Finding(
                rule_key="coasting_high",
                message=(
                    f"Накат {coasting:.1%} круга против {coasting_ref:.1%} на эталоне: "
                    "машина не разгоняется и не замедляется — это время теряется целиком"
                ),
                time_loss_s=0.0,
                severity="moderate",
            )
        )

    reversals = lap_metrics.get("steering_reversals", 0.0)
    reversals_ref = ref_metrics.get("steering_reversals", 0.0)
    if reversals > reversals_ref * 1.3 and reversals - reversals_ref > 5:
        findings.append(
            Finding(
                rule_key="steering_busy_lap",
                message=(
                    f"Поправок рулём за круг {reversals:.0f} против {reversals_ref:.0f}: "
                    "машину приходится ловить чаще обычного"
                ),
                time_loss_s=0.0,
                severity="minor",
            )
        )
    return findings
