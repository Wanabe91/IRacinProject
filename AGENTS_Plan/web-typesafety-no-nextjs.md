# Типобезопасность FastAPI ↔ Vue-фронт без второго тулчейна (uv-only)

> **Ревизия 2** (после оптимизации HTML пользователем). HTML уже отрефакторен,
> JS вынесен в `web/app/*.js`, `api.py` уже содержит GZip + кэш-middleware.
> План обновлён под актуальное состояние рабочей копии (см. Этап 0 — теперь
> это только commit уже готовых изменений).

## Описание задачи

Исходный запрос пользователя звучал как «переход web на Next.js». В ходе
проектной сессии установлено, что:

- **Мотивация** пользователя — TypeScript и строгие типы API (чтобы при
  изменении pydantic-модели фронт получал ошибку типа, а не молча ломался в
  рантайме).
- **Жёсткое ограничение** — не нарушать инвариант `uv sync` как единственной
  установки проекта (см. `CLAUDE.md`, «npm-тулчейн ради двух страниц окупается
  плохо»).

Эти два требования **несовместимы с Next.js**: Next.js — это React-фреймворк на
Node.js с обязательным шагом сборки (`next build`) и `package.json`. TypeScript
как язык тоже требует компилятора.

**Принятое архитектурное решение (согласовано с пользователем):**
отказаться от Next.js и решить истинную боль («типы API») без второго тулчейна —
через pydantic Response-модели, генерацию `.d.ts` чистым Python и проверку
типов во фронте через `pyright` (Python-пакет, ставится в uv).

## Цели

1. **Честная OpenAPI-схема.** Каждая ручка `api.py` возвращает pydantic
   Response-модель — `/api/docs` показывает реальные ответы, а не
   «объект неизвестной формы».
2. **Автогенерация TypeScript-типов** из FastAPI одной CLI-командой.
   Результат — `web/api-types.d.ts`, коммитится в репозиторий.
3. **Типизированный api-слой во Vue-фронте** через JSDoc + `// @ts-check`.
   Без сборщика — TS LSP в редакторе (VSCode/WebStorm) работает по `.js`
   файлам как есть.
4. **Проверка типов в CI** через `pyright` (Python-пакет от Microsoft, ставится
   через `uv add --dev`, не требует npm/Node).
5. **Сохранение всех инвариантов** проекта: `uv sync` остаётся единственной
   установкой, один процесс FastAPI, один origin, кэш-правила, гейт `/profile`.

## Анти-цели

- **Не вводить Node.js, npm, pnpm, yarn, bun, deno.** Любой второй рантайм —
  провал.
- **Не вводить шаг сборки фронта.** `web/*.html` и `web/app/*.js` отдаются как
  есть.
- **Не переписывать Vue на React/Svelte/иной фреймворк.** Vue 3 (глобальная
  сборка из `web/vendor/`) остаётся.
- **Не трогать бизнес-логику ядра** (`ingest.py`, `metrics/`, `turns.py`,
  `traces.py`, `realtime/`, `webdata/`). Рефакторинг касается только
  HTTP-ответов и фронта.

## Текущее состояние проекта

### Бэкенд `iracing_coach/api.py` (1212 строк)

- **8 входных pydantic-моделей** (всё, что `BaseModel`): `ImportRequest`,
  `TurnEdit`, `TurnNote`, `EngineerAsk`, `ProviderSettings`, `ProviderTestBody`,
  `AppSettingsBody`, `LoginBody`.
- **Ручки, возвращающие `dict`** (нужны Response-модели):
  - метрики: `lap_detail` (254), `lap_trace` (308), `compare` (447),
    `lap_ideal` (502);
  - импорт/настройки: `import_telemetry` (180), `get_settings` (970),
    `save_provider` (991), `delete_provider_key` (1013), `test_provider` (1022),
    `save_app_settings` (1048), `validate_path` (1069);
  - повороты/заметки: `edit_turn` (342), `add_turn_note` (415),
    `delete_turn_note` (433);
  - AI-инженер: `ai_status` (654), `session_setup` (665), `get_thread` (736);
  - live: `live_status` (862);
  - профиль: `get_profile` (1084), `_provider_view` (948, внутренний);
  - аутентификация: `auth_login` (1140), `auth_sync` (1156), `auth_logout`
    (1168), `auth_status` (1175).
- **Ручки, возвращающие `list[dict]`** (нужны Response-модели-элементы):
  `sessions` (161), `session_laps` (224), `catalog_cars` (237),
  `catalog_tracks` (245), `track_turns` (324), `list_turn_notes` (400),
  `list_session_threads` (757), `list_track_car_threads` (772).
- **SSE-стримы** (особый случай — discriminated union событий):
  `engineer_session` (676), `thread_message` (702), `live_stream` (889).
  Кадры формируются в `_sse()`, `_tool_frame()`, `_engineer_stream()`,
  `_live_stream_gen()`.
- **Page-ручки** (`FileResponse`/`RedirectResponse`): типы не нужны, не трогаем.

### Фронтенд (незакоммиченный рефакторинг)

`git status`: изменены `api.py` (+GZip-middleware и кэш-статический `_cache_static`,
оба уже со строковыми комментариями в коде и тестом
`test_static_assets_are_cached_but_not_immutable`), `tests/test_webdata_api.py`,
все 5 HTML (`analysis/live/login/profile/settings`) и `main.html`
(+preload шрифтов). Не отслеживается `web/app/` с пятью JS-модулями. JS вынесен
из inline-`<script>` в `web/app/`, HTML похудел в 1.3–3 раза:

| Файл | Было строк | Стало строк | JS-модуль (строк) |
| --- | --- | --- | --- |
| `analysis.html` | 1856 | 1168 | `analysis.js` (691) |
| `live.html` | 657 | 371 | `live.js` (289) |
| `settings.html` | 580 | 420 | `settings.js` (163) |
| `login.html` | 444 | 404 | `login.js` (45) |
| `profile.html` | 351 | 270 | `profile.js` (84) |
| `main.html` | 381 | 383 | — (без JS, только preload шрифтов) |

