# OAuth2 Password Limited Migration — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace iRacing's retired legacy password login with the OAuth2 Password Limited grant plus refresh-token rotation, keeping the user password off disk.

**Architecture:** A new bottom-level `webdata/oauth.py` performs the `password_limited` and `refresh_token` grants against `https://oauth.iracing.com/oauth2/token` via `requests`, masking both password and client_secret. `webdata/credentials.py` stores email + client_id (settings.json) and client_secret + refresh_token (keyring); the password is never persisted. `webdata/auth.py` keeps an in-memory access-token cache and refreshes on expiry, persisting each rotated refresh token before use and clearing tokens on `invalid_grant`. `webdata/client.py` shrinks to a bearer-token client builder. The SDK (`iracingdataapi` 1.4.4) does no OAuth of its own — it only carries a pre-obtained `access_token` as a Bearer header — so all grant/refresh logic lives in `oauth.py`/`auth.py`.

**Tech Stack:** Python ≥3.14, `uv`, `requests`, `keyring`, `iracingdataapi>=1.2.4` (installed 1.4.4), FastAPI, Vue 3 (no build), `pytest`.

## Global Constraints

- **Gateway invariant (network- & SDK-free):** `credentials.has_credentials()` and `auth.has_credentials()` must not touch the network nor import `iracingdataapi`. Guarded by `tests/test_webdata_isolation.py`.
- **Lazy SDK import:** `iracingdataapi` is imported only inside a function in `webdata/client.py`, never at module load. `oauth.py` must not import the SDK at all.
- **Superstructure invariant:** core (`ingest.py`, `ibt.py`) never imports `webdata/`.
- **Password never persisted:** the user password is used transiently for the password grant and never written to settings, keyring, logs, or exception strings.
- **Secret log hygiene:** no grant request body (password / client_secret / masked values / refresh_token) may appear in any `WebDataError` message, log line, or uvicorn output.
- **Degrade, never block:** `auth.client()` returns `None` on offline/failed refresh instead of raising; readers keep serving local data.
- **Windows:** `cli.py._use_utf8()` stays; console messages may be Cyrillic.
- **Token facts (iRacing official docs):** token URL `https://oauth.iracing.com/oauth2/token`, `application/x-www-form-urlencoded`; access token lifetime **600 s**, refresh token **7 days, single-use** (every refresh rotates it). Masking algorithm (both password and client_secret): `base64(sha256(secret + identifier.strip().lower()))`, identifier = email for password, client_id for client_secret.

---

### Task 1: Add `iracing_client_id` to settings

**Files:**
- Modify: `iracing_coach/settings.py:38-40`
- Test: `tests/test_settings.py` (append; create if absent)

**Interfaces:**
- Produces: `AppSettings.iracing_client_id: str = ""` (not secret; lives beside `iracing_email`).

- [ ] **Step 1: Write the failing test**

In `tests/test_settings.py`:

```python
from iracing_coach import settings as app_settings


def test_client_id_roundtrips(tmp_path):
    path = tmp_path / "settings.json"
    s = app_settings.load(path)
    s.iracing_email = "me@example.com"
    s.iracing_client_id = "cid-123"
    app_settings.save(s, path)
    assert app_settings.load(path).iracing_client_id == "cid-123"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_settings.py::test_client_id_roundtrips -v`
Expected: FAIL — `AttributeError` / `TypeError` on `iracing_client_id`.

- [ ] **Step 3: Add the field**

In `iracing_coach/settings.py`, inside `AppSettings`, directly after `iracing_email`:

```python
    #: Учётка iRacing онлайн-слоя. Email — не секрет, лежит здесь; пароль
    #: не хранится вовсе (OAuth2), client_secret и refresh_token — в keyring
    #: (webdata/credentials.py). Пусто — вход не выполнен.
    iracing_email: str = ""
    #: OAuth2 client_id приложения iRacing. Не секрет — лежит здесь рядом с email.
    iracing_client_id: str = ""
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_settings.py::test_client_id_roundtrips -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/settings.py tests/test_settings.py
git commit -m "feat(settings): add iracing_client_id for OAuth2 login"
```

---

### Task 2: `oauth.py` — errors, TokenResponse, masking helper

**Files:**
- Create: `iracing_coach/webdata/oauth.py`
- Test: `tests/test_webdata_oauth.py`

**Interfaces:**
- Produces:
  - `class WebDataError(RuntimeError)` — base for all online-layer failures.
  - `class InvalidGrantError(WebDataError)` — refresh/credentials rejected (`invalid_grant`); signals "clear tokens".
  - `@dataclass(frozen=True) class TokenResponse(access_token: str, expires_in: int, refresh_token: str | None, refresh_token_expires_in: int | None = None)`.
  - `def mask(secret: str, identifier: str) -> str` — `base64(sha256(secret + identifier.strip().lower()))`.
  - `TOKEN_URL = "https://oauth.iracing.com/oauth2/token"`.

- [ ] **Step 1: Write the failing test**

In `tests/test_webdata_oauth.py`:

```python
"""OAuth2 grants iRacing: маскировка секретов, форма запроса, разбор ответа."""

from __future__ import annotations

import pytest

from iracing_coach.webdata import oauth


def test_mask_matches_documented_algorithm():
    # base64(sha256(secret + identifier.strip().lower())) — вектор посчитан вручную.
    assert oauth.mask("s3cret", "Me@Example.COM ") == "8oVnuyrcZNqC1R1/Gu7jU9/oiCPicKd04sJEwLEfwAE="
    assert oauth.mask("shh", "ABC-123") == "Z07bYwQ8sCSbz6fIJvqoavQqkyhCLDAPVMb6o0MQZuI="


def test_mask_normalizes_identifier_case_and_whitespace():
    assert oauth.mask("x", "ABC") == oauth.mask("x", "  abc ")


def test_invalid_grant_is_a_webdataerror_subtype():
    assert issubclass(oauth.InvalidGrantError, oauth.WebDataError)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_oauth.py -v`
Expected: FAIL — `ModuleNotFoundError: iracing_coach.webdata.oauth`.

- [ ] **Step 3: Write the module (errors + masking only for now)**

Create `iracing_coach/webdata/oauth.py`:

