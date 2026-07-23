"""Чтение ai.toml и выбор провайдера.

Разбирается через `tomllib` из стандартной библиотеки — новой зависимости под
это не появляется. Ключ никогда не лежит в ai.toml: он в OS credential store
(Windows Credential Manager через `keyring`), адресуется парой
(service="iracing-coach", username=kind) — см. `set_api_key`/`get_api_key`.
Отсутствие ai.toml — не ошибка: инженер просто не подключён, а весь остальной
дашборд работает как раньше (Инвариант 1).
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

import keyring
from keyring.errors import PasswordDeleteError

from .provider import LlmProvider, ProviderError

#: ai.toml в корне проекта, рядом с ai.example.toml.
DEFAULT_CONFIG_PATH = Path("ai.toml")

_VALID_KINDS = ("anthropic", "openai_compat")

#: Адрес ключа в OS credential store: (service, username=kind).
_SERVICE = "iracing-coach"


def set_api_key(kind: str, key: str) -> None:
    """Сохранить ключ провайдера в OS credential store."""
    keyring.set_password(_SERVICE, kind, key)


def get_api_key(kind: str) -> str | None:
    """Ключ провайдера из OS credential store. None — не сохранён."""
    return keyring.get_password(_SERVICE, kind)


def delete_api_key(kind: str) -> None:
    """Стереть сохранённый ключ провайдера. Молча ок, если его и не было."""
    try:
        keyring.delete_password(_SERVICE, kind)
    except PasswordDeleteError:
        pass


@dataclass(frozen=True)
class AiConfig:
    kind: str
    model: str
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
    """Записать ai.toml из конфига. Ключ здесь не хранится — он в OS credential
    store (см. `set_api_key`); в файле только kind/model/base_url/max_tool_rounds.

    Сериализатор ручной и намеренно узкий: у конфига плоский набор из четырёх
    ключей, тянуть внешний TOML-писатель ради него — лишняя зависимость.
    """
    lines = [
        "# Сгенерировано страницей настроек. Ключ здесь не хранится —",
        "# он в OS credential store, введён и сохранён через настройки.",
        f'kind = "{_toml_escape(config.kind)}"',
        f'model = "{_toml_escape(config.model)}"',
    ]
    if config.base_url:
        lines.append(f'base_url = "{_toml_escape(config.base_url)}"')
    lines.append(f"max_tool_rounds = {int(config.max_tool_rounds)}")

    path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_provider(config: AiConfig, *, api_key: str | None = None,
                    timeout: float | None = None) -> LlmProvider:
    """Собрать провайдер по конфигу.

    `api_key` в явном виде — для проверки ещё не сохранённого ключа (кнопка
    Test в настройках, см. api.py); по умолчанию берётся сохранённый в OS
    credential store. `timeout` — только для живой проверки: битый эндпоинт не
    должен висеть на дефолтном (многоминутном) таймауте SDK. `backends`
    импортируется лениво: без реального запроса к инженеру SDK не нужны, а
    `api.py` не должен тянуть их транзитивно (Инвариант надстроечности).
    """
    key = api_key if api_key is not None else get_api_key(config.kind)
    if config.kind == "anthropic":
        from .backends import AnthropicProvider
        if not key:
            raise ProviderError("ключ Anthropic не найден: введи его в настройках")
        return AnthropicProvider(model=config.model, api_key=key, timeout=timeout)
    if config.kind == "openai_compat":
        from .backends import OpenAICompatProvider
        return OpenAICompatProvider(model=config.model, api_key=key,
                                     base_url=config.base_url or None, timeout=timeout)
    raise ProviderError(f"неизвестный провайдер {config.kind!r}")