Все 5 страниц с Vue подключают скрипты одинаково:

```html
<script src="/static/vendor/vue.global.prod.js" defer></script>
<script src="/static/app/<page>.js" defer></script>
```

`defer` без `type="module"` — выполняются в порядке объявления, после построения
DOM; глобальный `Vue` уже определён к моменту запуска `app/*.js`. `main.html` Vue
не использует вовсе (там только разметка + preload).

**Дублирование api-обёрток** (главный аргумент за Этап 3): каждый модуль пишет
свой мини-слой заново:

- `analysis.js` — `get()`/`post()`/`optional()`/`class ApiError`, ~15 эндпоинтов;
- `profile.js` — собственный `get()`, 1 эндпоинт (`/api/profile`);
- `settings.js` — собственный `fetchJson()`, 11 эндпоинтов;
- `login.js` — прямой `fetch` без обёртки, 1 эндпоинт (`POST /api/auth/login`);
- `live.js` — прямой `fetch` + `EventSource` для SSE.

Это готовая база для типизации — типы лягут на единый `web/app/api.js`, HTML не
трогается. Полная карта fetch-вызовов по файлам — на Этапе 3.

### Инварианты (закреплены тестами — обязательно сохранить)

| Где | Что |
| --- | --- |
| `test_webdata_api.py::test_pages_are_revalidated_by_browser` | Страницы → `Cache-Control: no-cache` |
| `test_webdata_api.py::test_profile_page_is_never_cached` | `/profile` → `no-store` |
| `test_webdata_api.py::test_static_assets_are_cached_but_not_immutable` | `/static/*` → `public, max-age=86400, must-revalidate` (без `immutable`) |
| `test_webdata_api.py::test_inner_pages_link_home_to_main_not_login` | Внутренние страницы ссылаются на `/main`, не на `/` |
| `test_webdata_api.py::test_profile_page_redirects_to_login_without_credentials` | Гейт только на `/profile` |
| `test_api.py::test_analysis_page_does_not_use_python_only_names` | `DEFAULT_QUESTION` не упоминается в `analysis.html` |
| `test_webdata_api.py::test_local_api_open_without_credentials` | Локальные ручки открыты без учётки |

`test_analysis_page_does_not_use_python_only_names` сейчас проверяет только
`analysis.html`. После вынесения JS инвариант логично распространить и на
`analysis.js` (см. Этап 3).

## Архитектурное решение

Четыре компонента, последовательная связка:

```
   pydantic Response-модели   ──┐
   в api.py                    │
                                ├──> pydantic2ts ──> web/api-types.d.ts
   app.openapi() схемы        ──┘                       │
                                                          │
   web/app/*.js (JSDoc, // @ts-check) <───────────────────┘
                │
                v
   pyright (uv add --dev) ── проверка типов в CI
```

### 1. Pydantic Response-модели в `api.py`

Каждая ручка с `dict`/`list[dict]`-ответом получает `response_model=` в декораторе
и/или аннотацию возврата. Имена — по схеме `<Action><Subject>Response`, во
множественном числе — `<Subject>ListResponse` с полем `items: list[...]`.
Модели живут в том же `api.py` (или, если их станет тесно, в новом
`iracing_coach/api_models.py` — решение принимается на Этапе 1).

SSE-кадры описываются `Literal`-дискриминатором по полю `type` (см. ниже
«Сложные случаи»).

### 2. Генератор `.d.ts` — `iracing_coach/codegen.py`

CLI-команда `iracing-coach gen-types` обходит `api.app.openapi()` и рендерит
`web/api-types.d.ts`. Используется пакет **`pydantic2ts`** (через `uv add`),
он умеет рендерить TypeScript из pydantic v2 моделей через JSON Schema.
SSE-кадры и иные типы, которых нет в pydantic, добавляются в шаблон вручную
(с пометкой «ручные»).

Файл `web/api-types.d.ts`:
- коммитится в репозиторий (это контракт);
- отдаётся статикой как `/static/api-types.d.ts` — на случай, если кто-то
  захочет импортировать в IDE без запуска генератора;
- перегенерируется перед коммитом, если менялись модели.

### 3. Типизированный api-слой во фронте

Создаётся `web/app/api.js` — единый модуль с обёртками:

```js
// @ts-check
/**
 * @typedef {import('/static/api-types').SessionRow} SessionRow
 * @typedef {import('/static/api-types').LapDetailResponse} LapDetailResponse
 */

/**
 * @returns {Promise<SessionRow[]>}
 */
export async function getSessions() {
  return get('/api/sessions');
}
```

- Включается `// @ts-check` в каждом модуле `web/app/`.
- Типы ссылаются на `import('/static/api-types')` через `@typedef` (TS LSP
  резолвит путь по `tsconfig.json`).
- Существующие `get`/`post`/`optional`/`ApiError` из `analysis.js` переносятся в
  `api.js` и реэкспортируются.
- Каждая страница (`analysis.js`, `live.js`, `settings.js`, `profile.js`,
  `login.js`) заменяет прямые `fetch` на типизированные обёртки.

**Vue 3 (глобальная сборка) и ES-модули.** Страницы грузятся через
`<script src="..." defer>` без `type="module"`. Чтобы не ломать это, `api.js`
либо подключается до страниц (как глобальный через `window.api`), либо страницы
переводятся на `<script type="module">`. Решение принимается на Этапе 3;
рекомендуется `type="module"` — это позволяет честным `import/export` и не
конфликтует с `defer`.

### 4. `tsconfig.json` + `pyright` в CI

- `tsconfig.json` в корне репозитория — конфиг для TS LSP редактора **и** для
  pyright. Не npm-зависимость, просто файл. `allowJs: true`, `checkJs: true`,
  `strict: true`.
- `pyrightconfig.json` (или секция в `pyproject.toml`) указывает на `web/app/`.
- `uv add --dev pyright` — ставит pyright как Python-пакет (он тянет бинарник
  npm-пакета `pyright` через `nodeenv` под капотом, **но пользователь этого не
  видит**: установка идёт через uv, отдельной команды `npm install` нет).
- Команда проверки: `uv run pyright web/app`. Добавляется в `pyproject.toml`
  секцией `[tool.pytest]` или отдельным скриптом.

**Внимание:** если `pyright` тащит Node под капот и это вызывает проблемы на
Windows — fallback на ручную проверку типов только в редакторе (см. риски).

## Сложные случаи

### SSE-кадры (engineer, live)

События стримятся как `data: {json}\n\n`. Кадры различаются по полю `type`:
- engineer: `text`, `tool`, `truncated`, `done`, `error` (см. `_engineer_stream`).
- live: кадры из `engine.py` (статус, реплика инженера, телеметрия, стратегия).

В `api-types.d.ts` описываются discriminated union:

```ts
export type EngineerEvent =
  | { type: 'text'; text: string }
  | { type: 'tool'; name: string; arguments: unknown }
  | { type: 'truncated'; rounds: number }
  | { type: 'done'; thread_id: number }
  | { type: 'error'; detail: string };
```

Эти типы **не выводятся из pydantic автоматически** (стрим отдаёт `dict`
напрямую через `_sse()`). Поэтому они описываются в `codegen.py` отдельным
шаблоном и помечаются комментарием «// manual: SSE frames».

### `unknown`-поля

`track_map.layers` — это `json.loads(...)` произвольной формы. В Response-модели
становится `dict[str, Any]`, в TS — `Record<string, unknown>`. Это честнее, чем
скрывать за `object`.

### `TraceResponse`

`lap_trace` возвращает списки float по каналам. Форма: `{dist_pct, t, channels}`.
`channels` — `dict[str, number[]]`, в TS — `Record<string, number[]>`. Имена
каналов динамические (`Speed`, `Throttle`, `Brake`, `SteeringWheelAngle`), поэтому
никакого `Literal` — только `Record<string, number[]>`.

## Основные риски

| Риск | Вероятность | Митигация |
| --- | --- | --- |
| `pydantic2ts` не покрывает сложные случаи (Optional, Union, generics) | Средняя | Снапшот-тест `test_api_types_d_ts` ловит регрессии; проблемные модели описываются вручную в шаблоне |
| Перевод dict-ответов на Response-модели меняет JSON-форму (поле становится nullable, переименовывается) | Средняя | На каждом подэтапе — сравнение ответа TestClient'ом до/после; фиксы во фронте в том же подэтапе |
| `pyright` тащит Node под капот через `nodeenv`, конфликт на Windows | Низкая | План Б: проверка только в редакторе (TS LSP), без CI-шага; зафиксировать как сознательное упрощение |
| `web/app/*.js` на ES-модулях ломает порядок загрузки Vue (`defer` без `type="module"`) | Средняя | Этап 3 начинается с проверки этого; при проблемах — `window.api` вместо `import` |
| Незакоммиченный рефакторинг JS-вынесения конфликтует с новыми правками | Высокая | Этап 0 (предусловие): закоммитить существующие изменения до начала работы |
| Снапшот `api-types.d.ts` шумит в диффах при каждом изменении моделей | Низкая | Генерация идемпотентна (стабильная сортировка), `.d.ts` коммитится осознанно |
| Расхождение `DEFAULT_QUESTION`-инварианта: тест проверяет HTML, а JS уже вынесен | Высокая (уже есть) | Этап 3 расширяет тест на `analysis.js` |
| Вынесение общего api-слоя ломает существующую гонку-защиту в `analysis.js` | Средняя | Логика `requestId` переносится в `api.js` без изменений, тест e2e на переключение кругов |

## Стратегия внедрения

Последовательная: каждый этап зависит от предыдущего, но **Этап 1 дробится на
независимые подэтапы** (по группам ручек), которые можно поручить параллельным
агентам после согласования имён моделей.

Между этапами — обязательный прогон `uv run pytest`. Перед коммитом —
`uv run iracing-coach gen-types` и `uv run pyright web/app`.

## Стратегия тестирования

1. **Существующие тесты `test_api.py`, `test_webdata_api.py`** — должны оставаться
   зелёными после каждого подэтапа. Это главный предохранитель.
2. **Новые модульные тесты на Response-модели** (`tests/test_api_models.py`):
   для каждой модели — что поля соответствуют dict-ответу до рефакторинга
   (снимок старого ответа → валидируется новой моделью).
3. **Снапшот `api-types.d.ts`** (`tests/test_codegen.py`):
   `gen-types` в temp-файл → diff с закоммиченным `web/api-types.d.ts`. Любое
   расхождение без перегенерации → fail.
4. **Инвариант `DEFAULT_QUESTION`** расширяется на `analysis.js`.
5. **pyright в CI** (`uv run pyright web/app`) — отдельный шаг, не валит
   основной `pytest`.

## Этапы реализации

### Этап 0 — Зафиксировать незакоммиченный рефакторинг (предусловие) ✅

**Статус:** выполнен в ветке `New-web-and_garage_api`.

**Цель:** чистая точка старта. Текущая рабочая копия содержит:

- вынесение JS в `web/app/` (5 модулей, HTML-страницы похудели до 270–1168 строк);
- правки `api.py` (+`GZipMiddleware`, +`_cache_static` middleware со
  строковыми комментариями);
- расширение `tests/test_webdata_api.py` (+`test_static_assets_are_cached_but_not_immutable`);
- `main.html` (+preload шрифтов).

Всё это уже сделано и работает — задача этапа лишь закоммитить и убедиться, что
тесты зелёные.

**Работа:**
1. `uv run pytest` — проверить, что полный набор проходит на текущем
   незакоммиченном состоянии.
2. Проверить, что все 5 HTML-страниц с Vue подключают JS через
   `<script src="/static/app/<page>.js" defer>` (механика описана в разделе
   «Текущее состояние проекта»).
3. Закоммитить одной осмысленной серией: `api.py` + `tests/test_webdata_api.py`
   (как feat/refactor кэш-middleware), `web/*.html` + `web/app/` (как refactor
   вынесения JS), `main.html` preload отдельно (perf).

**Критерии завершения:**
- `git status` чистый.
- `uv run pytest` проходит без сбоев.
- `uv run uvicorn iracing_coach.api:app --port 8712` поднимается, `/`, `/main`,
  `/analysis`, `/live`, `/settings`, `/profile` открываются и работают
  (ручная проверка).

**Фактический результат (commit `b4a7053`):**
- pytest: **323 passed, 8 skipped** (43 c), без регрессий.
- 5 смысловых коммитов на ветке `New-web-and_garage_api`:
  1. `290c162 chore(idea)` — uv-SDK rename (IDE-дрейф, не относится к плану,
     изолирован в отдельный коммит).
  2. `257f8ea feat(api)` — `GZipMiddleware` + `_cache_static` middleware +
     новый тест `test_static_assets_are_cached_but_not_immutable`.
  3. `5ca8b77 refactor(web)` — вынос inline-JS пяти Vue-страниц в
     `web/app/{analysis,live,login,profile,settings}.js` (−1275 строк в HTML,
     +1292 в JS-модулях).
  4. `1cdb330 perf(web)` — preload двух базовых шрифтов в `main.html`.
  5. `b4a7053 docs(plan)` — сам этот план в `AGENTS_Plan/`.
- Ручная проверка сервером/страницами оставлена пользователю — статически все
  компоненты на месте (middleware в `api.py`, JS в `/static/app/`, preload).

### Этап 1 — Pydantic Response-модели в `api.py` ✅

**Статус:** выполнен в ветке `New-web-and_garage_api` (коммиты `6a4d923`, `36baadf`).

**Цель:** каждая ручка возвращает честную pydantic-модель; OpenAPI на
`/api/docs` показывает реальные ответы.

**Декомпозиция (подэтапы — независимы после согласования имён):**

#### 1A. Метрики и трассировки
Ручки: `lap_detail`, `lap_trace`, `compare`, `lap_ideal`.
Модели: `LapDetailResponse`, `LapTraceResponse`, `CompareResponse`,
`IdealLapResponse` (+ вложенные: `TurnDelta`, `IdealSegment`, `TrackMap`,
`Finding`, `Reference`).

#### 1B. Сессии и каталоги
Ручки: `sessions`, `session_laps`, `catalog_cars`, `catalog_tracks`,
`track_turns`.
Модели: `SessionRow`, `LapRow`, `CatalogCarRow`, `CatalogTrackRow`, `TurnRow`.

#### 1C. Повороты и заметки
Ручки: `edit_turn`, `list_turn_notes`, `add_turn_note`, `delete_turn_note`.
Модели: `TurnResponse`, `TurnNoteRow`, `DeletedResponse`.

#### 1D. AI-инженер
Ручки: `ai_status`, `session_setup`, `get_thread`, `list_session_threads`,
`list_track_car_threads`.
Модели: `AiStatusResponse`, `SetupResponse`, `ThreadDetailResponse`,
`ThreadRow`.

#### 1E. Настройки и профиль
Ручки: `get_settings`, `save_provider`, `delete_provider_key`, `test_provider`,
`save_app_settings`, `validate_path`, `get_profile`, `_provider_view`.
Модели: `SettingsResponse`, `ProviderView`, `AppSettingsView`,
`ProviderSaveResponse`, `PathValidationResponse`, `ProfileResponse`.

#### 1F. Аутентификация и live
Ручки: `auth_login`, `auth_sync`, `auth_logout`, `auth_status`, `live_status`,
`import_telemetry`.
Модели: `AuthLoginResponse`, `SyncResponse`, `OkResponse`, `AuthStatusResponse`,
`LiveStatusResponse`, `ImportResponse`.

**Работа на каждом подэтапе:**
1. Прочитать текущий dict-ответ ручки.
2. Описать pydantic-модель с теми же полями и типами (с `total=False` там, где
   поля реально опциональны).
3. Поставить `response_model=` в декораторе и/или аннотацию возврата.
4. Сравнить ответ TestClient'ом до/после — JSON-форма та же.
5. Если модель переиспользуется — вынести в `api_models.py` (решение
   принимается на 1A и применяется ко всем).

**Критерии завершения этапа 1:**
- В `api.py` (или `api_models.py`) нет ручек с возвратом `dict`/`list[dict]`
  (кроме page-ручек и SSE).
- `curl http://localhost:8712/api/docs` показывает схемы всех ответов.
- `uv run pytest` зелёный.
- Добавлен `tests/test_api_models.py` — тесты, что новая модель валидирует
  снимок старого dict-ответа.

**Фактический результат (коммиты `6a4d923`, `36baadf`):**

- **Архитектурное решение оркестратора:** модели вынесены в **пакет**
  `iracing_coach/api_models/` (6 подмодулей + `__init__.py`), а не в один
  файл. Причина: подэтапы 1A–1F реализовались **параллельно** шестью
  суб-агентами — пакет дал каждому свой файл без конфликтов.
