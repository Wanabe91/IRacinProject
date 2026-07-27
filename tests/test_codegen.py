"""Снапшот `web/api-types.d.ts`: `gen-types` в temp-файл -> diff с закоммиченным.

Этап 2 плана `AGENTS_Plan/web-typesafety-no-nextjs.md`. Любое расхождение
без перегенерации → fail: либо забыли перегенерировать после правки моделей,
либо рендерер стал недетерминированным (порядок моделей/полей гуляет —
тогда это ловится раньше, чем уедет в репозиторий).

Дополнительно проверяет:
- файл существует в репозитории (не удалён случайно);
- содержит «ручной» SSE-блок (EngineerEvent, LiveFrame) — он не выводится
  из pydantic, и его отсутствие значило бы, что codegen его потерял;
- содержит все 45 моделей из `api_models.__all__` по имени.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from iracing_coach import api_models
from iracing_coach.codegen import generate, render_typescript, _collect_models

# Путь к закоммиченному файлу — тот же, что DEFAULT_OUTPUT в codegen.
REPO_DTS = Path(__file__).resolve().parent.parent / "web" / "api-types.d.ts"


def test_api_types_d_ts_is_in_sync_with_models(tmp_path: Path) -> None:
    """Главный снапшот: перегенерация в temp даёт байт-в-байт тот же файл.

    Если падаешь здесь — запусти `uv run python -m iracing_coach.cli gen-types`
    и закоммичь обновлённый `web/api-types.d.ts`. Не правь .d.ts руками:
    это машинный файл, правь модели в `iracing_coach/api_models/`.
    """
    assert REPO_DTS.exists(), (
        f"{REPO_DTS} отсутствует — закоммичен ли сгенерированный файл? "
        "Запусти `uv run python -m iracing_coach.cli gen-types` и закоммичь."
    )

    out = tmp_path / "api-types.d.ts"
    generate(out)

    committed = REPO_DTS.read_text(encoding="utf-8")
    regenerated = out.read_text(encoding="utf-8")
    assert regenerated == committed, (
        "web/api-types.d.ts рассинхронизирован с pydantic-моделями. "
        "Запусти `uv run python -m iracing_coach.cli gen-types` и закоммичь "
        "обновлённый файл. Подсказка: см. diff в failure-выводе."
    )


def test_api_types_d_ts_contains_manual_sse_block() -> None:
    """SSE-кадры (EngineerEvent, LiveFrame) — ручной блок codegen, не pydantic.

    Их отсутствие значило бы, что codegen потерял блок или кто-то его
    случайно выкинул из .d.ts. Эти типы используются фронтом (live.js,
    analysis.js) для типизации EventSource-стримов — без них фронт
    остаётся без типизации SSE.
    """
    text = REPO_DTS.read_text(encoding="utf-8")
    assert "manual: SSE frames" in text, "пропал маркер ручного SSE-блока"
    assert "export type EngineerEvent" in text
    assert "export type LiveFrame" in text


def test_api_types_d_ts_covers_all_models() -> None:
    """Каждая модель из `api_models.__all__` имеет свой interface в .d.ts."""
    text = REPO_DTS.read_text(encoding="utf-8")
    missing = []
    for name in api_models.__all__:
        marker = f"export interface {name} {{"
        if marker not in text:
            missing.append(name)
    assert not missing, f"в .d.ts нет interface-ов для моделей: {missing}"


def test_render_typescript_is_idempotent() -> None:
    """Два вызова `render_typescript` дают строку байт-в-байт.

    Страж детерминизма: если порядок моделей или полей гуляет от запуска к
    запуску, снапшот `test_api_types_d_ts_is_in_sync_with_models` будет
    флапать. Этот тест ловит причину (недетерминизм рендерера) раньше, чем
    следствие (рассинхрон с закоммиченным файлом).
    """
    models = _collect_models()
    first = render_typescript(models)
    second = render_typescript(_collect_models())
    assert first == second