"""Регрессия на ключевой инвариант: онлайн-слой Garage61 — надстройка,
а не переплетение с ядром телеметрии.

Зеркало ``tests/test_webdata_isolation.py``. Проверяем в ПОДПРОЦЕССЕ (чистый
интерпретатор): в процессе pytest модули уже могли быть импортированы каким-то
другим тестом раньше, и это замаскировало бы нарушение инварианта. Подпроцесс
гарантирует чистый ``sys.modules``.
"""

from __future__ import annotations

import subprocess
import sys


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)


def test_api_import_does_not_load_garage61_sdk():
    """Импорт api.py не должен тянуть garage61api (SDK ленив в garage61/client).

    ``api.py`` импортирует ``garage61.auth`` на верхнем уровне (как
    ``webdata.auth``) — но ``auth`` не тянет SDK, только ``credentials``/``oauth``/
    ``client`` (модуль, без вызова ``_garage61_client``)."""
    r = _run(
        "import iracing_coach.api, sys; "
        "assert 'garage61api' not in sys.modules; print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_ingest_core_import_does_not_pull_garage61_or_sdk():
    """Импорт ядра разбора телеметрии не должен тянуть ни garage61/, ни SDK."""
    r = _run(
        "import iracing_coach.ingest, iracing_coach.ibt, sys; "
        "g61_loaded = [m for m in sys.modules if m.startswith('iracing_coach.garage61')]; "
        "assert not g61_loaded, g61_loaded; "
        "assert 'garage61api' not in sys.modules; "
        "print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_client_module_is_lazy():
    """Импорт garage61.client не должен тянуть SDK — только при ``build_client()``.

    ``client.py`` делает ``from garage61api.client import Garage61Client`` внутри
    функции ``_garage61_client``, а не на верхнем уровне модуля."""
    r = _run(
        "from iracing_coach.garage61 import client; import sys; "
        "assert 'garage61api' not in sys.modules; print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_auth_module_import_does_not_load_sdk():
    """Импорт garage61.auth (как его делает api.py) не должен тянуть SDK.

    Это страховка: если кто-то случайно вынесет импорт SDK на верхний уровень
    auth.py/client.py, api.py начнёт тянуть SDK транзитивно — тест поймает."""
    r = _run(
        "from iracing_coach.garage61 import auth; import sys; "
        "assert 'garage61api' not in sys.modules; print('ok')"
    )
    assert r.returncode == 0, r.stdout + r.stderr
