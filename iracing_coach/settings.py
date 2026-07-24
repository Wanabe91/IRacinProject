"""Настройки приложения: пути и предпочтения.

Провайдер LLM живёт отдельно, в `ai.toml` (см. `ai/config.py`), — он источник
истины для инженера, и держать его в двух местах значит развести их. Здесь —
всё остальное: где лежит телеметрия и сетапы, мелкие предпочтения дашборда.

Хранится как JSON в `data/settings.json` рядом с базой: это локальное состояние
пользователя, а `data/` уже в .gitignore. Отсутствие файла — не ошибка, а
значения по умолчанию.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

DEFAULT_SETTINGS_PATH = Path("data/settings.json")

#: Значения по умолчанию для путей заполняются на лету из домашней папки —
#: держать здесь абсолютный путь конкретной машины нельзя.
DEFAULT_TELEMETRY_DIR = Path.home() / "Documents" / "iRacing" / "telemetry"


@dataclass
class AppSettings:
    """Настройки приложения. Все поля необязательны и имеют разумный дефолт."""

    telemetry_dir: str = ""
    setups_dir: str = ""
    iracing_install: str = ""
    #: Дашборд: охват идеального круга по умолчанию — вся история или сессия.
    default_ideal_scope: str = "all"
    #: Запускать analyse автоматически после импорта.
    auto_analyse: bool = True
    #: Учётка iRacing онлайн-слоя. Email — не секрет, лежит здесь; пароль
    #: не хранится вовсе (OAuth2), client_secret и refresh_token — в keyring
    #: (webdata/credentials.py). Пусто — вход не выполнен.
    iracing_email: str = ""
    #: OAuth2 client_id приложения iRacing. Не секрет — лежит здесь рядом с email.
    iracing_client_id: str = ""
    #: ISO-время последней успешной синхронизации онлайн-кэша (webdata/sync.py).
    last_sync: str = ""
    #: ISO-время (UTC) истечения текущего refresh-токена iRacing. Пусто, если
    #: iRacing не прислал срок жизни или учётки/входа ещё не было. Регистрация
    #: новых OAuth-приложений заморожена (см. CLAUDE.md/README) — после этого
    #: момента (или на `invalid_grant`) повторный вход невозможен без валидного
    #: приложения, поэтому срок стоит видеть заранее (`cmd_stats`).
    iracing_refresh_expires_at: str = ""
    #: Realtime-стратег: окно усреднения расхода топлива (последние N кругов).
    live_fuel_avg_laps: int = 3
    #: Realtime-стратег: запас топлива в кругах, с которым планируем дойти до конца.
    live_fuel_margin_laps: float = 1.0


def load(path: str | Path | None = None) -> AppSettings:
    """Прочитать настройки. Нет файла или битый — вернуть значения по умолчанию.

    Битый файл не роняет приложение: настройки — вспомогательные, потерять их
    менее болезненно, чем не открыть страницу.
    """
    path = Path(path) if path is not None else DEFAULT_SETTINGS_PATH
    if not path.exists():
        return AppSettings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return AppSettings()
    known = {f.name for f in fields(AppSettings)}
    return AppSettings(**{k: v for k, v in data.items() if k in known})


def save(settings: AppSettings, path: str | Path | None = None) -> None:
    path = Path(path) if path is not None else DEFAULT_SETTINGS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")


def telemetry_dir(settings: AppSettings | None = None) -> Path:
    """Папка телеметрии: из настроек, иначе домашний дефолт iRacing.

    Через неё `import` без аргумента берёт заданную пользователем папку, а не
    только зашитый путь.
    """
    settings = settings or load()
    return Path(settings.telemetry_dir) if settings.telemetry_dir else DEFAULT_TELEMETRY_DIR


def validate_dir(path: str) -> dict:
    """Существует ли папка и сколько в ней .ibt. Для живой проверки пути в UI.

    Только stat и подсчёт по маске — содержимое файлов не читается.
    """
    if not path:
        return {"exists": False, "ibt_count": 0}
    directory = Path(path)
    if not directory.is_dir():
        return {"exists": False, "ibt_count": 0}
    try:
        count = sum(1 for _ in directory.glob("*.ibt"))
    except OSError:
        count = 0
    return {"exists": True, "ibt_count": count}