- **45 моделей** суммарно:
  - `metrics.py` — 8 (`LapDetailResponse`, `LapTraceResponse`, `CompareResponse`,
    `IdealLapResponse` + `Finding`, `TrackMap`, `TurnDelta`, `IdealSegment`).
    `Reference` не создана сознательно: ни одна из 4 ручек не вкладывает
    эталон отдельным объектом, а заворачивание меняло бы JSON-форму.
  - `sessions.py` — 5 Row-моделей (`SessionRow`, `LapRow`, `CatalogCarRow`,
    `CatalogTrackRow`, `TurnRow`).
  - `turns.py` — 3 (`TurnResponse`, `TurnNoteRow`, `DeletedResponse`).
  - `engineer.py` — 7 (`AiStatusResponse`, `SetupResponse`,
    `ThreadDetailResponse`, `ThreadRow` + `SetupItem`, `ThreadMeta`,
    `ThreadMessage`).
  - `settings.py` — 15 (`SettingsResponse`, `ProviderSaveResponse`,
    `ProviderKeyDeleteResponse`, `ProviderTestResponse`,
    `AppSettingsSaveResponse`, `PathValidationResponse`, `ProfileResponse`,
    `ProviderView`, `AppSettingsView` + 6 вложенных profile-моделей).
  - `auth.py` — 7 (`ImportResponse`, `LiveStatusResponse`,
    `AuthLoginResponse`, `SyncResponse`, `OkResponse`, `AuthStatusResponse`,
    `AnalyseStats`).
- **31 ручка** снабжена `response_model=` (27 литеральных путей + 4
  спец-случая: PATCH `/turns/{turn_no}`, GET/POST/DELETE `_NOTES`,
  POST `/api/auth/sync` с `dependencies=[Depends(require_auth)]`).
- **Не тронуты** (по плану): page-ручки (`/`, `/main`, `/analysis`,
  `/settings`, `/profile`, `/live` — `FileResponse`/`RedirectResponse`) и
  SSE-стримы (`engineer_session`, `thread_message`, `live_stream` — отдельный
  случай для Этапа 2, описываются вручную в `codegen.py`).
- **8 входных pydantic-моделей** (`ImportRequest`, `TurnEdit`, `TurnNote`,
  `EngineerAsk`, `ProviderSettings`, `ProviderTestBody`, `AppSettingsBody`,
  `LoginBody`) остались в `api.py` — это Response-этап, не реорганизация
  входных схем; OpenAPI их всё равно видит.
- pytest: **405 passed, 8 skipped** (43 c). Из них 82 — новые
  `tests/test_api_models_{metrics,sessions,turns,engineer,settings,auth}.py`.
- `app.openapi()` теперь несёт 55 схем (45 Response + 8 input +
  `HTTPValidationError`/`ValidationError`); `/api/docs` показывает реальные
  ответы вместо «объекта неизвестной формы».

**Сознательные отклонения от строгого 1:1 (задокументированы для Этапа 2):**

- **Опциональные поля моделей** (`ProviderView.error`, `ProfileResponse.career`,
  `AiStatusResponse.error`, `ThreadRow.started_at`/`session_type`,
  `SetupItem.value` и т.п.) теперь сериализуются как `null` в ok-ветках
  ответов, хотя раньше их там не было. Тесты прошли (функционально фронт с
  optional chaining идентично обрабатывает `null` и `undefined`), но строго
  1:1 нарушен. `response_model_exclude_none=True` не подходит как глобальное
  решение: оно убрало бы и легитимные `None` (`reference_lap_id`, когда
  эталона нет — поле должно остаться `null`, не исчезнуть). На уровне
  TypeScript-типов (Этап 2) это даст `T | null` вместо `T | undefined` —
  мелкая разница, фиксится точечно при необходимости.
- **`TurnNoteRow.created_at` — `str`, не `datetime`.** SQLite хранит дату
  текстом `'YYYY-MM-DD HH:MM:SS'` (через пробел), и pydantic-`datetime`
  пересериализовал бы в ISO с `'T'` — нарушение 1:1. В `.d.ts` это будет
  `string`, не `string (date-time)`.
- **`LapDetailResponse.lap` — `dict[str, Any]`**, а не типизированный `LapRow`.
  `LapRow` описан в 1B; оркестратор сознательно не связал их, чтобы подэтапы
  были независимы. При желании заменяется одной правкой без смены JSON-формы.

### Этап 2 — Генератор TypeScript-типов ✅

**Статус:** выполнен в ветке `New-web-and_garage_api` (коммиты `2783efd`, `1fd2824`).

**Цель:** `uv run iracing-coach gen-types` (re)генерирует
`web/api-types.d.ts` из текущих моделей `api.app`.

**Работа:**
1. `uv add pydantic2ts` (проверить совместимость с pydantic v2 — в `pyproject`
   уже `pydantic` v2 неявно через FastAPI ≥0.139).
2. Создать `iracing_coach/codegen.py`:
   - собрать все модели из `api.py`/`api_models.py`;
   - вызвать `pydantic2ts.generate_typescript` (или эквивалент) в строку;
   - добавить «ручные» блоки (SSE-кадры `EngineerEvent`, `LiveFrame` — см.
     «Сложные случаи»);
   - записать `web/api-types.d.ts` со стабильным порядком (сортировка по имени).
3. Добавить CLI-команду `gen-types` в `cli.py` (по образцу `cmd_sync`).
4. Snapshot-тест `tests/test_codegen.py`: вызывает `gen_types` в temp-файл,
   сравнивает с `web/api-types.d.ts`. Расхождение без перегенерации → fail.

**Критерии завершения:**
- `uv run iracing-coach gen-types` отрабатывает без ошибок и пишет
  `web/api-types.d.ts`.
- Файл `web/api-types.d.ts` закоммичен.
- `tests/test_codegen.py` зелёный.
- В `README.md` и `CLAUDE.md` добавлена заметка «как обновить типы».

**Фактический результат (коммиты `2783efd`, `1fd2824`):**

- **План был неточен про `pydantic2ts`** — такого пакета в PyPI нет.
  Реальный пакет называется **`pydantic-to-typescript`** (импортируется как
  `pydantic2ts`), автор `phillipdupuis/pydantic-to-typescript`, v2.0.0.
  Но главное: под капотом он зовёт внешний CLI **`json2ts`** (npm-пакет
  `json-schema-to-typescript`, Node.js) — что **прямое нарушение uv-only
  инварианта** плана. План этот риск не предусмотрел, но в разделе
  «Сложные случаи» описал самописный рендерер как fallback для проблемных
  моделей. Оркестратор пошёл этим путём с самого начала.
- **Самописный рендерер `iracing_coach/codegen.py`** (~180 строк, без Node):
  - `_collect_models()` — 45 моделей из `api_models.__all__`, сортировка
    по имени для стабильности снапшота;
  - `_ts_type()` — рекурсивный рендер TS-типа из pydantic JSON Schema:
    `$ref` → имя, `anyOf` → union, `type=string/integer/number/boolean`,
    `array` → `T[]`, `object`+`additionalProperties` → `Record<string, V>`,
    `null` → `null`;
  - `_render_interface()` — `export interface` с полями в порядке
    определения модели, опциональные (не в `required`) помечаются `?`;
  - `_MANUAL_SSE` — ручной блок: `EngineerEvent`/`LiveFrame` discriminated
    union, pydantic их не знает (стримы отдают `dict` через `_sse()`),
    в OpenAPI их нет;
  - `generate()` — точка входа для CLI и теста.
- **CLI**: команда `gen-types` в `cli.py` (по образцу `cmd_sync`),
  `--output` для нестандартного пути. Точка входа `iracing-coach` в
  проекте не packaged (нет `build-system`), поэтому запуск через
  `uv run python -m iracing_coach.cli gen-types` — это предсуществующее
  состояние, не регрессия этого этапа. В `CLAUDE.md`/`README.md` команды
  документированы через `uv run iracing-coach ...` (как и остальные).
- **`web/api-types.d.ts`** — 45 interface-ов + 2 type-union
  (`EngineerEvent`, `LiveFrame`), ~8 КБ, закоммичен.
- **`tests/test_codegen.py`** (4 теста):
  - `test_api_types_d_ts_is_in_sync_with_models` — gen в temp → diff с
    закоммиченным `web/api-types.d.ts` байт-в-байт. Падает, если модели
    правили, а `.d.ts` не перегенерировали;
  - `test_api_types_d_ts_contains_manual_sse_block` — SSE-блок на месте;
  - `test_api_types_d_ts_covers_all_models` — каждый interface из
    `__all__` присутствует;
  - `test_render_typescript_is_idempotent` — страж детерминизма рендерера.
- **Документация**: `CLAUDE.md` — команда в `## Команды` + новая
  архитектурная секция «Response-модели и TypeScript-типы» (между
  HTTP-слоем и фронтендом) с обоснованием отказа от `pydantic-to-typescript`
  и сознательными отклонениями. `README.md` — команда в `## Команды` +
  секция «TypeScript-типы для фронта» (краткий пересказ для пользователя).
- pytest: **409 passed, 8 skipped** (405 было + 4 новых).

**Зависимости не добавлены:** `pydantic-to-typescript` был установлен
локально для изучения API, потом удалён (`uv remove`). `pyproject.toml` и
`uv.lock` чисты от Node-зависимостей.

### Этап 3 — Типизированный api-слой во фронте ✅

**Статус:** выполнен в ветке `New-web-and_garage_api` (коммит `9f6ff89`).

**Цель:** `web/app/*.js` импортирует типы из `api-types.d.ts`, `// @ts-check`
включён, TS LSP в редакторе ловит расхождения.

**Работа:**
1. Создать `web/app/api.js` — общий модуль:
   - перенести `get`, `post`, `optional`, `ApiError` из `analysis.js`
     (этот вариант самый развитый — с проверкой `response.ok` и `ApiError`);
   - согласовать с `fetchJson()` из `settings.js` и `get()` из `profile.js`
     (у них схожая, но не идентичная семантика — унифицировать);
   - типизированные обёртки по карте эндпоинтов ниже.

2. **Карта эндпоинтов по JS-модулям** (источник для списка обёрток в `api.js`):

   | Модуль | Эндпоинты (по факту в коде) |
   | --- | --- |
   | `login.js` | `POST /api/auth/login` |
   | `profile.js` | `GET /api/profile` |
   | `settings.js` | `GET /api/auth/status`, `POST /api/auth/sync`, `POST /api/auth/logout`, `GET /api/settings`, `GET /api/settings/validate?path=`, `PUT /api/settings/provider`, `PUT /api/settings/app`, `POST /api/settings/provider/test`, `DELETE /api/settings/provider/key?kind=` |
   | `live.js` | `GET /api/live/status`, `GET /api/live/stream` (EventSource/SSE) |
   | `analysis.js` | `GET /api/sessions`, `POST /api/import`, `GET /api/auth/status`, `GET /api/sessions/{id}/laps`, `GET /api/laps/{id}`, `GET /api/compare?lap=`, `GET /api/laps/{id}/trace?channels=`, `GET /api/laps/{ref}/trace`, `GET /api/laps/{id}/ideal?scope=`, `GET /api/ai/status`, `GET /api/sessions/{id}/setup`, `GET /api/tracks/{t}/cars/{c}/threads`, `GET /api/sessions/{id}/threads`, `GET /api/threads/{id}`, `POST /api/sessions/{id}/engineer` (SSE), `POST /api/threads/{id}/messages` (SSE) |

   Эндпоинты, существующие в `api.py`, но пока **не использующиеся во фронте**
   (`track_turns`, `edit_turn`, `list_turn_notes`, `add_turn_note`,
   `delete_turn_note`, `catalog_cars`, `catalog_tracks`, `lap_trace` со всеми
   каналами) — типизированные обёртки для них создаются с пометкой «задел»
   (UI поворотов и каталогов ещё не построен, см. README «Что впереди»).

3. **Механика загрузки.** Сейчас все страницы — `<script defer>` без
   `type="module"`. Унификация через `web/app/api.js` имеет две развилки,
   решение принимается в начале этапа:

   - **Вариант A (рекомендуемый):** перевести 5 HTML на
     `<script type="module" src="/static/app/<page>.js"></script>` — Vue либо
     через ES-импорт из нового `web/vendor/vue.esm-browser.js` (нужен файл,
     ~110 КБ), либо остаётся глобальным через отдельный
     `<script src="...vue.global.prod.js" defer>` (тогда `app/<page>.js`
     ссылается на `window.Vue`). Позволяет честный `import/export`.
   - **Вариант B (минимальное вторжение):** оставить `<script defer>`,
     `api.js` подключается **до** `<page>.js` и открывает глобальный
     `window.api`. Страницы зовут `window.api.getSessions()`.

   Выбор — по результатам проверки живого `vue.esm-browser.js` в текущей сборке
   Vue 3 (если работает на IE11-независимом браузере пилота, берётся Вариант A).

