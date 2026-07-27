"""Шлюз и ручки аутентификации на TestClient (сеть не нужна)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from conftest import build_ibt, synth_session
from iracing_coach import api, db, ingest, settings as app_settings
from iracing_coach.webdata import auth, client as webdata_client, credentials, oauth
from fakes import FakeIrClient

#: Тело логина по умолчанию для тестов, которым не важны конкретные значения.
LOGIN_BODY = {"email": "me@example.com", "password": "pw",
              "client_id": "cid", "client_secret": "sec"}


def _stub_login(monkeypatch, fake_client=None):
    """Подменяет OAuth-обмен (`password_grant`) и SDK-клиент (`build_client`),
    чтобы `auth.login` проходил без сети и без настоящей учётки iRacing."""
    monkeypatch.setattr(auth._oauth, "password_grant",
                         lambda e, p, ci, cs: oauth.TokenResponse("AT", 600, "RT", 604800))
    monkeypatch.setattr(auth._client_mod, "build_client", lambda at: fake_client or FakeIrClient())


@pytest.fixture
def client(tmp_path, monkeypatch, fake_keyring):
    db_path = tmp_path / "iracing.db"
    conn = db.connect(db_path)
    ibt = build_ibt(tmp_path / "synth.ibt", synth_session())
    ingest.import_file(conn, ibt, tmp_path / "laps")
    ingest.analyse(conn)
    conn.close()
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", db_path)
    monkeypatch.setattr(app_settings, "DEFAULT_SETTINGS_PATH", tmp_path / "settings.json")
    auth.reset()
    tc = TestClient(api.app, follow_redirects=False)
    yield tc
    auth.reset()


def test_local_api_open_without_credentials(client):
    """Локальные ручки читают кэш и не требуют учётки iRacing — гейт снят."""
    assert client.get("/api/sessions").status_code == 200


def test_catalog_open_without_credentials_and_empty(client):
    """Каталог без учётки и без синхронизации — 200 и пустой список, не 401."""
    assert client.get("/api/catalog/cars").json() == []
    assert client.get("/api/catalog/tracks").json() == []


def test_profile_api_open_without_credentials(client):
    """Гейт стоит на странице `/profile`, а не на ручке: сводка считается по
    локальной базе, и учётки для неё не нужно."""
    assert client.get("/api/profile").status_code == 200


def test_pages_open_without_credentials(client):
    """Разбор и настройки — без учётки: локальный анализ от неё не зависит."""
    for path in ("/", "/main", "/analysis", "/settings"):
        resp = client.get(path)
        assert resp.status_code == 200, path


def test_site_opens_on_login_and_main_is_separate(client):
    """Сайт открывается входом, развилка — отдельным маршрутом. Обе страницы
    отдают 200, поэтому статуса мало: сверяем, что именно отдано."""
    root = client.get("/").text
    assert 'href="/main"' in root and "Client secret" in root  # форма входа
    main = client.get("/main").text
    assert 'href="/analysis"' in main and 'href="/live"' in main
    # На развилке нет ни входа, ни выхода: единственная кнопка выхода — в
    # настройках, а вход к этому моменту уже позади.
    assert "/api/auth/status" not in main and "/api/auth/logout" not in main


def test_inner_pages_link_home_to_main_not_login(client):
    """Кнопка «назад» ведёт на развилку, а не на вход.

    После переезда входа на `/` любая уцелевшая ссылка `href="/"` выкидывала бы
    пилота на форму входа вместо главной — снаружи это выглядит как разлогин.
    """
    for path in ("/analysis", "/settings", "/live"):
        body = client.get(path).text
        assert 'href="/main"' in body, path
        assert 'href="/"' not in body, path


def test_pages_are_revalidated_by_browser(client):
    """Страницы отдаются с `Cache-Control`, требующим переспроса.

    Без него `FileResponse` шлёт только `last-modified`/`etag`, браузер берёт
    эвристическую свежесть и отдаёт страницу из кэша, не сходив на сервер:
    после правки вёрстки пользователь ещё часами видит старую разметку — со
    ссылками на маршруты, которых уже нет.
    """
    for path in ("/", "/main", "/analysis", "/settings", "/live"):
        assert client.get(path).headers["cache-control"] == "no-cache", path


def test_static_assets_are_cached_but_not_immutable(client):
    """Статика (Vue, шрифты, будущие base.css/app.js) кэшируется сутками.

    `no-cache` сюда не годится: Vue весит 162 КБ, и его полёт на каждый заход
    на страницу бессмысленен. `immutable, max-age=31536000` тоже не годится:
    проект без шага сборки и без версионирования в URL, и `immutable` означало
    бы, что правка `base.css`/`app.js` не доехала бы до пользователя годами.
    Сутки + обязательный переспрос — компромисс, при котором переспрос копеечен
    (304 на If-None-Match от StaticFiles), а правки статики подхватываются за
    сутки без Ctrl+F5.
    """
    cc = client.get("/static/vendor/vue.global.prod.js").headers["cache-control"]
    assert cc == "public, max-age=86400, must-revalidate"
    assert "immutable" not in cc


def test_profile_page_redirects_to_login_without_credentials(client):
    """Профиль — единственная страница за входом, и гейт стоит на сервере:
    ссылку в навигации можно обойти, набрав /profile руками."""
    resp = client.get("/profile")
    assert resp.status_code == 307
    assert resp.headers["location"] == "/?next=/profile"


def test_profile_page_opens_once_authorised(client, monkeypatch):
    """После входа страница отдаётся как обычно, без редиректа."""
    monkeypatch.setattr(api, "_background_sync", lambda: None)
    _authorise(client, monkeypatch)
    assert client.get("/profile").status_code == 200


def test_profile_page_is_never_cached(client, monkeypatch):
    """Обе ветки гейта запрещают кэш. Иначе браузер отдаёт `/profile` из
    эвристической свежести, не спросив сервер, и вышедший пилот продолжает
    видеть страницу — гейт обходится молча."""
    assert client.get("/profile").headers["cache-control"] == "no-store"
    monkeypatch.setattr(api, "_background_sync", lambda: None)
    _authorise(client, monkeypatch)
    assert client.get("/profile").headers["cache-control"] == "no-store"


def test_sync_endpoint_503_when_offline_without_live_client(client, monkeypatch):
    """Онлайн-ручка sync остаётся честно онлайн: без живого клиента — 503."""
    _authorise(client, monkeypatch)
    monkeypatch.setattr(auth, "client", lambda: None)
    resp = client.post("/api/auth/sync")
    assert resp.status_code == 503


def test_open_routes_stay_open(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/auth/status").status_code == 200


def test_login_success_authorises_and_syncs(client, monkeypatch):
    _stub_login(monkeypatch)
    synced = {}
    monkeypatch.setattr(api, "_background_sync", lambda: synced.setdefault("ran", True))
    resp = client.post("/api/auth/login", json=LOGIN_BODY)
    assert resp.status_code == 200 and resp.json()["ok"] is True
    assert credentials.has_credentials() is True
    assert client.get("/api/sessions").status_code == 200  # теперь пускает
    assert synced.get("ran") is True


def test_login_failure_is_401(client, monkeypatch):
    def boom(e, p, ci, cs):
        raise webdata_client.WebDataError("bad login")

    monkeypatch.setattr(auth._oauth, "password_grant", boom)
    resp = client.post("/api/auth/login", json={**LOGIN_BODY, "password": "x"})
    assert resp.status_code == 401
    assert credentials.has_credentials() is False


def test_login_422_when_field_missing(client):
    resp = client.post("/api/auth/login", json={**LOGIN_BODY, "client_id": ""})
    assert resp.status_code == 422


def test_login_forwards_all_four_fields(client, monkeypatch):
    seen = {}

    def fake_login(email, password, client_id, client_secret):
        seen.update(email=email, password=password,
                    client_id=client_id, client_secret=client_secret)

    monkeypatch.setattr("iracing_coach.webdata.auth.login", fake_login)
    monkeypatch.setattr("iracing_coach.api._background_sync", lambda: None)

    resp = client.post("/api/auth/login", json={
        "email": " me@example.com ", "password": "pw",
        "client_id": " cid ", "client_secret": "sec",
    })
    assert resp.status_code == 200 and resp.json() == {"ok": True}
    assert seen == {"email": "me@example.com", "password": "pw",
                    "client_id": "cid", "client_secret": "sec"}


def test_status_reports_state(client, monkeypatch):
    _stub_login(monkeypatch)
    client.post("/api/auth/login", json=LOGIN_BODY)
    body = client.get("/api/auth/status").json()
    assert body["authenticated"] is True
    assert body["email"] == "me@example.com"
    assert body["client_id"] == "cid"


def test_logout_clears(client, monkeypatch):
    _stub_login(monkeypatch)
    client.post("/api/auth/login", json=LOGIN_BODY)
    assert client.post("/api/auth/logout").json()["ok"] is True
    assert credentials.has_credentials() is False


def _authorise(client, monkeypatch):
    _stub_login(monkeypatch)
    client.post("/api/auth/login", json=LOGIN_BODY)


def test_catalog_cars_empty_when_unsynced(client, monkeypatch):
    _stub_login(monkeypatch)
    monkeypatch.setattr(api, "_background_sync", lambda: None)  # Prevent sync on login
    client.post("/api/auth/login", json=LOGIN_BODY)
    resp = client.get("/api/catalog/cars")
    assert resp.status_code == 200 and resp.json() == []


def test_catalog_cars_after_sync(client, monkeypatch):
    _authorise(client, monkeypatch)
    from iracing_coach.webdata import sync
    sync.sync(FakeIrClient(), db_path=db.DEFAULT_DB_PATH)
    cars = client.get("/api/catalog/cars").json()
    assert any(c["name"] == "Mazda MX-5" for c in cars)
    tracks = client.get("/api/catalog/tracks").json()
    assert any(t["name"] == "Okayama" for t in tracks)


def test_lap_detail_carries_track_map_after_sync(client, monkeypatch):
    _authorise(client, monkeypatch)
    from iracing_coach.webdata import sync
    # Привяжем локальную трассу синтетической базы к каталожной вручную для теста.
    conn = db.connect(db.DEFAULT_DB_PATH)
    conn.execute("UPDATE tracks SET ir_name = 'okayama full'")
    conn.commit(); conn.close()
    sync.sync(FakeIrClient(), db_path=db.DEFAULT_DB_PATH)

    lap_id = client.get("/api/sessions").json()[0]["id"]
    laps = client.get(f"/api/sessions/{lap_id}/laps").json()
    detail = client.get(f"/api/laps/{laps[0]['id']}").json()
    assert detail["track_map"] is not None
    assert detail["track_map"]["base"].endswith("/18/")
    assert "turns" in detail["track_map"]["layers"]


def test_manual_sync_endpoint(client, monkeypatch):
    _authorise(client, monkeypatch)
    resp = client.post("/api/auth/sync")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