```python
"""OAuth2 grants для iRacing (`password_limited` + `refresh_token`).

Нижний слой `webdata/`: только `requests`/`hashlib`/`base64`, БЕЗ `iracingdataapi`
(инвариант ленивого SDK). Токены здесь только добываются; носителем access-токена
служит `client.build_client` (SDK шлёт его как `Authorization: Bearer`).

Маскировка секретов повторяет схему iRacing: и password, и client_secret идут не в
открытую, а как `base64(sha256(secret + identifier.strip().lower()))` — для пароля
identifier это email, для client_secret — client_id. Тело запроса (пароль/секрет/
refresh-токен) никогда не попадает в текст ошибки: только код и `error` из ответа.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass

import requests

#: Единая точка выдачи токенов (официальная документация iRacing).
TOKEN_URL = "https://oauth.iracing.com/oauth2/token"

#: Запас до истечения access-токена, чтобы не отдать почти протухший (сек).
_TIMEOUT_S = 10.0


class WebDataError(RuntimeError):
    """iRacing недоступен, учётка неверна или /token/data ответил ошибкой."""


class InvalidGrantError(WebDataError):
    """`invalid_grant`: refresh истёк/отозван или пара логина неверна.

    Отдельный подтип, чтобы `auth` знал, когда стирать токены и слать на вход,
    а когда (сеть) — просто деградировать.
    """


@dataclass(frozen=True)
class TokenResponse:
    """Разобранный ответ /token. `refresh_token` может отсутствовать в ответе."""

    access_token: str
    expires_in: int
    refresh_token: str | None
    refresh_token_expires_in: int | None = None


def mask(secret: str, identifier: str) -> str:
    """`base64(sha256(secret + identifier.strip().lower()))` — как требует iRacing."""
    normalized = identifier.strip().lower()
    digest = hashlib.sha256(f"{secret}{normalized}".encode("utf-8")).digest()
    return base64.b64encode(digest).decode("ascii")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_oauth.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/webdata/oauth.py tests/test_webdata_oauth.py
git commit -m "feat(webdata): oauth masking helper, TokenResponse, error types"
```

---

### Task 3: `oauth.py` — password_grant, refresh_grant, `_post`

**Files:**
- Modify: `iracing_coach/webdata/oauth.py`
- Test: `tests/test_webdata_oauth.py` (append)

**Interfaces:**
- Consumes: `mask`, `TokenResponse`, `WebDataError`, `InvalidGrantError`, `TOKEN_URL` (Task 2).
- Produces:
  - `def password_grant(email: str, password: str, client_id: str, client_secret: str) -> TokenResponse`.
  - `def refresh_grant(refresh_token: str, client_id: str, client_secret: str) -> TokenResponse`.
  - Both POST form-encoded to `TOKEN_URL`; both raise `InvalidGrantError` on `error == "invalid_grant"`, `WebDataError` otherwise (network or non-200), and never leak the request body into the message.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_webdata_oauth.py`:

```python
class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _capture(monkeypatch, response):
    """Подменяет requests.post, возвращая (holder) с пойманными url/data."""
    holder = {}

    def fake_post(url, data=None, timeout=None):
        holder["url"] = url
        holder["data"] = data
        holder["timeout"] = timeout
        return response

    monkeypatch.setattr(oauth.requests, "post", fake_post)
    return holder


def test_password_grant_request_shape(monkeypatch):
    resp = FakeResponse(200, {
        "access_token": "AT", "token_type": "Bearer", "expires_in": 600,
        "refresh_token": "RT", "refresh_token_expires_in": 604800,
    })
    holder = _capture(monkeypatch, resp)

    token = oauth.password_grant("me@example.com", "pw", "cid", "sec")

    assert holder["url"] == oauth.TOKEN_URL
    d = holder["data"]
    assert d["grant_type"] == "password_limited"
    assert d["client_id"] == "cid"
    assert d["username"] == "me@example.com"
    # Пароль и секрет — только в маскированном виде, открытых значений нет.
    assert d["password"] == oauth.mask("pw", "me@example.com")
    assert d["client_secret"] == oauth.mask("sec", "cid")
    assert "pw" not in d.values()
    assert "sec" not in d.values()
    assert token == oauth.TokenResponse("AT", 600, "RT", 604800)


def test_refresh_grant_request_shape(monkeypatch):
    resp = FakeResponse(200, {"access_token": "AT2", "expires_in": 600, "refresh_token": "RT2"})
    holder = _capture(monkeypatch, resp)

    token = oauth.refresh_grant("RT1", "cid", "sec")

    d = holder["data"]
    assert d["grant_type"] == "refresh_token"
    assert d["refresh_token"] == "RT1"
    assert d["client_secret"] == oauth.mask("sec", "cid")
    assert token.access_token == "AT2"
    assert token.refresh_token == "RT2"


def test_invalid_grant_raises_invalidgranterror(monkeypatch):
    _capture(monkeypatch, FakeResponse(400, {"error": "invalid_grant",
                                             "error_description": "bad refresh"}))
    with pytest.raises(oauth.InvalidGrantError):
        oauth.refresh_grant("dead", "cid", "sec")


def test_other_http_error_raises_webdataerror_without_leaking_secrets(monkeypatch):
    _capture(monkeypatch, FakeResponse(500, {"error": "server_error"}))
    with pytest.raises(oauth.WebDataError) as exc:
        oauth.password_grant("me@example.com", "pw", "cid", "stopsecret")
    msg = str(exc.value)
    assert "sopsecret" not in msg and "stopsecret" not in msg
    assert "sopsecret".replace("s", "") not in msg  # никаких фрагментов секрета
    assert oauth.mask("sopsecret", "cid") not in msg
    assert "pw" not in msg


def test_network_error_raises_webdataerror(monkeypatch):
    def boom(url, data=None, timeout=None):
        raise oauth.requests.ConnectionError("down")

    monkeypatch.setattr(oauth.requests, "post", boom)
    with pytest.raises(oauth.WebDataError):
        oauth.refresh_grant("RT", "cid", "sec")


def test_missing_access_token_is_webdataerror(monkeypatch):
    _capture(monkeypatch, FakeResponse(200, {"expires_in": 600}))
    with pytest.raises(oauth.WebDataError):
        oauth.password_grant("me@example.com", "pw", "cid", "sec")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_oauth.py -v`
Expected: FAIL — `AttributeError: module ... has no attribute 'password_grant'`.

- [ ] **Step 3: Add the grants and shared `_post`**

Append to `iracing_coach/webdata/oauth.py`:

```python
def _post(data: dict[str, str]) -> TokenResponse:
    """POST form-encoded к /token, разбор ответа в TokenResponse.

    `invalid_grant` -> `InvalidGrantError`; прочие не-200 и сетевые сбои ->
    `WebDataError`. В текст ошибки уходит только код и поле `error`, но никогда
    само `data` (там маскированные пароль/секрет/refresh-токен)."""
    try:
        r = requests.post(TOKEN_URL, data=data, timeout=_TIMEOUT_S)
    except requests.RequestException as exc:
        # Только тип исключения, без repr(data).
        raise WebDataError(f"сеть iRacing недоступна: {type(exc).__name__}") from None

    if r.status_code != 200:
        error = ""
        try:
            error = str(r.json().get("error", ""))
        except ValueError:
            error = ""
        if error == "invalid_grant":
            raise InvalidGrantError("iRacing отклонил учётку/refresh (invalid_grant)")
        raise WebDataError(f"iRacing /token вернул {r.status_code} ({error or 'без кода'})")

    body = r.json()
    access_token = body.get("access_token")
    if not access_token:
        raise WebDataError("iRacing /token не вернул access_token")
    return TokenResponse(
        access_token=access_token,
        expires_in=int(body.get("expires_in", 0)),
        refresh_token=body.get("refresh_token"),
        refresh_token_expires_in=body.get("refresh_token_expires_in"),
    )


def password_grant(email: str, password: str, client_id: str,
                   client_secret: str) -> TokenResponse:
    """`grant_type=password_limited`. Пароль и секрет уходят маскированными."""
    return _post({
        "grant_type": "password_limited",
        "client_id": client_id,
        "client_secret": mask(client_secret, client_id),
        "username": email.strip(),
        "password": mask(password, email),
        "scope": "iracing.auth",
    })


def refresh_grant(refresh_token: str, client_id: str,
                  client_secret: str) -> TokenResponse:
    """`grant_type=refresh_token`. Refresh одноразовый — ответ несёт новый."""
    return _post({
        "grant_type": "refresh_token",
        "client_id": client_id,
        "client_secret": mask(client_secret, client_id),
        "refresh_token": refresh_token,
    })
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_oauth.py -v`
Expected: PASS (all Task 2 + Task 3 tests).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/webdata/oauth.py tests/test_webdata_oauth.py
git commit -m "feat(webdata): password_limited and refresh_token grants"
```

---

### Task 4: `credentials.py` — OAuth credential model

**Files:**
- Modify (rewrite): `iracing_coach/webdata/credentials.py`
- Test (rewrite): `tests/test_webdata_credentials.py`

**Interfaces:**
- Consumes: `app_settings` (`iracing_email`, `iracing_client_id`), `keyring`.
- Produces:
  - `@dataclass(frozen=True) class OAuthCredentials(email: str, client_id: str, client_secret: str, refresh_token: str)`.
  - `def set_login(email, client_id, client_secret, refresh_token) -> None`.
  - `def set_refresh_token(refresh_token: str) -> None` — rotate stored refresh token only.
  - `def load() -> OAuthCredentials | None` — `None` if any of the four is missing.
  - `def clear_tokens() -> None` — remove refresh_token from keyring (forces re-login), keep email/client_id/client_secret.
  - `def clear() -> None` — remove everything (full logout).
  - `def has_credentials() -> bool` — all four present; no network, no SDK.
- Keyring: service `"iracing-coach"`, usernames `"iracing_client_secret"`, `"iracing_refresh_token"`.

- [ ] **Step 1: Write the failing test**

Replace `tests/test_webdata_credentials.py` with:

```python
"""Учётка OAuth2: email+client_id в settings.json, client_secret+refresh в keyring."""

from __future__ import annotations

import pytest

from iracing_coach import settings as app_settings
from iracing_coach.webdata import credentials


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", path)
    return path


def test_no_credentials_initially(isolated):
    assert credentials.has_credentials() is False
    assert credentials.load() is None


def test_set_login_roundtrip(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    assert credentials.has_credentials() is True
    c = credentials.load()
    assert (c.email, c.client_id, c.client_secret, c.refresh_token) == \
        ("me@example.com", "cid", "sec", "RT")
    # Email и client_id — в настройках; секрет и refresh в них не попали.
    s = app_settings.load()
    assert s.iracing_email == "me@example.com"
    assert s.iracing_client_id == "cid"


def test_password_is_never_stored(isolated):
    # У модели вовсе нет ручки для пароля — фиксируем это как контракт.
    assert not hasattr(credentials, "set_password")


def test_rotate_refresh_token(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT1")
    credentials.set_refresh_token("RT2")
    assert credentials.load().refresh_token == "RT2"
    # Остальное не тронуто.
    assert credentials.load().client_secret == "sec"


def test_missing_any_field_means_no_credentials(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    credentials.clear_tokens()
    assert credentials.has_credentials() is False   # нет refresh
    assert credentials.load() is None
    # client_id/secret/email при этом сохранены (для быстрого повторного входа).
    assert app_settings.load().iracing_client_id == "cid"


def test_clear_removes_everything(isolated):
    credentials.set_login("me@example.com", "cid", "sec", "RT")
    credentials.clear()
    assert credentials.has_credentials() is False
    assert credentials.load() is None
    s = app_settings.load()
    assert s.iracing_email == "" and s.iracing_client_id == ""
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_credentials.py -v`
Expected: FAIL — `AttributeError` on `set_login` / `load` / `OAuthCredentials`.

- [ ] **Step 3: Rewrite the module**

Replace `iracing_coach/webdata/credentials.py` with:

```python
"""Учётка iRacing (OAuth2): часть в settings.json, секреты — в OS credential store.

Пароль пользователя НЕ хранится: он нужен один раз для `password_limited` grant, а
дальше живёт только refresh-токен. Email и client_id — не секреты, лежат в
`data/settings.json`. client_secret и refresh_token — секреты, в `keyring` (тот же
сервис, что и ключ LLM-провайдера, разные username).

`has_credentials` не ходит в сеть и не тянет `iracingdataapi`: на нём стоит guard
HTTP-слоя (Инвариант). `clear_tokens` стирает только refresh — этого достаточно,
чтобы шлюз увёл на вход, не заставляя заново вводить client_id/secret.
"""

from __future__ import annotations

from dataclasses import dataclass

import keyring
from keyring.errors import PasswordDeleteError

from .. import settings as app_settings

_SERVICE = "iracing-coach"
_SECRET_KEY = "iracing_client_secret"
_REFRESH_KEY = "iracing_refresh_token"


@dataclass(frozen=True)
class OAuthCredentials:
    """Полная учётка для refresh-grant. Все четыре поля непустые."""

    email: str
    client_id: str
    client_secret: str
    refresh_token: str


def set_login(email: str, client_id: str, client_secret: str,
              refresh_token: str) -> None:
    """Сохранить учётку после успешного входа. Пароль сюда не передаётся."""
    settings = app_settings.load()
    settings.iracing_email = email
    settings.iracing_client_id = client_id
    app_settings.save(settings)
    keyring.set_password(_SERVICE, _SECRET_KEY, client_secret)
    keyring.set_password(_SERVICE, _REFRESH_KEY, refresh_token)


def set_refresh_token(refresh_token: str) -> None:
    """Обновить только refresh-токен (ротация после каждого refresh-grant)."""
    keyring.set_password(_SERVICE, _REFRESH_KEY, refresh_token)


def load() -> OAuthCredentials | None:
    """Полная учётка или None, если чего-то из четырёх нет."""
    settings = app_settings.load()
    email = settings.iracing_email
    client_id = settings.iracing_client_id
    client_secret = keyring.get_password(_SERVICE, _SECRET_KEY)
    refresh_token = keyring.get_password(_SERVICE, _REFRESH_KEY)
    if not (email and client_id and client_secret and refresh_token):
        return None
    return OAuthCredentials(email, client_id, client_secret, refresh_token)


def clear_tokens() -> None:
    """Стереть только refresh-токен: шлюз уведёт на вход. Молча ок, если его нет."""
    try:
        keyring.delete_password(_SERVICE, _REFRESH_KEY)
    except PasswordDeleteError:
        pass


def clear() -> None:
    """Полный выход: стереть email, client_id и оба секрета. Молча ок при отсутствии."""
    settings = app_settings.load()
    settings.iracing_email = ""
    settings.iracing_client_id = ""
    app_settings.save(settings)
    for key in (_SECRET_KEY, _REFRESH_KEY):
        try:
            keyring.delete_password(_SERVICE, key)
        except PasswordDeleteError:
            pass


def has_credentials() -> bool:
    """Есть ли полная учётка (наличие, не валидность). Без сети и без SDK."""
    return load() is not None
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_credentials.py -v`
Expected: PASS (7 tests).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/webdata/credentials.py tests/test_webdata_credentials.py
git commit -m "feat(webdata): OAuth credential model (email+client_id, keyring secrets)"
```

---

### Task 5: `client.py` — bearer-token client builder

**Files:**
- Modify (rewrite): `iracing_coach/webdata/client.py`
- Test (rewrite): `tests/test_webdata_client.py`

**Interfaces:**
- Consumes: `oauth.WebDataError` (re-exported so existing `client.WebDataError` references keep resolving), lazy `iracingdataapi`.
- Produces:
  - `WebDataError` (name re-exported from `oauth`).
  - `def build_client(access_token: str) -> object` — `irDataClient(access_token=…, use_pydantic=False, silent=True)`, lazy SDK import.
  - `def _ir_data_client()` — kept as the lazy import indirection tests monkeypatch.
- Removes: `authenticate(email, password)`.

- [ ] **Step 1: Write the failing test**

Replace `tests/test_webdata_client.py` with:

```python
"""Обёртка над irDataClient: ленивый импорт, построение по access-токену."""

from __future__ import annotations

from iracing_coach.webdata import client, oauth


def test_webdataerror_is_the_oauth_type():
    # Единый тип ошибки на весь слой; старые ссылки client.WebDataError живы.
    assert client.WebDataError is oauth.WebDataError


def test_build_client_passes_access_token(monkeypatch):
    captured = {}

    class FakeIr:
        def __init__(self, access_token=None, use_pydantic=None, silent=None):
            captured["access_token"] = access_token
            captured["use_pydantic"] = use_pydantic
            captured["silent"] = silent

    monkeypatch.setattr(client, "_ir_data_client", lambda: FakeIr)
    live = client.build_client("AT-123")
    assert isinstance(live, FakeIr)
    assert captured == {"access_token": "AT-123", "use_pydantic": False, "silent": True}


def test_authenticate_is_gone():
    # Легаси-вход по паролю удалён вместе с /auth.
    assert not hasattr(client, "authenticate")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_client.py -v`
Expected: FAIL — `build_client` missing / `authenticate` still present.

- [ ] **Step 3: Rewrite the module**

Replace `iracing_coach/webdata/client.py` with:

```python
"""Тонкая обёртка над `irDataClient` из `iracingdataapi` — носитель access-токена.

`iracingdataapi` импортируется лениво внутри функции: пакет подгружается на первом
живом обращении, а не на импорте приложения — иначе `api.py`, которому нужен лишь
`auth.has_credentials`, тянул бы SDK транзитивно (Инвариант).

Сам SDK 1.4.4 никакого OAuth не делает: он принимает готовый `access_token` и шлёт
его как `Authorization: Bearer`. Всё добывание/обновление токенов — в `oauth.py`.
`WebDataError` определён в `oauth.py` и реэкспортируется здесь ради старых ссылок.
"""

from __future__ import annotations

from .oauth import WebDataError  # реэкспорт: client.WebDataError по-прежнему валиден

__all__ = ["WebDataError", "build_client"]


def _ir_data_client():
    """Класс `irDataClient` — ленивый импорт. Вынесен, чтобы тест подменял его.

    ВНИМАНИЕ исполнителю: сверь конструктор с установленной версией
    `iracingdataapi` — `irDataClient(access_token=..., use_pydantic=False,
    silent=True)`. Имена методов данных не меняются: `get_cars`, `get_tracks`,
    `get_tracks_assets`, `member_info`, `stats_member_career`, `member_profile`,
    `stats_member_recent_races`, `member_chart_data`, `lookup_licenses`.
    """
    from iracingdataapi.client import irDataClient

    return irDataClient


def build_client(access_token: str) -> object:
    """Живой SDK-клиент на готовом access-токене (без сети на этом шаге).

    Токен валидируется лениво: SDK ставит `authenticated=True` сразу, а невалидность
    выясняется первым же обращением к /data (SDK бросит `AccessTokenInvalid`).
    Раннюю проверку делает `auth` пробным `member_info()`.
    """
    ir_data_client = _ir_data_client()
    return ir_data_client(access_token=access_token, use_pydantic=False, silent=True)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_client.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/webdata/client.py tests/test_webdata_client.py
git commit -m "refactor(webdata): client builds from access_token, drop legacy authenticate"
```

---

### Task 6: `auth.py` — token cache, login, refresh-driven `client()`

**Files:**
- Modify (rewrite): `iracing_coach/webdata/auth.py`
- Test (rewrite): `tests/test_webdata_auth.py`

**Interfaces:**
- Consumes: `credentials.load/set_login/set_refresh_token/clear_tokens/clear/has_credentials` (Task 4); `client.build_client` (Task 5); `oauth.password_grant/refresh_grant/WebDataError/InvalidGrantError/TokenResponse` (Tasks 2–3).
- Produces:
  - `def reset() -> None` — drop in-memory cache (client, access token, expiry, custid).
  - `def has_credentials() -> bool` — proxy to `credentials`.
  - `def online() -> bool` — cached live client present (no network).
  - `def client() -> object | None` — cached client if token unexpired; else refresh, persist rotation, rebuild; `None` on offline or after clearing on `invalid_grant`.
  - `def login(email, password, client_id, client_secret) -> None` — password grant, persist, cache; raises `WebDataError`/`InvalidGrantError` and stores nothing on failure.
  - `def logout() -> None` — `credentials.clear()` + `reset()`.
  - `def member_custid() -> int | None`.
  - Module-level `_monotonic = time.monotonic` and `_SKEW_S = 60` (tests monkeypatch `_monotonic`).

- [ ] **Step 1: Write the failing test**

Replace `tests/test_webdata_auth.py` with:

```python
"""Состояние входа процесса: OAuth login, refresh по истечении, сброс на invalid_grant."""

from __future__ import annotations

import pytest

from iracing_coach import settings as app_settings
from iracing_coach.webdata import auth, credentials, oauth
from fakes import FakeIrClient


@pytest.fixture
def isolated(tmp_path, monkeypatch, fake_keyring):
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    # Управляемое «время»: стартуем с 1000, тесты двигают вручную.
    clock = {"t": 1000.0}
    monkeypatch.setattr(auth, "_monotonic", lambda: clock["t"])
    monkeypatch.setattr(auth._client_mod, "build_client", lambda at: FakeIrClient(cust_id=7))
    auth.reset()
    yield clock
    auth.reset()


def test_login_persists_refresh_and_caches(isolated, monkeypatch):
    monkeypatch.setattr(auth._oauth, "password_grant",
                        lambda e, p, ci, cs: oauth.TokenResponse("AT", 600, "RT", 604800))
    auth.login("me@example.com", "pw", "cid", "sec")
    assert credentials.load().refresh_token == "RT"
    assert auth.has_credentials() is True
    assert auth.member_custid() == 7
    # Второй client() — из памяти, без нового grant.
    monkeypatch.setattr(auth._oauth, "refresh_grant",
                        lambda *a: pytest.fail("не должен обновлять свежий токен"))
    assert auth.client() is not None


def test_failed_login_stores_nothing(isolated, monkeypatch):
    def boom(e, p, ci, cs):
        raise oauth.WebDataError("bad login")

    monkeypatch.setattr(auth._oauth, "password_grant", boom)
    with pytest.raises(oauth.WebDataError):
        auth.login("me@example.com", "wrong", "cid", "sec")
    assert credentials.has_credentials() is False


def test_client_refreshes_after_expiry_and_rotates(isolated, monkeypatch):
    credentials.set_login("me@example.com", "cid", "sec", "RT1")
    calls = {"n": 0}

    def refresh(rt, ci, cs):
        calls["n"] += 1
        assert rt == f"RT{calls['n']}"          # шлём текущий refresh
        return oauth.TokenResponse("AT", 600, f"RT{calls['n'] + 1}", 604800)

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)

    assert auth.client() is not None            # первый вызов — refresh #1
    assert credentials.load().refresh_token == "RT2"   # ротация сохранена
    isolated["t"] += 600                        # токен истёк
    assert auth.client() is not None            # refresh #2, шлёт RT2
    assert calls["n"] == 2
    assert credentials.load().refresh_token == "RT3"


def test_client_clears_tokens_on_invalid_grant(isolated, monkeypatch):
    credentials.set_login("me@example.com", "cid", "sec", "RT1")

    def refresh(rt, ci, cs):
        raise oauth.InvalidGrantError("dead refresh")

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)
    assert auth.client() is None
    # Refresh стёрт -> шлюз уведёт на вход; client_id/secret сохранены.
    assert credentials.has_credentials() is False
    assert app_settings.load().iracing_client_id == "cid"


def test_client_degrades_to_none_on_network_error(isolated, monkeypatch):
    credentials.set_login("me@example.com", "cid", "sec", "RT1")

    def refresh(rt, ci, cs):
        raise oauth.WebDataError("network down")

    monkeypatch.setattr(auth._oauth, "refresh_grant", refresh)
    assert auth.client() is None
    # Сеть — не повод стирать учётку.
    assert credentials.has_credentials() is True


def test_client_none_without_credentials(isolated):
    assert auth.client() is None


def test_logout_clears_everything(isolated, monkeypatch):
    monkeypatch.setattr(auth._oauth, "password_grant",
                        lambda e, p, ci, cs: oauth.TokenResponse("AT", 600, "RT", 604800))
    auth.login("me@example.com", "pw", "cid", "sec")
    auth.logout()
    assert auth.has_credentials() is False
    assert auth.online() is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_auth.py -v`
Expected: FAIL — `auth._oauth` / new `login` signature / `_monotonic` missing.

- [ ] **Step 3: Rewrite the module**

Replace `iracing_coach/webdata/auth.py` with:

```python
"""Состояние входа процесса — модульный синглтон с кэшем OAuth-токена.

«Аутентифицирован» для шлюза = в хранилище лежит полная учётка
(`has_credentials`), проверяется без сети. Живой клиент нужен для свежести
онлайн-данных, но не блокирует локальный анализ: `client()` при недоступном
iRacing отдаёт `None`, а не бросает.

Access-токен живёт ~600 с и только в памяти процесса; на диск не пишется никогда.
Refresh-токен одноразовый: каждый refresh-grant возвращает новый, и мы сохраняем
его СРАЗУ, до использования нового access-токена, — иначе обрыв между «старый
использован» и «новый сохранён» рвёт цепочку и требует повторного входа.
`invalid_grant` (refresh истёк/отозван) стирает refresh -> шлюз ведёт на вход;
сетевой сбой — просто `None` (деградируем, учётку не трогаем).
"""

from __future__ import annotations

import time

from . import client as _client_mod
from . import credentials
from . import oauth as _oauth

#: Кэш процесса: живой клиент, access-токен, монотонный дедлайн, cust_id.
_client: object | None = None
_access_token: str | None = None
_expiry: float = 0.0
_custid: int | None = None

#: Источник времени (монотонный) — вынесен, чтобы тест управлял «часами».
_monotonic = time.monotonic
#: Запас до истечения: отдаём токен, если до конца больше этого (сек).
_SKEW_S = 60


def reset() -> None:
    """Сбросить кэш процесса (хранилище не трогает). Для тестов и logout."""
    global _client, _access_token, _expiry, _custid
    _client = None
    _access_token = None
    _expiry = 0.0
    _custid = None


def has_credentials() -> bool:
    """Есть ли сохранённая учётка. Проксирует в `credentials`; на нём guard."""
    return credentials.has_credentials()


def online() -> bool:
    """Есть ли уже установленный живой клиент. НЕ инициирует вход и сеть."""
    return _client is not None


def _extract_custid(live: object) -> int | None:
    try:
        return int(live.member_info().get("cust_id"))
    except Exception:  # noqa: BLE001 — нет cust_id/протухший токен не должны ронять
        return None


def _apply_token(token: _oauth.TokenResponse) -> None:
    global _access_token, _expiry
    _access_token = token.access_token
    _expiry = _monotonic() + token.expires_in - _SKEW_S


def client() -> object | None:
    """Живой клиент: из памяти при живом токене, иначе тихий refresh.

    Нет учётки / сеть легла -> None (не бросает). `invalid_grant` -> стираем
    refresh и None (шлюз уведёт на вход).
    """
    global _client, _custid
    if _client is not None and _monotonic() < _expiry:
        return _client

    creds = credentials.load()
    if creds is None:
        return None
    try:
        token = _oauth.refresh_grant(creds.refresh_token, creds.client_id,
                                     creds.client_secret)
    except _oauth.InvalidGrantError:
        credentials.clear_tokens()
        reset()
        return None
    except _oauth.WebDataError:
        return None  # сеть — деградируем, учётку не трогаем

    # Ротацию сохраняем ДО использования нового access-токена.
    if token.refresh_token:
        credentials.set_refresh_token(token.refresh_token)
    _apply_token(token)
    _client = _client_mod.build_client(_access_token)
    _custid = _extract_custid(_client)
    return _client


def login(email: str, password: str, client_id: str, client_secret: str) -> None:
    """Живая проверка входа (password_limited). Успех — сохранить учётку и кэш.

    Провал бросает `WebDataError`/`InvalidGrantError`, и учётка НЕ сохраняется.
    """
    global _client, _custid
    token = _oauth.password_grant(email, password, client_id, client_secret)
    if not token.refresh_token:
        raise _oauth.WebDataError("iRacing не вернул refresh-токен на входе")
    credentials.set_login(email, client_id, client_secret, token.refresh_token)
    _apply_token(token)
    _client = _client_mod.build_client(_access_token)
    _custid = _extract_custid(_client)


def logout() -> None:
    """Полный выход: стереть учётку и сбросить состояние процесса."""
    credentials.clear()
    reset()


def member_custid() -> int | None:
    """cust_id аутентифицированного пилота. Тихо логинится/обновляется при нужде."""
    if _custid is not None:
        return _custid
    if client() is None:
        return None
    return _custid
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_auth.py -v`
Expected: PASS (7 tests).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/webdata/auth.py tests/test_webdata_auth.py
git commit -m "feat(webdata): OAuth token cache, refresh rotation, invalid_grant clear"
```

---

### Task 7: `api.py` — 4-field login body & handler

**Files:**
- Modify: `iracing_coach/api.py:874-891` (LoginBody, `auth_login`), and `auth_status` at `:913-919` (add `client_id`).
- Test: `tests/test_webdata_api.py` (update the login test; keep others)

**Interfaces:**
- Consumes: `auth.login(email, password, client_id, client_secret)` (Task 6); `client.WebDataError` (Task 5).
- Produces: `POST /api/auth/login` accepting `{email, password, client_id, client_secret}`; 422 if any blank; 401 on `WebDataError`; `{ok:true}` + background sync on success. `GET /api/auth/status` gains `"client_id"`.

- [ ] **Step 1: Write the failing test**