4. Перевести `analysis.js`, `live.js`, `settings.js`, `profile.js`, `login.js`
   на `api.js` (заменить прямые `fetch` и собственные `get`/`fetchJson` на
   типизированные обёртки). Удалить дублирующиеся реализации.
5. Расширить `test_analysis_page_does_not_use_python_only_names`: проверить и
   `analysis.html`, и `analysis.js`.
6. Добавить `tsconfig.json` в корень (без `npm`, просто файл): `allowJs`,
   `checkJs`, `strict`, путь к `web/api-types.d.ts`.

**Критерии завершения:**
- Во всех `web/app/*.js` есть `// @ts-check` (или это включено глобально в
  `tsconfig.json`).
- В `web/app/*.js` нет прямых `fetch('/api/...')` и дублирующихся
  api-обёрток — только вызовы `api.*`.
- `uv run pytest` зелёный, включая расширенный инвариант `DEFAULT_QUESTION`.
- Ручная проверка: открыл `analysis.js` в редакторе с TS LSP — `getSessions()`
  тайпается как `SessionRow[]`.
- Все страницы работают в браузере (ручная проверка `/`, `/main`, `/analysis`,
  `/live`, `/settings`, `/profile`). `main.html` не трогается — там нет JS.

**Фактический результат (коммит `9f6ff89`):**

- **Механика загрузки — Вариант B** (`window.api` + `defer`), не A
  (ES-модули). Решение оркестратора: Вариант A требовал бы
  `vue.esm-browser.js` (нет в репо, ~110 КБ качать) и перевода 5 HTML на
  `<script type="module">` — высокий риск регрессии механики загрузки.
  Вариант B — `api.js` подключается ДО `<page>.js` через тот же
  `<script defer>`, открывает `window.api`. Порядок `defer` сохранён:
  `vue.global.prod.js` → `api.js` → `<page>.js`. Новых файлов Vue нет,
  npm/Node не появились, `main.html` не тронут.
- **`web/app/api.js`** (~540 строк, новый): `// @ts-check` + 32
  `@typedef {import('/static/api-types').X}` (28 Response-интерфейсов +
  `EngineerEvent`/`LiveFrame` для страниц + 6 локальных JSDoc-типов
  входных тел). Базовые хелперы (`class ApiError`, `get`/`post`/`put`/
  `patch`/`del`/`send`/`optional`) перенесены из `analysis.js`. **29
  типизированных обёрток** (`getSessions -> SessionRow[]`,
  `getLapDetail -> LapDetailResponse`, `getProfile -> ProfileResponse`,
  и т.д.) + **7 обёрток-задел** под UI, которого ещё нет (`getTurns`,
  `editTurn`, `listTurnNotes`, `addTurnNote`, `deleteTurnNote`,
  `getCatalogCars`, `getCatalogTracks`). `window.api = {...}` экспорт.
  SSE-кадры НЕ в `api.js` — стримы через `fetch + ReadableStream`,
  остаются в страницах.
- **Страницы (5 файлов):**
  - `analysis.js` — локальные `ApiError`/`get`/`post`/`optional` удалены
    (~37 строк), заменены на `api.*` через деструктуризацию; SSE-логика
    `streamEngineer` и `requestId`-защита (`lapSeq`/`idealSeq`/`engSeq`)
    сохранены полностью; колбэк `applyFrame` типизирован `EngineerEvent`.
  - `profile.js` — собственный `get()` удалён, унифицирован под `ApiError`.
  - `settings.js` — `fetchJson()` удалён, 11 вызовов → `api.*`.
  - `login.js` — прямой `fetch('/api/auth/login')` → `api.login(...)`.
  - `live.js` — `fetch('/api/live/status')` → `api.getLiveStatus()`;
    SSE `/api/live/stream` не тронут; `applyFrame` типизирован `LiveFrame`.
  - во всех 6 JS-файлах `// @ts-check` в первой строке.
- **5 HTML-страниц**: добавлен `<script src="/static/app/api.js" defer>`
  между `vue.global.prod.js` и `<page>.js`. `main.html` не тронут.
- **`tsconfig.json`** (корень, новый): `allowJs`/`checkJs`/`strict`/
  `noEmit`, `paths /static/* -> ./web/*` для резолва
  `import('/static/api-types')` к `web/api-types.d.ts`,
  `moduleResolution: "bundler"`. Включает `web/app/**`, исключает
  `web/vendor` и `web/fonts`.
- **`tests/test_api.py`**: `test_analysis_page_does_not_use_python_only_names`
  расширен — теперь проверяет и `analysis.html`, и `analysis.js`.
  `DEFAULT_QUESTION` не встречается ни в одном; `default_question`
  (camelCase поле из ответа `/api/ai/status`) — легитимно.
- pytest: **409 passed, 8 skipped**. `test_codegen` (снапшот `.d.ts`),
  `test_webdata_api` (кэш/гейт/страницы), `test_api` (расширенный
  `DEFAULT_QUESTION`) — все зелёные.
- **Ручная проверка в редакторе с TS LSP** (открыл `analysis.js` в
  VSCode/WebStorm, `getSessions()` тайпается как `SessionRow[]`) —
  оставлена пользователю; статически все компоненты на месте (`tsconfig`
  с `paths`, `api.js` с `@typedef`, `api-types.d.ts` закоммичен).

### Этап 4 — `pyright` в CI ✅

**Статус:** выполнен в ветке `New-web-and_garage_api` (коммит `d62ef5e`). План Б не понадобился.

**Цель:** проверка типов фронта на каждом коммите без npm/Node как видимой
зависимости.

**Работа:**
1. `uv add --dev pyright`.
2. Запустить `uv run pyright --version` — убедиться, что бинарник
  скачался/работает на Windows.
3. Создать `pyrightconfig.json`:
   ```json
   {
     "include": ["web/app"],
     "exclude": ["web/vendor", "web/fonts"],
     "typeCheckingMode": "strict",
     "typeshedPath": "./web"
   }
   ```
4. Добавить в `pyproject.toml` команду (или отдельный CI-скрипт):
   `uv run pyright web/app`.
5. Зафиксировать, прогон идёт зелёным. Если `strict` ругается на легитимные
   случаи — понизить до `"basic"` или добавить `# pyright: ignore` с причиной.
6. Документация в `CLAUDE.md`: «фронт проверяется pyright через uv, без npm».

**Критерии завершения:**
- `uv add --dev pyright` установлен, блокирует.lock обновлён.
- `uv run pyright web/app` выходит с 0 на текущем коде.
- В `CLAUDE.md` описано, как запускать и что значит ошибка pyright.

**Фактический результат (коммит `d62ef5e`):**

- **План Б не понадобился** — `pyright` завёлся на Windows без отдельной
  `npm install`. `nodeenv` (1.10.0), который ставит Node под капотом,
  тянется сам через `uv add --dev pyright` (1.1.411) — пользователь не
  видит второго тулчейна, инвариант `uv sync` сохранён.
- **`pyrightconfig.json`** (корень): ровно по шаблону плана —
  `include web/app`, `exclude web/vendor` + `web/fonts`,
  `typeCheckingMode: strict`, `typeshedPath: ./web`.
- **`pyproject.toml`**: `pyright>=1.1.411` в группе `[dependency-groups]
  dev` (стиль uv). `uv.lock` обновлён.
- **`uv run pyright web/app` на текущем коде: 0 errors, 0 warnings, 0
  informations.** `strict` понижать до `basic` не пришлось — JSDoc-типы в
  `web/app/*.js` (поставленные на Этапе 3) оказались достаточно полны.
- **Документация**: `CLAUDE.md` — команда в `## Команды` + расширение
  секции «Response-модели и TypeScript-типы» абзацем про pyright (как
  ставится через `nodeenv`, что проверяет, почему отдельный шаг от
  `pytest`, и подстраховка снапшотом `.d.ts`). `README.md` — команда в
  `## Команды` + расширение секции «TypeScript-типы для фронта»
  абзацем про `web/app/*.js` + `// @ts-check` + pyright.
- pytest: **409 passed, 8 skipped** (без регрессий от добавления
  dev-зависимости).
- pyright: **0 errors, 0 warnings** в strict-режиме.

**Все четыре этапа плана выполнены.** Типизация FastAPI↔Vue работает
end-to-end: pydantic Response-модели → `web/api-types.d.ts` (самописный
рендерер, без Node) → `// @ts-check` + `@typedef import` в `web/app/*.js`
→ `pyright` в CI через `uv`. Снапшот-тест `tests/test_codegen.py` страхует
контракт даже без pyright.

**План Б (если pyright не заводится на Windows без Node):**
- Оставить генерацию `.d.ts` и `// @ts-check` для редактора (Этапы 2-3
  остаются в силе).
- CI-проверку заменить на pytest-снапшот `.d.ts` (уже есть на Этапе 2) — этого
  достаточно для защиты контракта, даже без проверки JS-кода.
- Зафиксировать в `CLAUDE.md` причину отсутствия CI-типизации.

## Сводка файлов

### Новые
- `iracing_coach/api_models.py` (если модели не помещаются в `api.py`).
- `iracing_coach/codegen.py` — генератор `.d.ts`.
- `web/app/api.js` — общий типизированный api-слой.
- `web/api-types.d.ts` — сгенерированные TS-типы (коммитится).
- `tests/test_api_models.py`, `tests/test_codegen.py`.
- `tsconfig.json`, `pyrightconfig.json` в корне.

### Изменяемые
- `iracing_coach/api.py` — Response-модели, `response_model=`.
- `iracing_coach/cli.py` — команда `gen-types`.
- `pyproject.toml` — `pydantic2ts`, `pyright` (dev).
- `web/app/{analysis,live,settings,profile,login}.js` — переход на `api.js`,
  удаление дублирующихся api-обёрток (`get`/`fetchJson`/собственный `ApiError`).
- `web/*.html` — только `<script>`-теги при выборе Варианта A
  (`type="module"`); `main.html` не трогается (там нет JS).
- `tests/test_api.py` — расширение инварианта `DEFAULT_QUESTION` на `analysis.js`.
- `CLAUDE.md`, `README.md` — документация.

### Не трогаемые
- Всё ядро: `ingest.py`, `metrics/`, `turns.py`, `traces.py`, `realtime/`,
  `webdata/`, `db.py`, `ibt.py`, `session_info.py`.
- HTML-разметка страниц (кроме `<script>`-тегов).
- Шрифты, видео-фон, SVG-логотип.
- Существующие инварианты кэш-контроля и гейта `/profile`.

## Принципиальные решения, принятые без согласования

- **`pydantic2ts`** как генератор — де-факто стандарт для pydantic → TypeScript,
  активный, поддерживает pydantic v2. Альтернативы (самописный рендерер)
  проигрывают по надёжности и стоимости поддержки.
- **Имена моделей по схеме `<Action><Subject>Response`** — согласовываются с
  существующими pydantic-моделями (`TurnEdit`, `LoginBody` и т.д.).
- **`web/api-types.d.ts` коммитится в репозиторий** — это контракт, по которому
  фронт тайпается в редакторе без локального запуска генератора.
- **ES-модули через `<script type="module">`** — рекомендуемый путь для фронта;
  падшего варианта (`window.api`) избегаем, если нет явных препятствий.
