# Интеграция Garage61: внешние эталоны, статистика и сетапы

> Второй онлайн-источник рядом с `webdata/` (iRacing `/data`). Главная ценность —
> внешние эталоны: сегодня коуч сравнивает круг только с *собственным* лучшим,
> Garage61 даёт телеметрии кругов тиммейтов/друзей под сопоставимыми условиями, и коуч
> становится полезным с первого дня, а не после того, как пилот побил свой рекорд.

## Состояние реализации (все 5 этапов выполнены, ветка `New-web-and_garage_api`)

**Сводка проверок:** `uv run pytest` → 573 passed, 8 skipped; `uv run pyright web/app` → 0 errors.

| Этап | Статус | Что доставлено |
|---|---|---|
| 1. Онлайн-слой: вход и изоляция | ✅ выполнен | Пакет `garage61/` (oauth+PKCE, client, credentials, auth), 4 ручки `/api/garage61/*`, CLI `garage61 login\|status`, изоляционный тест. |
| 2. Мост ID, CSV, хранение эталонов | ✅ выполнен | Миграция v7 (`community_laps`/`garage61_profile`/`community_setups` + `refs.lap_time/duration_s`), `ids.py` (бандл ids.json + name-match), `csv.py` (ресемплинг), `references.fetch_top_n`, CLI `garage61 sync-refs`. |
| 3. Community-эталон в анализе | ✅ выполнен | `ingest.analyse` пишет оба refs; `compare?reference=best\|community\|<int>`; `lap_ideal?include_community=`; `lap_detail.reference_kind`; R6 (чтение эталона из refs). |
| 4. Фронт `/analysis` + `/settings` | ✅ выполнен | Selector эталона (Local best / Community) с перерисовкой delta; метка `G61` в ideal-таблице; плашка недоступности; блок Garage61 в настройках (вход/выход/статус). |
| 5. Статистика пилота + сетапы | ✅ выполнен | `statistics.fetch_profile` + `garage61_profile`; `setups.fetch_setups` + `community_setups`; фасад `sync_all` + CLI `garage61 sync-all`; секция `garage61` в `/api/profile`; инструмент инженера `community_setup` с ранжированием по близости условий; раздел досье. |

**Ключевые отклонения от плана (зафиксированы как решения):**

- **`garage61/credentials.py`**: добавлен `set_app_credentials(client_id, redirect_uri, client_secret)` — без него невозможен первичный вход (нужен секрет до обмена code, refresh-токена ещё нет). `clear()` НЕ стирает `redirect_uri` (это конфиг приложения, не часть учётки пилота).
- **`garage61/oauth.py`**: базовый класс исключения назван `Garage61Error` (не реюз `WebDataError`), добавлен `PkceError` для сбоев state/TTL. `InvalidGrantError` сохранён.
- **SDK `garage61api`**: конструктор `Garage61Client(token=...)` (не `access_token=`); параметры `laps()` — `telemetry_required`/`include_unclean`/`setup_required` (SDK-имена, маппятся в HTTP `seeTelemetry`/`unclean`/`seeSetup`). SDK не делает OAuth сам; `oauth.exchange_code`/`refresh_grant` написаны по стандарту RFC 7636 + RFC 6749, маскировки секрета НЕТ (standard OAuth).
- **`ids.json`** (415 трасс + 172 машины) скопирован из установленного `garage61api` в `iracing_coach/garage61/ids.json` как бандл (аналог `webdata/catalog_seed.json`).
- **`scope` OAuth** default `base user_info driving_data`: публичного списка скопов нет (страница Garage61 — SPA); `driving_data` нужен для `/laps` и `/laps/{id}/csv`. Настраиваемо в `begin_authorize(..., scope=)`.
- **Community ref-overlay скорости**: на графике `/analysis` НЕ рисуется для community (reference_lap_id NULL, trace-ручки для community_laps нет); разница видна по delta-кривой.
- **Риски R3 (точный формат `lap_csv`/`laps.setup`)**: не сняты полностью без живого запроса к API. `csv.py` парсит алиасы толерантно; `setups._setup_from_lap` поддерживает 3 формы (list / dict-by-path / dict-value-only). При расхождении с реальным ответом — парсер вернёт `{}`, не роняя sync; уточнить поля по реальному ответу.
- **CLI `login`** требует `--client-id`/`--client-secret` при первичном входе (web-настройки приложения Garage61 — на Этапе 4 только статус/вход-выход, без формы конфигурации приложения).

**Нерешённые риски (смягчены мягкой деградацией, не блокируют):**

- R3 — точные колонки/единицы `lap_csv` и структура `setup` в ответе `/laps` Garage61 публично не зафиксированы. Толерантный парсинг; уточнить по реальному ответу при первом живом sync.
- R4 — Pro-план для `lap_csv`/`seeTelemetry`/`seeSetup`: при отсутствии Pro `fetch_top_n`/`fetch_setups` возвращают `0`, фича молчит.

## Описание задачи