In `tests/test_webdata_api.py`, add/replace the login test (match the file's existing FastAPI `TestClient` + monkeypatch style):

```python
def test_login_forwards_all_four_fields(monkeypatch, client_app):
    # client_app: существующая фикстура с TestClient (см. текущий файл).
    seen = {}

    def fake_login(email, password, client_id, client_secret):
        seen.update(email=email, password=password,
                    client_id=client_id, client_secret=client_secret)

    monkeypatch.setattr("iracing_coach.webdata.auth.login", fake_login)
    monkeypatch.setattr("iracing_coach.api._background_sync", lambda: None)

    r = client_app.post("/api/auth/login", json={
        "email": " me@example.com ", "password": "pw",
        "client_id": " cid ", "client_secret": "sec",
    })
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert seen == {"email": "me@example.com", "password": "pw",
                    "client_id": "cid", "client_secret": "sec"}


def test_login_422_when_field_missing(client_app):
    r = client_app.post("/api/auth/login", json={
        "email": "me@example.com", "password": "pw", "client_id": "", "client_secret": "sec",
    })
    assert r.status_code == 422


def test_login_401_on_webdataerror(monkeypatch, client_app):
    from iracing_coach.webdata import oauth

    def boom(*a, **k):
        raise oauth.WebDataError("bad")

    monkeypatch.setattr("iracing_coach.webdata.auth.login", boom)
    r = client_app.post("/api/auth/login", json={
        "email": "me@example.com", "password": "pw",
        "client_id": "cid", "client_secret": "sec",
    })
    assert r.status_code == 401
```

> If `tests/test_webdata_api.py` has no `client_app` fixture, reuse whatever TestClient fixture the file already defines (check the top of the file) and adapt the three tests to it.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_webdata_api.py -v`
Expected: FAIL — handler ignores `client_id`/`client_secret`; `seen` mismatch.

- [ ] **Step 3: Update `LoginBody`, `auth_login`, and `auth_status`**

In `iracing_coach/api.py`, replace `LoginBody` and `auth_login` (`:874-891`):

```python
class LoginBody(BaseModel):
    email: str
    password: str
    client_id: str
    client_secret: str


@app.post("/api/auth/login")
def auth_login(body: LoginBody, background: BackgroundTasks) -> dict:
    """Живой вход в iRacing (OAuth2). Успех: фоновый sync + {ok:true}; провал: 401."""
    from .webdata import client as webdata_client
    email = body.email.strip()
    client_id = body.client_id.strip()
    if not (email and body.password and client_id and body.client_secret):
        raise HTTPException(422, "нужны email, пароль, client_id и client_secret")
    try:
        webdata_auth.login(email, body.password, client_id, body.client_secret)
    except webdata_client.WebDataError as exc:
        raise HTTPException(401, str(exc)) from exc
    background.add_task(_background_sync)
    return {"ok": True}
```

In `auth_status` (`:913-919`), add `client_id` to the returned dict:

```python
@app.get("/api/auth/status")
def auth_status() -> dict:
    """Состояние входа для фронта: что рисовать (логин / дашборд / офлайн-баннер)."""
    settings = app_settings.load()
    return {
        "authenticated": webdata_auth.has_credentials(),
        "email": settings.iracing_email,
        "client_id": settings.iracing_client_id,
```

> Keep the remaining keys of the `auth_status` dict unchanged (read the current tail past `:919` and preserve it).

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_webdata_api.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/api.py tests/test_webdata_api.py
git commit -m "feat(api): OAuth login accepts client_id/client_secret; status exposes client_id"
```

---

### Task 8: `cli.py` — `cmd_sync` via `auth.client()`

**Files:**
- Modify: `iracing_coach/cli.py:130-161` (remove `_webdata_authenticate`, rewrite `cmd_sync`)
- Test: `tests/test_cli.py` (append sync tests; match existing CLI test style)

**Interfaces:**
- Consumes: `auth.client()` and `auth.has_credentials()` (Task 6); `sync.sync(live, db_path=…)` (unchanged).
- Produces: `cmd_sync` — no password handling; exit 2 (no credentials), exit 1 (offline / refresh failed → `client()` None but credentialed), exit 0 (synced).

- [ ] **Step 1: Write the failing test**

Append to `tests/test_cli.py` (adapt import path/arg-namespace to the file's conventions):

```python
import argparse

from iracing_coach import cli
from iracing_coach.webdata import auth as webdata_auth
from fakes import FakeIrClient


def test_cmd_sync_no_credentials_returns_2(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(webdata_auth, "has_credentials", lambda: False)
    monkeypatch.setattr(webdata_auth, "client", lambda: None)
    rc = cli.cmd_sync(argparse.Namespace(db=str(tmp_path / "x.db")))
    assert rc == 2


def test_cmd_sync_offline_returns_1(monkeypatch, tmp_path):
    monkeypatch.setattr(webdata_auth, "has_credentials", lambda: True)
    monkeypatch.setattr(webdata_auth, "client", lambda: None)
    rc = cli.cmd_sync(argparse.Namespace(db=str(tmp_path / "x.db")))
    assert rc == 1


def test_cmd_sync_ok_returns_0(monkeypatch, tmp_path):
    monkeypatch.setattr(webdata_auth, "has_credentials", lambda: True)
    monkeypatch.setattr(webdata_auth, "client", lambda: FakeIrClient(cust_id=7))
    rc = cli.cmd_sync(argparse.Namespace(db=str(tmp_path / "x.db")))
    assert rc == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_cli.py -k cmd_sync -v`
Expected: FAIL — old `cmd_sync` calls `credentials.get_credentials` / `_webdata_authenticate`.

- [ ] **Step 3: Rewrite `cmd_sync` and delete `_webdata_authenticate`**

In `iracing_coach/cli.py`, delete `_webdata_authenticate` (`:130-133`) and replace `cmd_sync` (`:136-161`) with:

```python
def cmd_sync(args: argparse.Namespace) -> int:
    """Синхронизация онлайн-кэша: каталоги, ассеты, профиль пилота.

    Пишущий путь — мигрирует базу штатно. Вход — через refresh-токен (`auth.client`),
    пароль CLI не касается. Нет учётки → инструкция и код 2; нет сети / refresh не
    прошёл → код 1, кэш не тронут.
    """
    from .webdata import auth as webdata_auth, sync as webdata_sync

    live = webdata_auth.client()
    if live is None:
        if not webdata_auth.has_credentials():
            print("нет учётки iRacing: войди через дашборд", file=sys.stderr)
            return 2
        print("iRacing недоступен — синхронизация пропущена", file=sys.stderr)
        return 1

    result = webdata_sync.sync(live, db_path=args.db)
    print(
        f"машин {result.cars} (связано {result.matched_cars}),"
        f" трасс {result.tracks} (связано {result.matched_tracks}),"
        f" профиль {'да' if result.profile else 'нет'}"
    )
    return 0
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_cli.py -k cmd_sync -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add iracing_coach/cli.py tests/test_cli.py
git commit -m "refactor(cli): sync authenticates via refresh token, no password handling"
```

---

### Task 9: Front-end — 4-field login form & settings client_id

**Files:**
- Modify: `web/index.html:333-380` (form + `data()` + submit body)
- Modify: `web/settings.html` (display `client_id` from status; logout already wired at `:461`)

**Interfaces:**
- Consumes: `POST /api/auth/login` now needs `{email, password, client_id, client_secret}` (Task 7); `GET /api/auth/status` now returns `client_id` (Task 7).
- Produces: login form collecting all four fields + a note on obtaining a Client ID/Secret; settings page shows the stored `client_id`.

- [ ] **Step 1: Add the two inputs to the form**

In `web/index.html`, inside the `<form v-if="!authenticated">` (`:333`), after the existing password input (`:338-339`), add:

```html
      <input v-model="clientId" type="text" placeholder="client ID"
             autocomplete="off" required>
      <input v-model="clientSecret" type="password" placeholder="client secret"
             autocomplete="off" required>
      <p class="hint">Client ID и Secret — из приложения OAuth2 в личном
        кабинете iRacing (Account → OAuth2 Applications).</p>
```

- [ ] **Step 2: Extend `data()` and the submit body**

In `web/index.html` `data()` (`:366`), add the two fields:

```javascript
    data() { return { authenticated: false, email: '', password: '',
                      clientId: '', clientSecret: '', busy: false, error: '' }; },
```

In `submit()` (`:375-377`), send all four:

```javascript
          const r = await fetch('/api/auth/login', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: this.email, password: this.password,
                                   client_id: this.clientId,
                                   client_secret: this.clientSecret }),
          });
```

- [ ] **Step 3: Show client_id on the settings page**

In `web/settings.html`, where the auth status is rendered (near the logout button referenced at `:461` and the `Object.assign(auth, …)` at `:440`), add a read-only line showing `auth.client_id` when authenticated. Match the file's existing markup idiom, e.g.:

```html
      <p v-if="auth.authenticated" class="muted">Client ID: {{ auth.client_id }}</p>
```

- [ ] **Step 4: Verify in the browser**

Start the dev server and confirm the form renders four fields and posts them.

Run: launch `.claude/launch.json` server (uvicorn on port 8712), open `/`.
Expected: login card shows email, password, client ID, client secret, and the hint; submitting posts a 4-field body (verify via network panel). With no real credentials, expect a 401 banner — that is correct.

- [ ] **Step 5: Commit**

```bash
git add web/index.html web/settings.html
git commit -m "feat(web): 4-field OAuth login form and client_id on settings"
```

---

### Task 10: Full-suite & invariants green

**Files:**
- Verify only: `tests/test_webdata_isolation.py`, whole suite.

- [ ] **Step 1: Run the isolation invariants**

Run: `uv run pytest tests/test_webdata_isolation.py -v`
Expected: PASS — importing `api.py` still does not load `iracingdataapi`; core still does not load `webdata/`. (`oauth.py` imports only `requests`, not the SDK, so the invariant holds.)

- [ ] **Step 2: Run the full suite**

Run: `uv run pytest`
Expected: PASS. If any test still references removed symbols (`credentials.get_credentials`, `credentials.set_credentials`, `client.authenticate`, `cli._webdata_authenticate`, old 2-field `LoginBody`), update it to the new API per Tasks 4–8.

- [ ] **Step 3: Grep for stragglers**

Run:

```bash
grep -rn "get_credentials\|set_credentials\|_webdata_authenticate\|client.authenticate\|iracing_password" iracing_coach tests
```

Expected: no matches in non-test code; any test matches already migrated in Steps above.

- [ ] **Step 4: Commit (if Step 2/3 required fixes)**

```bash
git add -A
git commit -m "test: migrate remaining webdata callers to OAuth2 API"
```

---

## Post-plan verification (manual, outside pytest)

These cannot be unit-tested because they exercise the real iRacing OAuth endpoint. Do them once before merging; they guard the two assumptions unit stubs cannot.

1. **Live token round-trip.** With a real Client ID/Secret and account, run the dashboard login once and confirm a successful `password_limited` grant, a stored `refresh_token`, and a working sync. This validates the masking/field contract of `oauth.password_grant` against the live endpoint (a wrong `password`/`client_secret` encoding would 400/401 here while every unit test stays green).
2. **Refresh rotation.** Force `_expiry` to elapse (or wait >~10 min) and confirm `auth.client()` refreshes, the stored refresh token changes, and the next sync still works — i.e. rotation is persisted before use.
3. **invalid_grant path.** Revoke the app/refresh in iRacing account management, then confirm the next `client()` call clears the refresh token and the dashboard falls back to the login page.
4. **`invalid_grant` body shape.** Confirm the real 400 body uses `{"error":"invalid_grant"}` as `_post` expects; adjust the check if iRacing nests it differently.

## Known residual (documented, not fixed here)

Access tokens live ~600 s. `auth.client()` hands out a token with ≥540 s remaining (refresh at `< _SKEW_S`), and a full `sync` is a handful of sequential requests, so it completes inside the window in practice. A `sync` that somehow runs longer than the remaining token life would get `AccessTokenInvalid` from the SDK mid-run (the SDK does not self-refresh). If that ever bites, the follow-up is to wrap the live client so a data-call `AccessTokenInvalid` triggers one transparent refresh+retry via `auth`. Out of scope for this plan.

## Self-review notes

- **Spec coverage:** credential/secret model (Tasks 1,4), token lifecycle incl. rotation + invalid_grant + offline (Tasks 3,6), modules `oauth`/`client`/`credentials`/`auth` (Tasks 2–6), `api` 4-field login (Task 7), `cli` refresh-driven sync (Task 8), front-end (Task 9), import-isolation stays green (Task 10). The two design questions are resolved per docs: `has_credentials()` = presence of all four incl. refresh (Task 4 `test_missing_any_field_means_no_credentials`); `client_secret` in keyring, masked before send (Tasks 3,4). Doc-driven corrections folded in: password **and** client_secret masking (Task 3), mandatory refresh rotation persisted-before-use (Task 6).
- **Types:** `TokenResponse`, `OAuthCredentials`, `mask/password_grant/refresh_grant`, `build_client`, `auth.login/client/logout` signatures are consistent across consuming tasks.
