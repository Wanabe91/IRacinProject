"""Регрессия на ключевой инвариант ветки: онлайн-слой (`webdata/`) — надстройка,
а не переплетение с ядром телеметрии.

Проверяем в ПОДПРОЦЕССЕ (чистый интерпретатор): в процессе pytest модули уже
могли быть импортированы каким-то другим тестом раньше, и это замаскировало бы
нарушение инварианта. Подпроцесс гарантирует чистый `sys.modules`.
"""

from __future__ import annotations

import subprocess
import sys


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)


def test_api_import_does_not_load_sdk():
    """Импорт api.py не должен тянуть iracingdataapi (SDK ленив в webdata/client)."""
    r = _run(
        "import iracing_coach.api, sys; "
        "assert 'iracingdataapi' not in sys.modules; print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_ingest_core_import_does_not_pull_webdata_or_sdk():
    """Импорт ядра разбора телеметрии не должен тянуть ни webdata/, ни SDK."""
    r = _run(
        "import iracing_coach.ingest, iracing_coach.ibt, sys; "
        "webdata_loaded = [m for m in sys.modules if m.startswith('iracing_coach.webdata')]; "
        "assert not webdata_loaded, webdata_loaded; "
        "assert 'iracingdataapi' not in sys.modules; "
        "print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr
