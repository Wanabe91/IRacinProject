"""Чтение ai.toml и выбор провайдера.

Разбирается через `tomllib` из стандартной библиотеки — новой зависимости не
появляется. Ключ никогда не лежит в файле: в файле только имя переменной
окружения, из которой он читается. Отсутствие ai.toml — не ошибка: инженер
просто не подключён, а весь остальной дашборд работает как раньше (Инвариант 1).
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .provider import LlmProvider, ProviderError

#: ai.toml в корне проекта, рядом с ai.example.toml.
DEFAULT_CONFIG_PATH = Path("ai.toml")

_VALID_KINDS = ("anthropic", "openai_compat")


@dataclass(frozen=True)
class AiConfig:
    kind: str
    model: str
    api_key_env: str = ""
    base_url: str = ""
    max_tool_rounds: int = 8


def load(path: str | Path | None = None) -> AiConfig | None:
    """Прочитать ai.toml. None — файла нет (инженер не подключён).

    Кривой файл — это `ProviderError`, а не None: настроить пытались, но
    ошиблись, и молчать об этом нельзя.
    """
    path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if not path.exists():
        return None

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    kind = data.get("kind")
    if kind not in _VALID_KINDS:
        raise ProviderError(
            f"kind в {path} должен быть одним из {_VALID_KINDS}, а не {kind!r}"
        )
    model = data.get("model")
    if not model:
        raise ProviderError(f"в {path} не задан model")

    return AiConfig(
        kind=kind,
        model=str(model),
        api_key_env=str(data.get("api_key_env", "")),
        base_url=str(data.get("base_url", "")),
        max_tool_rounds=int(data.get("max_tool_rounds", 8)),
    )


def is_configured(path: str | Path | None = None) -> bool:
    """Настроен ли провайдер. Кривой ai.toml считается «не настроен»."""
    try:
        return load(path) is not None
    except ProviderError:
        return False


def _toml_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def write(config: AiConfig, path: str | Path | None = None) -> None:
    """Записать ai.toml из конфига. Ключ не сохраняется — только имя env-переменной.

    Сериализатор ручной и намеренно узкий: у конфига плоский набор из пяти
    ключей, тянуть внешний TOML-писатель ради него — лишняя зависимость.
    """
    lines = [
        "# Сгенерировано страницей настроек. Ключ здесь не хранится —",
        "# только имя переменной окружения, из которой он читается.",
        f'kind = "{_toml_escape(config.kind)}"',
        f'model = "{_toml_escape(config.model)}"',
        f'api_key_env = "{_toml_escape(config.api_key_env)}"',
    ]
    if config.base_url:
        lines.append(f'base_url = "{_toml_escape(config.base_url)}"')
    lines.append(f"max_tool_rounds = {int(config.max_tool_rounds)}")

    path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def api_key(config: AiConfig) -> str | None:
    """Ключ из переменной окружения, названной в конфиге. None — не задан."""
    if not config.api_key_env:
        return None
    return os.environ.get(config.api_key_env) or None


def build_provider(config: AiConfig) -> LlmProvider:
    """Собрать провайдер по конфигу.

    `backends` импортируется лениво: без реального запроса к инженеру SDK не
    нужны, а `api.py` не должен тянуть их транзитивно (Инвариант надстроечности).
    """
    if config.kind == "anthropic":
        from .backends import AnthropicProvider
        key = api_key(config)
        if not key:
            env = config.api_key_env or "(имя переменной не задано в ai.toml)"
            raise ProviderError(
                f"ключ Anthropic не найден: задай переменную окружения {env}"
            )
        return AnthropicProvider(model=config.model, api_key=key)
    if config.kind == "openai_compat":
        from .backends import OpenAICompatProvider
        return OpenAICompatProvider(
            model=config.model, api_key=api_key(config), base_url=config.base_url or None
        )
    raise ProviderError(f"неизвестный провайдер {config.kind!r}")