Подключить [Garage61 API](https://garage61.net/developer) (обёртка
[`garage61api`](https://github.com/KuzmaLesnoy/garage61api)) как второй
онлайн-источник и переиспользовать его данные для:

1. **Внешних эталонных кругов** — лучший круг тиммейта/друга под условия,
   телеметрия (CSV) приводится к той же сетке из 1000 точек по `dist_pct`, что и
   локальные круги, и кладётся рядом с локальным эталоном (`refs.kind`).
2. **Статистики пилота** — `me/statistics` как JSON-снимок (рядом с iRacing-профилем).
3. **Сетапов быстрых кругов** — чужие сетапы под ту же связку трасса+машина,
   доступные AI-инженеру как ориентир.

**Согласованные решения (проектная сессия):**

- **Объём:** эталоны + статистика пилота + сетапы. Командная статистика
  (`teams`) исключена — отдельная UI-поверхность без влияния на коучинг круга.
- **Модель эталона:** сосуществование. `refs.kind='best'` (локальный) и
  `refs.kind='community'` (Garage61) лежат рядом; в UI `/analysis` — выбор
  эталона; по умолчанию сравнение против community, если оно есть (оно быстрее и
  полезнее для обучения).
- **OAuth:** полный authorization-code с PKCE и localhost callback
  (`http://localhost:8712/api/garage61/callback`). Это не iRacing-овский
  password-grant — см. отличия ниже.
- **Подбор эталона:** несколько кругов (топ-N) под приблизительные условия →
  `ideal_lap` собирает лучший сектор из расширенной выборки (локальные чистые +
  community). Одиночный `refs.kind='community'` = самый быстрый community-круг
  (бенчмарк для `compare`/`findings`).
- **Источник кругов — только чужие:** `drivers=['following']` (БЕЗ `'me'`) +
  опционально `teams`/`extra_drivers`. Мои круги на Garage61 дублируют локальный
  `best` и не несут ценности; если faster-than-me нет среди following/тимейтов —
  фика молча спит. Источник: и для телеметрий, и для сетапов.
- **Сетапы — топ-N с условиями + выбор инженером:** храним топ-N community-сетапов
  под связку, каждый со своим `conditions` (температура/погода/топливо круга-
  источочника). Сетап зависит от условий, поэтому AI-инженер получает
  ранжированный по близости условий к текущей сессии список и выбирает сам, а не
  один «самый быстрый», который мог быть установлен при 15°C, когда вы едете в 35°C.

## Цели

1. **Внешний эталон как гражданин первого класса.** Коуч, `compare` и
   `ideal_lap` работают с community-кругом так же, как с локальным best — без
   специального кода «для чужих».
2. **Изоляция по образцу `webdata/`.** Новый пакет `iracing_coach/garage61/`:
   ядро (`ingest`, `ibt`) его не импортирует; `garage61api` подгружается лениво.
   Инвариент проверяется тестом (как `test_webdata_isolation.py`).
3. **Тот же инвариант кэша.** «CLI/фон пишет кэш → HTTP читает кэш». Читающие
   ручки не ходят в сеть; живой Garage61-клиент нужен только команде синхронизации.
4. **Мягкая деградация.** Нет учётки Garage61 / Pro-плана / сети → фича молча
   недоступна, локальный анализ не страдает (как `webdata.auth.client() → None`).
5. **Расширение, а не переписывание.** Схема — миграция v7 (аддитивная). Локальные
   `laps`/`sessions` остаются «только локальная телеметрия» — community-круги
   живут в отдельной таблице, чтобы не засорять списки сессий/кругов и сводку.

## Анти-цели

- **Не создавать синтетические `sessions`/`laps` для community-кругов.** Это
  замутило бы все запросы списков (сессии, круги, `stats`) фильтром
  «своё/чужое». Community-трассировки — в отдельной таблице `community_laps`,
  `refs` для них хранит `trace_path` напрямую (`lap_id=NULL`).
- **Не переоткрывать обнаружение поворотов на community-круге.** Разметка
  поворотов едина для связки трасса+машина и уже зафиксирована по локальному
  лучшему; community-эталон использует её как есть.
- **Не дублировать каталоги.** `garage61.cars()`/`tracks()` не替代 iRacing-каталог
  из `catalog_*`; они нужны только для моста ID (см. `ids.py`).
- **Не вводить второй тулчейн.** Vue-фронт правится по конвенции проекта (без
  сборки, JSDoc/`@ts-check` — см. `web-typesafety-no-nextjs.md`).

## Текущее состояние проекта (релевантное)

### Эталонная система (`refs`, `ingest.analyse`)
- `refs (track_id, car_id, kind, lap_id, trace_path)`; `kind` по умолчанию
  `'best'`, `UNIQUE (track_id, car_id, kind)` — **уже поддерживает несколько
  видов**.
- `ingest._fastest_clean_lap` выбирает локальный лучший чистый круг;
  `analyse` пишет `refs kind='best'` с `lap_id` и `trace_path`.
- `compare` (api.py:447) при `reference=None` ищет `refs.lap_id` для
  `kind='best'`, затем `SELECT id,duration_s,lap_time,trace_path FROM laps`.
- `ideal_lap` (api.py:518) собирает выборку чистых кругов связки из `laps` и
  зовёт `metrics.ideal_lap_time(samples, turns)` — композиция лучшего сектора.

### Онлайн-слой `webdata/` (образец для копирования)
- `oauth.py` — гранты к `/token` (только `requests`/`hashlib`, без SDK).
- `client.py` — ленивый импорт `iracingdataapi`, `build_client(access_token)`.
- `auth.py` — модульный синглтон: access-токен в памяти (~600 с), refresh до
  использования, `client() → None` при отсутствии учётки/сети.
- `credentials.py` — `settings.json` (email, client_id) + `keyring` (secret,
  refresh). `has_credentials()` без сети и без SDK (на нём guard HTTP).
- `sync.py` — пишущий путь, `connect(ensure_schema=True)`, пишет заменой.
- Изоляционный инвариант: `tests/test_webdata_isolation.py` (`import ingest, ibt`
  не тянет SDK; `client.py` ленивый).

### Сетапы и AI-инженер
- `setups (session_id, path, raw, value, unit)` — только локальные сессии.
- `ai/facts.SessionFacts.setup()` и `.setup_diff(other)` читают `setups`;
  `ai/tools.py` экспортирует инструмент `setup_diff`; `dossier` рендерит сетап.
- Расширение: новый инструмент/метод фактов «community-сетап под эту связку».

### Схема и миграции
- `SCHEMA_VERSION = 6`. Миграции — кортеж `(target, note, fn)`; новая колонка =
  новый шаг + `+1` к версии; снимки форматы копируются, а не собираются из `SCHEMA`.
- `member_profile (custid, snapshot, fetched_at)` — образец для JSON-снимка
  статистики (Garage61).

### Фронт `/analysis`
- Vue 3 (global build), таблица поворотов сводит `/api/compare` + `/api/laps/{id}/ideal`.
- `get()` проверяет `response.ok`; 404 гасится через `optional()`.
- Страницы отдаются через `_page()` с `Cache-Control: no-cache`.

## Отличия Garage61 от iRacing-слоя (критично для OAuth)

| Аспект | iRacing (`webdata/`) | Garage61 (новый) |
|---|---|---|
| Grant | `password_limited` + `refresh_token` | **authorization_code + PKCE** + `refresh_token` |
| Маскировка секрета | `base64(sha256(secret+id))` | открытый `client_secret` (standard OAuth) |
| Точка выдачи | `oauth.iracing.com/oauth2/token` | `garage61.net/api/oauth/token` |
| Первичный вход | логин/пароль в API-запросе | браузер → authorize → **localhost callback** с кодом |
| Регистрация OAuth-приложений | **заморожена** с дек 2025 | открыта |
| Доступ к телеметрии | — | `lap_csv`/`seeTelemetry` могут требовать **Pro-план** |

**Следствие:** первичный вход Garage61 — это не форма с паролем, а редирект.
Нужны: (а) callback-ручка на работающем API (`:8712`), (б) state+PKCE в памяти
на время танца, (в) страница-результат callback. CLI-only сценарий (API не
крутится) требует fallback — ручной ввод кода/токена (см. Этап 1, риск R1).

## Архитектурное решение

### Пакет `iracing_coach/garage61/`

```
garage61/
├── __init__.py        # инвариант изоляции (как webdata/__init__.py)
├── oauth.py           # auth-code+PKCE + refresh; нижний слой (requests only)
├── client.py          # ленивый импорт garage61api; build_client(access_token)
├── auth.py            # синглтон процесса: access-токен в памяти, refresh, client()
├── credentials.py     # settings.json (client_id, redirect_uri) + keyring (secret, refresh)
├── ids.py             # мост iRacing-ID ↔ Garage61-ID (bundled ids.json + name-match fallback)
├── csv.py             # парсинг lap_csv → ресемплинг в сетку 1000 точек dist_pct
├── references.py      # найти топ-N кругов под условия, скачать CSV, хранить в community_laps
├── statistics.py      # me/statistics → JSON-снимок (как member_profile)
└── setups.py          # сетапы быстрых community-кругов → community_setups
```

### Схема БД — миграция v7 (аддитивная)

Новые таблицы + расширение `refs`. Снимки форм скопированы из `SCHEMA` (по
конвенции миграций — не собирать из `SCHEMA`, чтобы будущая правка `SCHEMA` не
меняла смысл шага).

```sql
-- Топ-N community-кругов связки трасса+машина: пул для ideal_lap и источник
-- одиночного эталона. НЕ_в laps/sessions — иначе замутятся списки и сводка.
CREATE TABLE IF NOT EXISTS community_laps (
    id           INTEGER PRIMARY KEY,
    track_id     INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    car_id       INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    g61_lap_id   TEXT NOT NULL,              -- uuid круга Garage61
    driver_name  TEXT NOT NULL DEFAULT '',
    lap_time     REAL NOT NULL,              -- официальное время (сек), из /laps
    duration_s   REAL NOT NULL,              -- от линии до линии по сетке
    trace_path   TEXT NOT NULL,              -- Parquet: data/laps/garage61/<g61_lap_id>.parquet
    conditions   TEXT NOT NULL DEFAULT '{}', -- JSON: temp/погода/топливо на момент круга
    fetched_at   TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (track_id, car_id, g61_lap_id)
);

-- Одиночный community-эталон ссылается на trace_path напрямую (lap_id=NULL),
-- потому что community-круг — не строка в laps. Для 'best' lap_id остаётся.
-- lap_time/duration_s добавлены чтобы compare/ideal читали эталон ТОЛЬКО из refs,
-- не джойня laps (унификация пути чтения эталона).
-- ALTER TABLE refs ADD COLUMN lap_time   REAL;   -- nullable
-- ALTER TABLE refs ADD COLUMN duration_s REAL;   -- nullable

-- JSON-снимок статистики пилота (как member_profile, но от Garage61).
CREATE TABLE IF NOT EXISTS garage61_profile (
    id         INTEGER PRIMARY KEY CHECK (id = 1),  -- синглтон: один пилот на базу
    snapshot   TEXT NOT NULL DEFAULT '',
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Чужие сетапы под связку (для AI-инженера). Не в setups — те привязаны к session_id.
-- Хранится ТОП-N (см. Этап 5): инженер сам выбирает ближайший по условиям к
-- текущей сессии, поэтому условия каждого круга лежат рядом с сетапом.
CREATE TABLE IF NOT EXISTS community_setups (
    id          INTEGER PRIMARY KEY,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    car_id      INTEGER NOT NULL REFERENCES cars(id) ON DELETE CASCADE,
    g61_lap_id  TEXT NOT NULL,
    driver_name TEXT NOT NULL DEFAULT '',
    lap_time    REAL NOT NULL,
    setup_json  TEXT NOT NULL DEFAULT '{}',   -- плоские {path: {raw,value,unit}}
    conditions  TEXT NOT NULL DEFAULT '{}',   -- JSON: temp/погода/топливо круга-источника
    fetched_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (track_id, car_id, g61_lap_id)
);
```

`SCHEMA_VERSION = 7`; шаг миграции `_add_garage61_tables` (новые таблицы +
`ALTER TABLE refs ADD COLUMN lap_time/duration_s`). Для `'best'` эти колонки
заполняются при следующем `analyse` (см. Этап 3).

### Ресемплинг CSV → трассировка (`csv.py`)

Garage61 `lap_csv` отдаёт CSV с каналами (точный набор — см. R3). Минимум для
эталона: `LapDist` (м), `SessionTime`, `Speed`. Алгоритм — зеркально
`laps.resample_lap`:

1. Парсинг CSV → `dict[str, np.ndarray]`, толерантный к именам (алиасы
   `LapDist`/`Distance`, единицы скорости — определение по диапазону).
2. `dist_pct = LapDist_m / track.length_m`; `_monotonic()` из `laps.py`.
3. `np.interp` каждого канала на сетку `np.linspace(0, 1, 1000, endpoint=False)`
   — та же сетка, что `GRID_POINTS`.
4. `t = interp(grid, dist_pct_axis, SessionTime) - at_line`; `duration = interp(1.0) - interp(0.0)`.
5. Выход — тот же `dict[str, np.ndarray]` с `dist_pct`, `t` и каналами, что
   пишёт `traces.write_trace`. Отсутствующие каналы (например `YawRate`) просто
   не попадают в trace — `turn_metrics`/`resample_lap` уже умеют их пропускать.

**Ключевое:** повороты НЕ переобнаруживаются на community-круге (в `YawRate`
нет нужды). Разметка `turns` едина для связки и уже зафиксирована.

### Мост ID (`ids.py`)

`garage61api` шлёт `ids.json` (`ir_id ↔ g61_id`). Локальная связка →
`cars.ir_car_id`/`tracks.ir_track_id` (от iRacing `sync`) → `g61_id` через
`ids.json`. Фолбэк при `ir_*_id = 0` (iRacing-синк не делался): матччинг по имени
против `garage61.cars()`/`tracks()` (нормализация, как `match.normalize_path`).
`ids.json` bundle-ится в пакет (как `catalog_seed.json`).

### OAuth-танец (auth-code + PKCE)

1. Фронт: «Войти в Garage61» → `GET /api/garage61/authorize` → бэкенд генерит
   `code_verifier`, `code_challenge=S256`, `state`, кладёт в кратковременный
   кэш процесса (TTL ~5 мин) и отдаёт URL
   `https://garage61.net/api/oauth/authorize?response_type=code&client_id=…&redirect_uri=http://localhost:8712/api/garage61/callback&code_challenge=…&code_challenge_method=S256&scope=…&state=…`.
2. Браузер пилота → авторизация в Garage61 → редирект на
   `/api/garage61/callback?code=…&state=…`.
3. Бэкенд: сверяет `state`, обменивает `code+code_verifier` на токены в
   `garage61/oauth.exchange_code()`. Сохраняет refresh (keyring), client_id и
   redirect_uri уже в settings. Access — только в памяти.
4. Callback отдаёт HTML-страницу «успех/провал» с авторедиректом на `/settings`
   (`_page`-стиль, `no-store`).

`scope` Garage61: `base user_info driving_data` (уточнить по докам — R2).

## Основные риски

- **R1 — OAuth callback требует живого API.** CLI-only вход (API не крутится)
  невозможен через callback. *Смягчение:* в `cli.py garage61 login` — out-of-band
  вариант: печатает authorize-URL, пилот вставляет `code` в stdin, обмен тем же
  `exchange_code`. Web-поток — основной, CLI — fallback.
- **R2 — Точные endpoint/scope OAuth Garage61 недокументированы в обёртке.**
  `garage61api` умеет только `refresh_token`. *Смягчение:* Этап 1 начинается с
  сверки `https://garage61.net/developer/authentication`; `oauth.exchange_code`
  пишется по докам, а не по обёртке.
- **R3 — Неизвестны точные колонки/единицы `lap_csv`.** *Смягчение:* Этап 2
  стартует с инспекции реального CSV; `csv.py` — с алиасами имён и определением
  единиц по диапазону (м/с vs км/ч). Тесты на синтетическом CSV нескольких форм.
- **R4 — Pro-план для `lap_csv`/`seeTelemetry`.** `lap_csv` и фильтр
  `seeTelemetry=True` могут требовать Pro. *Смягчение:* мягкая деградация — если
  телеметрия недоступна, `references.fetch_top_n` возвращает пусто, фича молча
  выключена (как `webdata` без сети). `auth_status` показывает наличие Pro.
- **R5 — Расхождение длины трассы.** `track.length_m` локально и эффективная
  длина из `LapDist` могут не совпадать на пару метров → `dist_pct` чуть
  смещён. *Смягчение:* нормировать `LapDist` на его собственный максимум
  (`LapDist.max()`), а не на `length_m` из БД; `length_m` — только фолбэк.
- **R6 — Двойное чтение эталона (laps join vs refs).* Смягчение:* Этап 3
  унифицирует путь: `compare`/`ideal`/`findings` читают эталон из `refs`
  (`trace_path`, `lap_time`, `duration_s`), не джойня `laps` для эталона.
- **R7 — Превышение лимитов API Garage61.** Топ-N на связку, много связок.
  *Смягчение:* кэширование по `g61_lap_id` (`UNIQUE`), `age`/`date_after` в
  запросе, пагинация `limit/offset`; sync идёт фоновой задачей (как `_background_sync`).

## Стратегия внедрения

- **Этапы независимы и каждый delivers проверяемую ценность.** Этап 1 — вход
  работает; Этап 2 — эталон скачивается; Этап 3 — коуч его видит; Этап 4 —
  пилот выбирает в UI; Этап 5 — статистика и сетапы.
- **Миграция v7 — на Этапе 2** (когда появляются таблицы под community-данные),
  не раньше: Этап 1 не трогает схему.
- **Не ломаем существующие ручки.** `compare`/`ideal` расширяются
  параметрами/дефолтами, старые вызовы работают как прежде (`kind='best'`).
- **Изоляционный тест — на Этапе 1**, ловит нарушение до того, как оно разъедет.

## Стратегия тестирования

- **Изоляция (unit):** `test_garage61_isolation.py` —
  `import iracing_coach.ingest, iracing_coach.ibt, iracing_coach.api` не тянет
  `garage61api`; `garage61.client` ленивый (зеркало `test_webdata_isolation.py`).
- **OAuth (unit, без сети):** `oauth.exchange_code`/`refresh_grant` на моках
  `requests`; PKCE-верификатор детерминирован; `state` сверки (успех/несовпадение).
- **Ресемплинг (unit):** `csv.resample` на синтетических CSV (минимум каналов;
  другой набор единиц; пропущенный `YawRate`); `dist_pct` ∈ [0,1), `t`
  монотонный, `duration` совпадает с ручным расчётом. Реальный `.ibt` →
  `resample_lap` и синтетический CSV того же круга → `csv.resample` дают
  близкие `Speed`-кривые (толерантность по сетке).
- **Мост ID (unit):** `ids.g61_id_for(ir_id)` — hits по `ids.json`, фолбэк по
  имени, `None` при отсутствии; идемпотентность.
- **Sync (integration):** `references.fetch_top_n` на моках клиента (фикстуры
  `laps`-ответа + CSV-строки) → строки в `community_laps`, `refs kind='community'`
  с `lap_id=NULL`, trace-файл читается `read_trace`.
- **API (unit):** `compare` с `reference='community'` читает из `refs` без
  laps-join; `ideal` со смешанной выборкой; 404/503 при отсутствии.
- **Миграции (unit):** `test_migrations_end_at_schema_version` обновлён до 7;
  `test_old_database_*` — база v6 доводится до 7 без потерь; `refs.lap_time`/`duration_s`
  nullable для старых строк.
- **Фронт (ручное + revalidation):** selector эталона переключает источник
  delta-кривой; `test_pages_are_revalidated_by_browser` всё ещё зелёный.

---

## Этап 1 — Онлайн-слой Garage61: вход и изоляция

**Цель.** Аутентифицированный клиент Garage61 доступен процессу через
`garage61.auth.client()` (как `webdata.auth.client()`), без единого обращения к
данным. Схема не трогается.

**Что делается.**
- Пакет `iracing_coach/garage61/` со скелетом изоляции (`__init__.py` с
  документирующим комментарием).
- `oauth.py`: `exchange_code(code, verifier, client_id, secret, redirect_uri)`,
  `refresh_grant(refresh_token, client_id, secret, redirect_uri)`,
  `WebDataError`/`InvalidGrantError` (свой подтип; имена — по аналогии, не
  импорт из `webdata`). Маскировки секрета НЕТ (standard OAuth). Тело запроса не
  попадает в текст ошибки.
- `client.py`: ленивый `from garage61api.client import Garage61Client`;
  `build_client(access_token) -> Garage61Client`.
- `auth.py`: модульный синглтон — `_access_token`, `_expiry`, refresh до
  использования, `client() → None` при отсутствии учётки/сети, `online()`,
  `has_credentials()`, `logout()`. Параметр PKCE-сессии (`_pkce`: verifier/state,
  TTL) для танца.
- `credentials.py`: `settings.garage61_client_id`, `garage61_redirect_uri` — не
  секреты (settings.json); `garage61_client_secret`, `garage61_refresh_token`,
  `garage61_refresh_expires_at` — keyring (отдельные username, тот же сервис
  `iracing-coach`).
- Расширение `settings.AppSettings` полями выше (с дефолтами `""`).
- HTTP (api.py): `GET /api/garage61/authorize` (отдаёт URL + сохраняет PKCE),
  `GET /api/garage61/callback` (обмен, HTML-результат), `POST /api/garage61/logout`,
  `GET /api/garage61/status`. Гейт — `require_garage61_auth` (как `require_auth`).
- CLI: `iracing-coach garage61 login` (out-of-band: печатает URL, читает code) и
  `garage61 status`.
- `pyproject.toml`: зависимость `garage61api` (основная; она ленивая, но это
  публичный PyPI-пакет малого веса).

**Критерии завершения.**
- `uv run pytest tests/test_garage61_isolation.py` зелёный (ядро не тянет SDK).
- `uv run pytest` весь зелёный (ничего не сломано).
- Веб-вход: браузер → Garage61 → callback → `garage61/status` отдаёт
  `authenticated: true`; `me()` через `auth.client()` возвращает пользователя.
- CLI-вход (out-of-band) приводит к тому же состоянию.
- `invalid_grant` стирает refresh (тест), сетевой сбой — `None`, учётку не трогает (тест).

**Риски этапа.** R1 (callback в CLI), R2 (endpoint/scope). Оба смягчены выше.

---

## Этап 2 — Мост ID, ресемплинг CSV и хранение community-эталонов

**Цель.** Для связки трасса+машина скачать топ-N community-кругов под условия,
привести телеметрию к сетке 1000 точек, сохранить в `community_laps` и
зарегистрировать `refs kind='community'`. Миграция v7.

**Что делается.**
- **Схема v7** (`db.py`): `SCHEMA_VERSION = 7`; `_GARAGE61_V7` (снимок 3 таблиц);
  `_add_garage61_tables` (создаёт таблицы + `ALTER TABLE refs ADD COLUMN
  lap_time/duration_s`); шаг в `MIGRATIONS`; обновить `SCHEMA` до актуальной формы.
- `ids.py`: bundle `ids.json` (из `garage61api`); `g61_ids(car_id, track_id)` →
  `{cars:[…], tracks:[…]}` в g61-ID; фолбэк name-match через живой клиент
  (`garage61.cars()`/`tracks()`, нормализация как `match.normalize_path`).
- `csv.py`: `parse(csv_text) -> dict[str,np.ndarray]` (алиасы имён, единицы);
  `resample(parsed, track_length_m) -> (trace, duration)` — сетка 1000, `t`,
  каналы; нормирование по `LapDist.max()` (R5).
- `references.py`: `fetch_top_n(client, conn, track_id, car_id, *, n=5,
   conditions=None) -> int` —
  1. мост ID (`ids.g61_ids`);
  2. **Только чужие круги:** `drivers=['following']` (БЕЗ `'me'`) + опционально
     `teams`/`extra_drivers` из настроек. Мои круги на Garage61 дублируют
     локальный `best` и не несут ценности; если faster-than-me нет среди
     following/тимейтов — фича спит (см. принятое решение в проектной сессии).
     `client.laps(cars=…, tracks=…, drivers=['following'], lap_types=[1],
     unclean=False, group='driver-car', limit=N, seeTelemetry=True, **cond_filter)`;
  3. для каждого: `client.lap_csv(lap_id)` → `csv.resample` → `write_trace` в
     `data/laps/garage61/<g61_lap_id>.parquet` → `INSERT community_laps` с
     `conditions` = JSON температуры/погоды/топлива из ответа `/laps`;
  4. самый быстрый → `INSERT OR REPLACE refs (…, kind='community', lap_id=NULL,
     trace_path=…, lap_time=…, duration_s=…)`.
  `conditions` — словарь фильтра запроса (по умолчанию сухо:
  `max_cond_track_wetness=0`); пусто при ошибке/Pro-лимите → `0`, фича молчит.
- Настройки пилота для подбора: `settings.garage61_following` (bool, тянуть
  following) и `garage61_teams` (str, список slug'ов команд через запятую);
  по умолчанию `following=True`, `teams=""` — тянуть тех, на кого подписан.
- CLI: `iracing-coach garage61 sync-refs [--track --car --all]` (пишущий путь,
  `connect(ensure_schema=True)`); читает following/teams из настроек.
- `cmd_stats` показывает строку о наличии community-эталонов на связку.

**Критерии завершения.**
- Миграция v7: старая база v6 доводится до 7, данные сохранны (`test_old_database_*`);
  `test_migrations_end_at_schema_version` обновлён.
- `references.fetch_top_n` на моках клиента заполняет `community_laps` и
  `refs kind='community'`; trace читается `read_trace`, `dist_pct`/`t` корректны.
- Идемпотентность: повторный sync не дублирует (`UNIQUE g61_lap_id`).
- Мягкая деградация: нет Pro/сети → `0`, без исключения.
- `uv run pytest` зелёный.

**Риски этапа.** R3 (формат CSV), R4 (Pro), R5 (длина), R7 (лимиты).

---

## Этап 3 — Провести community-эталон в анализ, compare и ideal

**Цель.** Коуч, `compare` и `ideal_lap` работают с community-эталоном как с
равноправным; путь чтения эталона унифицирован через `refs`.

**Что делается.**
- `ingest.analyse`: при записи `refs kind='best'` теперь пишет и `lap_time`,
  `duration_s` (новые колонки). Добавить запись `refs kind='community'` из
  самого быстрого `community_laps` (если есть) — `lap_id=NULL`, `trace_path`/
  `lap_time`/`duration_s` из community-строки. Повороты НЕ переобнаруживаются.
- `api.compare`: параметр `reference` принимает `int` (lap_id) ИЛИ строку
  `'best'`/`'community'`. Чтение эталона — из `refs` (`trace_path`,
  `lap_time`, `duration_s`), без laps-join для эталона (R6). Дельта/`per_turn_delta`
  работают на тех же массивах.
- `api.lap_ideal`: выборка `samples` расширена — локальные чистые круги +
  community-круги связки (из `community_laps`). Новый `scope='all_with_community'`
  (или расширить `all` с флагом `include_community=true`, по умолчанию true).
  `ideal_lap_time` механика не меняется — она уже берёт лучший сектор из любой выборки.
- `coach.analyse_turns`/`analyse_lap`: без изменений по сигнатуре — им передают
  ref_trace и ref_metrics; источник community/best им неважен. Но эталонные
  метрики для community считаются по его trace тем же `turn_metrics`.
- `lap_detail` (`reference_lap_id`): отдаёт и `reference_kind` (`'best'`/`'community'`),
  чтобы фронт знал, что показать.

**Критерии завершения.**
- `compare?reference=community` отдаёт delta-кривую и per-turn против
  community-эталона; `compare` без параметра — против best (обратная совместимость).
- `ideal` со scope `all_with_community` включает community-сегменты в разборе
  (виден `source` сегмента из community-выборки).
- `ingest.analyse` пишет оба вида refs; повторный прогон идемпотентен.
- `uv run pytest` зелёный; существующие тесты compare/ideal обновлены и проходят.

**Риски этапа.** R6 (унификация пути). Смягчено: чтение только из refs.

---

## Этап 4 — Фронт: выбор эталона и community-delta на /analysis

**Цель.** Пилот видит на дашборде переключатель эталона (best/community) и
delta-кривую против выбранного; ideal-таблица помечает community-сегменты.

**Что делается.**
- `web/analysis.html` (+ `web/app/*.js` по конвенции): selector эталона
  (переключатель или два столбца), по умолчанию community если есть (fallback best).
- `get('/api/compare', { reference: kind })`; счётчик запросов защищает от
  устаревшего ответа при быстром переключении (как с кругами).
- ideal-таблица: метка «источник» для сегментов из community (`source` из ответа).
- Баннер/плашка: «community-эталон недоступен» (нет Pro/учётки) — через
  `optional()`, не ломает страницу.
- `web/settings.html` (или `/settings`): блок Garage61 — кнопка «Войти» (на
  `/api/garage61/authorize`), статус (`/api/garage61/status`), выход. Зеркало
  блока iRacing-входа.
- Марка SVG/кеш-правила не трогаются; новые страницы — через `_page` (`no-cache`).

**Критерии завершения.**
- Переключение эталона перерисовывает delta-кривую и per-turn-таблицу.
- `test_pages_are_revalidated_by_browser` зелёный.
- Отсутствие community-эталона не роняет страницу (плашка).
- Вход в Garage61 из настроек проходит, статус обновляется без перезагрузки страницы.

**Риски этапа.** Нет новых; фронт-конвенции зафиксированы в
`web-typesafety-no-nextjs.md`.

---

## Этап 5 — Статистика пилота и сетапы быстрых community-кругов

**Цель.** Профиль пилота дополнен сводкой Garage61; AI-инженер может запросить
community-сетап под текущую связку как ориентир.

**Что делается.**
- `statistics.py`: `fetch_profile(client) -> dict` — `me_statistics` (с
  фильтром по платформе iRacing) одним снимком; `store(conn, snapshot)` в
  `garage61_profile` (синглтон `id=1`, замена).
- Интеграция в sync: `references.sync_*` + `statistics.fetch_profile` единой
  фоновой задачей после входа (как `_background_sync` для webdata); CLI
  `garage61 sync-all`.
- `api.get_profile` (`/api/profile`): добавляет секцию `garage61` из
  `garage61_profile` (если есть); фронт `profile.html` рендерит блок.
- `setups.py`: `fetch_setups(client, conn, track_id, car_id, *, limit=3) -> int` —
  1. мост ID (`ids.g61_ids`); **только чужие** (`drivers=['following']`, без
     `'me'` — как в `references.fetch_top_n`, мои сетапы уже в локальной `setups`);
  2. `client.laps(cars=…, tracks=…, drivers=['following'], setup_required=True,
     seeSetup=True, lap_types=[1], unclean=False, group='driver-car', limit=N)`;
  3. для каждого круга: плоский сетап → `community_setups.setup_json` + `conditions`
     (температура/погода/топливо круга-источника, из ответа `/laps`).
  Хранится **топ-N с условиями** (см. принятое решение): сетап зависит от
  температуры трассы и влажности, поэтому инженер сам выбирает ближайший по
  условиям к текущей сессии, а не получает один «самый быстрый», который мог
  быть установлен при 15°C.
- `ai/facts.SessionFacts`: метод `community_setup_references(track_id, car_id,
  session_conditions) -> list[dict]` — все хранимые community-сетапы связки с
  их `conditions` и `lap_time`; инженер видит выбор. Утилита сопоставления
  условий: евклидово расстояние по нормализованным (температура трассы,
  влажность, температура воздуха) → ранжированный список; `session_conditions`
  берётся из `setups`/`.ibt` текущей сессии (или из `laps`/`trace` каналов
  `TrackTemp`/`AirTemp`/`TrackWetness`).
- `ai/tools.py`: инструмент `community_setup` (описание: «чужие сетапы под эту
  связку, ранжированные по близости условий к текущей сессии»); реализация
  зовёт `facts.community_setup_references`.
- `dossier.py`: раздел «ориентир по сетапу (community)» — топ-2 ближайших по
  условиям с указанием `lap_time` и условий круга-источника, чтобы инженер и
  пилот видели, почему именно эти.

**Критерии завершения.**
- `/api/profile` содержит секцию `garage61` после sync; фронт показывает.
- `engineer` через `community_setup` получает ранжированный по условиям список
  чужих сетапов под связку и учитывает в диалоге (журнал `ai_journal` фиксирует
  использование и выбранный сетап).
- Сопоставление условий: на синтетических данных утилита ранжирует сетап при
  близкой температуре выше, чем при далёкой (тест).
- Идемпотентность sync; мягкая деградация при отсутствии Pro/данных (`0`,
  без исключения).
- `uv run pytest` зелёный (новые тесты facts/tools на синтетических
  `community_setups` с разными `conditions`).

**Риски этапа.** R3 (источник сетапа — метаданные круга vs отдельный запрос),
R4 (Pro для `seeSetup`). Уточняется на старте этапа по докам/реальному ответу.

---

## Критерии завершения всей работы

- `uv sync` — единственная установка; `garage61api` в зависимостях, ленивый.
- Изоляционный инвариант (`test_garage61_isolation.py`) зелёный: ядро и `api.py`
  не тянут `garage61api` на импорте.
- Миграция v7 обратной совместимости: старая база поднимается, данные сохранны,
  `test_migrations_end_at_schema_version` обновлён.
- На `/analysis`: pilot выбирает локальный/community эталон; delta-кривая и
  per-turn-подсказки против любого; ideal собирается из локальных + community.
- `/profile`: блок статистики Garage61.
- `engineer`: может опираться на community-сетап.
- Мягкая деградация на каждом уровне: нет учётки / нет Pro / нет сети — фича
  спит, остальное работает (зеркало контракта `webdata`).
- Все тесты `uv run pytest` зелёные; revalidation-тест страниц зелёный.
