"""Состояние входа процесса — модульный синглтон с кэшем OAuth-токена и PKCE-сессий.

«Аутентифицирован» для шлюза = в хранилище лежит полная учётка
(``has_credentials``), проверяется без сети. Живой клиент нужен для свежести
онлайн-данных, но не блокирует локальный анализ: ``client`` при недоступном
Garage61 отдаёт ``None``, а не бросает.

Access-токен живёт недолго и только в памяти процесса; на диск не пишется никогда.
Refresh-токен одноразовый: каждый refresh-grant возвращает новый, и мы сохраняем
его СРАЗУ, до использования нового access-токена — иначе обрыв между «старый
использован» и «новый сохранён» рвёт цепочку и требует повторного входа.
``invalid_grant`` (refresh истёк/отозван) стирает refresh -> шлюз ведёт на вход;
сетевой сбой — просто ``None`` (деградируем, учётку не трогаем).

PKCE-танец: между ``begin_authorize`` (браузер уходит на Garage61) и
``complete_authorize`` (callback с ``code``) лежит короткое окно, и связывает их
``state`` -> ``code_verifier`` в ``_pkce``. TTL 5 минут: дольше держать рискованно
(verifier — половина секрета PKCE, на диск его писать нельзя), короче — не успеть
войти вручную. Кэш ТОЛЬКО в памяти процесса.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from . import client as _client_mod
from . import credentials
from . import oauth as _oauth

#: Кэш процесса: живой клиент, access-токен, монотонный дедлайн.
_client: object | None = None
_access_token: str | None = None
_expiry: float = 0.0

#: PKCE-сессии: ``state`` -> ``(code_verifier, expires_at_monotonic)``.
#: TTL ограничен ``_PKCE_TTL_S``; верификатор — половина секрета, в постоянном
#: хранилище не живёт.
_pkce: dict[str, tuple[str, float]] = {}
_PKCE_TTL_S = 300

#: Запас до истечения: отдаём токен, если до конца больше этого (сек).
_SKEW_S = 60

#: Источник времени (монотонный) — вынесен, чтобы тест управлял «часами».
_monotonic = time.monotonic
#: Источник времени по UTC (для абсолютного срока refresh-токена) — тоже
#: вынесен, чтобы тест мог зафиксировать «сейчас».
_utcnow = lambda: datetime.now(timezone.utc)

#: OAuth scope по умолчанию. Документация Garage61 — SPA, точный список скопов
#: публично не описан; ``base user_info driving_data`` покрывает профиль и круги
#: (``driving_data`` нужен для ``/laps`` и ``/laps/{id}/csv``).
DEFAULT_SCOPE = "base user_info driving_data"

#: redirect_uri по умолчанию, если в настройках пусто (старый файл настроек).
_DEFAULT_REDIRECT_URI = "http://localhost:8712/api/garage61/callback"


def reset() -> None:
    """Сбросить кэш процесса (хранилище не трогает). Для тестов и logout."""
    global _client, _access_token, _expiry
    _client = None
    _access_token = None
    _expiry = 0.0


def has_credentials() -> bool:
    """Есть ли сохранённая учётка. Проксирует в ``credentials``; на нём guard."""
    return credentials.has_credentials()


def online() -> bool:
    """Есть ли уже установленный живой клиент. НЕ инициирует вход и сеть."""
    return _client is not None


def _apply_token(token: _oauth.TokenResponse) -> None:
    global _access_token, _expiry
    _access_token = token.access_token
    _expiry = _monotonic() + token.expires_in - _SKEW_S


def _store_refresh_expiry(token: _oauth.TokenResponse) -> None:
    """Срок жизни refresh-токена в settings, если Garage61 его прислал.

    Garage61 не всегда присылает ``refresh_token_expires_in``; тогда молчим и
    ничего не пишем (не выдумываем значение)."""
    if token.refresh_token_expires_in is None:
        return
    expires_at = _utcnow() + timedelta(seconds=token.refresh_token_expires_in)
    credentials.set_refresh_expiry(expires_at.isoformat())


def _redirect_uri_from_settings() -> str:
    """redirect_uri из настроек (с дефолтом). Вынесено, чтобы тест подменял."""
    from .. import settings as app_settings

    s = app_settings.load()
    return s.garage61_redirect_uri or _DEFAULT_REDIRECT_URI


def _install(token: _oauth.TokenResponse, client_id: str, client_secret: str,
             redirect_uri: str) -> None:
    """Общий хвост exchange/login: сохранить учётку, поставить access, собрать клиент.

    Ротацию сохраняем ДО использования нового access-токена (см. ``webdata/auth``).
    Без refresh-токена вход считать состоявшимся нельзя: следующий истёкший
    access потребует нового танца, а не тихого refresh."""
    global _client
    if not token.refresh_token:
        raise _oauth.Garage61Error("Garage61 не вернул refresh-токен на входе")
    credentials.set_login(client_id, redirect_uri, client_secret, token.refresh_token)
    _store_refresh_expiry(token)
    _apply_token(token)
    _client = _client_mod.build_client(_access_token)


def client() -> object | None:
    """Живой клиент: из памяти при живом токене, иначе тихий refresh.

    Нет учётки / сеть легла -> ``None`` (не бросает). ``invalid_grant`` ->
    стираем refresh и ``None`` (шлюз уведёт на вход).
    """
    global _client
    if _client is not None and _monotonic() < _expiry:
        return _client

    creds = credentials.load()
    if creds is None:
        return None
    try:
        token = _oauth.refresh_grant(creds.refresh_token, creds.client_id,
                                     creds.client_secret, creds.redirect_uri)
    except _oauth.InvalidGrantError:
        credentials.clear_tokens()
        reset()
        return None
    except _oauth.Garage61Error:
        return None  # сеть — деградируем, учётку не трогаем

    # Ротацию сохраняем ДО использования нового access-токена. Срок жизни
    # пишем только вместе с новым refresh-токеном — иначе он относится к
    # токену, которого мы не сохраняли.
    if token.refresh_token:
        credentials.set_refresh_token(token.refresh_token)
        _store_refresh_expiry(token)
    _apply_token(token)
    _client = _client_mod.build_client(_access_token)
    return _client


def login(access_token: str, refresh_token: str, expires_in: int,
          client_id: str, client_secret: str,
          refresh_expires_in: int | None = None) -> None:
    """Установить токены напрямую (после callback / внешнего обмена).

    НЕ делает ``password_grant`` (его у Garage61 нет) и НЕ зовёт сеть: токены уже
    получены. ``client_id``/``client_secret``/``refresh`` сохраняются в хранилище,
    access — в память процесса. ``redirect_uri`` берётся из настроек (он там уже
    лежит — его задаёт пользователь или дефолт), поэтому в сигнатуре его нет.
    """
    token = _oauth.TokenResponse(
        access_token=access_token,
        expires_in=expires_in,
        refresh_token=refresh_token,
        refresh_token_expires_in=refresh_expires_in,
    )
    redirect_uri = _redirect_uri_from_settings()
    _install(token, client_id, client_secret, redirect_uri)


# -- PKCE-танец ---------------------------------------------------------------


def begin_authorize(client_id: str, redirect_uri: str,
                    scope: str = DEFAULT_SCOPE) -> dict:
    """Старт OAuth-танца: сгенерировать verifier/challenge/state, запомнить, отдать URL.

    Возвращает ``{"authorize_url", "state", "expires_in"}``. ``expires_in`` — TTL
    PKCE-сессии: после него ``complete_authorize`` по этому ``state`` уже не
    пройдёт (верификатор считаем скомпрометированным временем).
    """
    verifier = _oauth.new_code_verifier()
    challenge = _oauth.code_challenge(verifier)
    state = _oauth.new_state()
    _pkce[state] = (verifier, _monotonic() + _PKCE_TTL_S)
    url = _oauth.authorize_url(client_id, redirect_uri, scope, state, challenge)
    return {"authorize_url": url, "state": state, "expires_in": _PKCE_TTL_S}


def complete_authorize(code: str, state: str, client_id: str,
                       client_secret: str, redirect_uri: str) -> None:
    """Финиш OAuth-танца: сверить state, обменять code, сохранить учётку.

    Несовпадение state или истёкший TTL -> ``PkceError`` (защита от CSRF/повтора).
    От Garage61 при обмене — ``InvalidGrantError``/``Garage61Error`` как есть."""
    entry = _pkce.pop(state, None)
    if entry is None:
        raise _oauth.PkceError("PKCE-сессия не найдена (state неизвестен)")
    verifier, expires_at = entry
    if _monotonic() > expires_at:
        raise _oauth.PkceError("PKCE-сессия истекла — начни вход заново")
    token = _oauth.exchange_code(code, verifier, client_id, client_secret, redirect_uri)
    _install(token, client_id, client_secret, redirect_uri)


def login_with_code(code: str, code_verifier: str, client_id: str,
                    client_secret: str, redirect_uri: str) -> None:
    """Вход по code+verifier без state-сверки (CLI out-of-band).

    В CLI пилот сам запускает ``begin_authorize`` и вводит code в ту же
    программу, поэтому state-сверка здесь избыточна (используется
    ``complete_authorize``). Этот метод — для случая, когда верификатор вставлен
    вручную (альтернативный CLI-флоу): тогда state не нужен, verifier —
    достаточное доказательство того, что начал вход этот процесс.
    """
    token = _oauth.exchange_code(code, code_verifier, client_id, client_secret, redirect_uri)
    _install(token, client_id, client_secret, redirect_uri)


def logout() -> None:
    """Полный выход: стереть учётку и сбросить состояние процесса."""
    credentials.clear()
    reset()
