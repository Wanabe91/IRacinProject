"""Инвариант ветки: realtime/ — надстройка над ядром, а pyirsdk подгружается лениво.

Проверяем в ПОДПРОЦЕССЕ (чистый sys.modules), по образцу test_webdata_isolation.py:
в общем прогоне pytest модули могли быть импортированы другим тестом, и это
замаскировало бы нарушение.
"""

from __future__ import annotations

import subprocess
import sys


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)


def test_core_import_does_not_pull_realtime_or_irsdk():
    """Импорт ядра разбора не должен тянуть ни realtime/, ни irsdk."""
    r = _run(
        "import iracing_coach.ingest, iracing_coach.ibt, sys; "
        "rt = [m for m in sys.modules if m.startswith('iracing_coach.realtime')]; "
        "assert not rt, rt; "
        "assert 'irsdk' not in sys.modules; "
        "print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_realtime_import_does_not_load_irsdk():
    """Импорт пакета realtime не должен тянуть irsdk (ленив в source.py)."""
    r = _run(
        "import iracing_coach.realtime, sys; "
        "assert 'irsdk' not in sys.modules; print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_api_import_does_not_load_irsdk():
    """Импорт api.py не должен тянуть irsdk на импорте."""
    r = _run(
        "import iracing_coach.api, sys; "
        "assert 'irsdk' not in sys.modules; print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr
