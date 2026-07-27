// @ts-check
/**
 * Единый типизированный api-слой для Vue-фронта.
 *
 * Подключается через `<script defer>` ДО страниц (после
 * `vue.global.prod.js`), открывает `window.api`. Механика загрузки не
 * меняется (Вариант B плана): `defer` без `type="module"`, глобальный
 * `Vue` уже определён к запуску страниц.
 *
 * Типы Response-моделей импортируются из `/static/api-types.d.ts` через
 * JSDoc `@typedef {import('/static/api-types').X}` — TS LSP редактора
 * резолвит путь по `tsconfig.json` (`paths: { "/static/*": ["./web/*"] }`).
 *
 * SSE-стримы (`/api/live/stream`, `/api/sessions/{id}/engineer`,
 * `/api/threads/{id}/messages`) здесь НЕ типизированы — они читаются через
 * `fetch + ReadableStream` в страницах (`live.js`, `analysis.js`). Кадры
 * стримов типизируются локально в страницах через
 * `@typedef {import('/static/api-types').LiveFrame}` и
 * `@typedef {import('/static/api-types').EngineerEvent}`.
 */

/* eslint-disable */

// -- Response-типы из /static/api-types.d.ts --------------------------------

/**
 * @typedef {import('/static/api-types').SessionRow} SessionRow
 * @typedef {import('/static/api-types').LapRow} LapRow
 * @typedef {import('/static/api-types').LapDetailResponse} LapDetailResponse
 * @typedef {import('/static/api-types').LapTraceResponse} LapTraceResponse
 * @typedef {import('/static/api-types').CompareResponse} CompareResponse
 * @typedef {import('/static/api-types').IdealLapResponse} IdealLapResponse
 * @typedef {import('/static/api-types').AiStatusResponse} AiStatusResponse
 * @typedef {import('/static/api-types').SetupResponse} SetupResponse
 * @typedef {import('/static/api-types').ThreadRow} ThreadRow
 * @typedef {import('/static/api-types').ThreadDetailResponse} ThreadDetailResponse
 * @typedef {import('/static/api-types').SettingsResponse} SettingsResponse
 * @typedef {import('/static/api-types').ProfileResponse} ProfileResponse
 * @typedef {import('/static/api-types').AuthLoginResponse} AuthLoginResponse
 * @typedef {import('/static/api-types').SyncResponse} SyncResponse
 * @typedef {import('/static/api-types').OkResponse} OkResponse
 * @typedef {import('/static/api-types').AuthStatusResponse} AuthStatusResponse
 * @typedef {import('/static/api-types').ImportResponse} ImportResponse
 * @typedef {import('/static/api-types').LiveStatusResponse} LiveStatusResponse
 * @typedef {import('/static/api-types').PathValidationResponse} PathValidationResponse
 * @typedef {import('/static/api-types').ProviderSaveResponse} ProviderSaveResponse
 * @typedef {import('/static/api-types').ProviderKeyDeleteResponse} ProviderKeyDeleteResponse
 * @typedef {import('/static/api-types').ProviderTestResponse} ProviderTestResponse
 * @typedef {import('/static/api-types').AppSettingsSaveResponse} AppSettingsSaveResponse
 * @typedef {import('/static/api-types').TurnResponse} TurnResponse
 * @typedef {import('/static/api-types').TurnNoteRow} TurnNoteRow
 * @typedef {import('/static/api-types').DeletedResponse} DeletedResponse
 * @typedef {import('/static/api-types').CatalogCarRow} CatalogCarRow
 * @typedef {import('/static/api-types').CatalogTrackRow} CatalogTrackRow
 * @typedef {import('/static/api-types').TurnRow} TurnRow
 * @typedef {import('/static/api-types').Garage61AuthorizeResponse} Garage61AuthorizeResponse
 * @typedef {import('/static/api-types').Garage61StatusResponse} Garage61StatusResponse
 */

// -- Входные тела (нет в api-types.d.ts — описываем локально) ---------------
// api-types.d.ts содержит только Response-модели; тела запросов (LoginBody,
// ProviderSettings и т.д.) живут в api.py и в OpenAPI, но не в .d.ts.
// Описываем их здесь JSDoc-типами для типизации обёрток.

/**
 * @typedef {Object} LoginBody
 * @property {string} email
 * @property {string} password
 * @property {string} client_id
 * @property {string} client_secret
 */

/**
 * @typedef {Object} ProviderSettingsBody
 * @property {string} kind
 * @property {string} model
 * @property {string | null} [api_key]
 * @property {string} [base_url]
 * @property {number} [max_tool_rounds]
 */

/**
 * @typedef {Object} ProviderTestBody
 * @property {string} kind
 * @property {string} model
 * @property {string | null} [api_key]
 * @property {string} [base_url]
 */

/**
 * @typedef {Object} AppSettingsBody
 * @property {string} [telemetry_dir]
 * @property {string} [setups_dir]
 * @property {string} [iracing_install]
 * @property {string} [default_ideal_scope]
 * @property {boolean} [auto_analyse]
 */

/**
 * @typedef {Object} ImportRequestBody
 * @property {string} [path]
 * @property {boolean} [force_analyse]
 */

/**
 * @typedef {Object} TurnEditBody
 * @property {number} [start_pct]
 * @property {number} [apex_pct]
 * @property {number} [end_pct]
 * @property {string} [direction]
 */

// -- Базовые HTTP-хелперы ----------------------------------------------------

/**
 * Ошибка API: несёт HTTP-статус, чтобы `optional()` отличала законный 404
 * (нет эталона, нет чистых кругов) от поломки. Проверять `response.ok`
 * обязательно: у ошибки FastAPI тело — тоже JSON (`{"detail": …}`), и без
 * проверки оно уезжает дальше как данные. Именно так расхождение схемы базы
 * однажды доехало до экрана в виде «нет эталона».
 */
class ApiError extends Error {
  /**
   * @param {number} status HTTP-статус ответа.
   * @param {string} detail Сообщение об ошибке из `body.detail` или `statusText`.
   */
  constructor(status, detail) {
    super(detail);
    this.status = status;
  }
}

/**
 * GET-запрос с обязательной проверкой `response.ok`.
 * @param {string} url
 * @returns {Promise<any>}
 */
async function get(url) {
  const response = await fetch(url);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, body?.detail ?? response.statusText);
  return body;
}

/**
 * Общий отправщик для POST/PUT/PATCH/DELETE: JSON-тело + проверка `response.ok`.
 * @param {string} url
 * @param {string} method
 * @param {any} [data]
 * @returns {Promise<any>}
 */
async function send(url, method, data) {
  const response = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: data ? JSON.stringify(data) : undefined,
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, body?.detail ?? response.statusText);
  return body;
}

/**
 * POST-запрос с JSON-телом.
 * @param {string} url
 * @param {any} [data]
 * @returns {Promise<any>}
 */
async function post(url, data) {
  return send(url, "POST", data);
}

/**
 * PUT-запрос с JSON-телом.
 * @param {string} url
 * @param {any} [data]
 * @returns {Promise<any>}
 */
async function put(url, data) {
  return send(url, "PUT", data);
}

/**
 * PATCH-запрос с JSON-телом.
 * @param {string} url
 * @param {any} [data]
 * @returns {Promise<any>}
 */
async function patch(url, data) {
  return send(url, "PATCH", data);
}

/**
 * DELETE-запрос (без тела).
 * @param {string} url
 * @returns {Promise<any>}
 */
async function del(url) {
  return send(url, "DELETE", undefined);
}

/**
 * 404 → `null`, остальное → `throw ApiError`. Законное отсутствие данных
 * (нет эталона, нет чистых кругов для идеала) не должно выглядеть как
 * поломка — всё остальное показывается баннером, молча гасить нельзя.
 * @template T
 * @param {Promise<T>} request
 * @returns {Promise<T | null>}
 */
function optional(request) {
  return request.catch((error) => {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  });
}

// -- Типизированные обёртки: сессии и круги ----------------------------------

/**
 * Список сессий.
 * @returns {Promise<SessionRow[]>}
 */
async function getSessions() {
  return get("/api/sessions");
}

/**
 * Импорт телеметрии из папки. Без `body` — дефолтная папка iRacing.
 * @param {ImportRequestBody} [body]
 * @returns {Promise<ImportResponse>}
 */
async function importTelemetry(body) {
  return post("/api/import", body);
}

/**
 * Круги сессии.
 * @param {number} sessionId
 * @returns {Promise<LapRow[]>}
 */
async function getSessionLaps(sessionId) {
  return get(`/api/sessions/${sessionId}/laps`);
}

/**
 * Детали круга: метрики, подсказки, карта трассы.
 * @param {number} lapId
 * @returns {Promise<LapDetailResponse>}
 */
async function getLapDetail(lapId) {
  return get(`/api/laps/${lapId}`);
}

/**
 * Трассировка круга по каналам. `channels` — запятая-разделённые имена.
 * @param {number} lapId
 * @param {string} [channels]
 * @returns {Promise<LapTraceResponse>}
 */
async function getLapTrace(lapId, channels) {
  const q = channels ? `?channels=${encodeURIComponent(channels)}` : "";
  return get(`/api/laps/${lapId}/trace${q}`);
}

/**
 * Дельта круга к эталону: кривая по дистанции и разложение по поворотам.
 *
 * `reference` выбирает эталон: число (id круга), `"best"` (локальный лучший,
 * дефолт бэкенда) или `"community"` (внешний круг Garage61). Без аргумента —
 * бэкенд дефолтит к `best`.
 * @param {number} lapId
 * @param {number | "best" | "community"} [reference]
 * @returns {Promise<CompareResponse>}
 */
async function getCompare(lapId, reference) {
  const q = reference != null
    ? `?lap=${lapId}&reference=${reference}`
    : `?lap=${lapId}`;
  return get(`/api/compare${q}`);
}

/**
 * Идеальный круг: лучшие участки чистых кругов связки трасса+машина.
 *
 * `includeCommunity=false` явно исключает community-сегменты Garage61 (по
 * умолчанию бэкенд включает их для `scope=all`; `scope=session` игнорирует
 * флаг — community всегда только кросс-сессионные).
 * @param {number} lapId
 * @param {string} [scope]
 * @param {boolean} [includeCommunity]
 * @returns {Promise<IdealLapResponse>}
 */
async function getIdealLap(lapId, scope, includeCommunity) {
  const s = scope || "all";
  let q = `?scope=${encodeURIComponent(s)}`;
  if (includeCommunity === false) q += "&include_community=false";
  return get(`/api/laps/${lapId}/ideal${q}`);
}

// -- Типизированные обёртки: AI-инженер -------------------------------------

/**
 * Статус AI-провайдера и дефолтный вопрос.
 * @returns {Promise<AiStatusResponse>}
 */
async function getAiStatus() {
  return get("/api/ai/status");
}

/**
 * Сетап машины сессии (разбор .sto-файла).
 * @param {number} sessionId
 * @returns {Promise<SetupResponse>}
 */
async function getSessionSetup(sessionId) {
  return get(`/api/sessions/${sessionId}/setup`);
}

/**
 * Треды связки трасса+машина (кросс-сессионная история инженера).
 * @param {number} trackId
 * @param {number} carId
 * @returns {Promise<ThreadRow[]>}
 */
async function getTrackCarThreads(trackId, carId) {
  return get(`/api/tracks/${trackId}/cars/${carId}/threads`);
}

/**
 * Треды сессии.
 * @param {number} sessionId
 * @returns {Promise<ThreadRow[]>}
 */
async function getSessionThreads(sessionId) {
  return get(`/api/sessions/${sessionId}/threads`);
}

/**
 * Тред с историей сообщений.
 * @param {number} threadId
 * @returns {Promise<ThreadDetailResponse>}
 */
async function getThread(threadId) {
  return get(`/api/threads/${threadId}`);
}

// -- Типизированные обёртки: аутентификация ---------------------------------

/**
 * Состояние входа: что рисовать (логин / дашборд / офлайн-баннер).
 * @returns {Promise<AuthStatusResponse>}
 */
async function getAuthStatus() {
  return get("/api/auth/status");
}

/**
 * Живой вход в iRacing (OAuth2). Успех — фоновый sync + `{ok:true}`.
 * @param {string} email
 * @param {string} password
 * @param {string} clientId
 * @param {string} clientSecret
 * @returns {Promise<AuthLoginResponse>}
 */
async function login(email, password, clientId, clientSecret) {
  return post("/api/auth/login", {
    email,
    password,
    client_id: clientId,
    client_secret: clientSecret,
  });
}

/**
 * Ручная синхронизация из настроек. Офлайн — 503.
 * @returns {Promise<SyncResponse>}
 */
async function authSync() {
  return post("/api/auth/sync");
}

/**
 * Выход: чистит keyring, email и состояние процесса.
 * @returns {Promise<OkResponse>}
 */
async function logout() {
  return post("/api/auth/logout");
}

// -- Типизированные обёртки: Garage61 ----------------------------------------

/**
 * Состояние входа в Garage61: что рисовать (кнопка «Войти» / «Выйти»).
 * @returns {Promise<Garage61StatusResponse>}
 */
async function getGarage61Status() {
  return get("/api/garage61/status");
}

/**
 * Старт OAuth-танца Garage61: возвращает URL, на который уходит браузер пилота.
 * Callback Garage61 редиректнет обратно на /settings.
 * @returns {Promise<Garage61AuthorizeResponse>}
 */
async function garage61Authorize() {
  return get("/api/garage61/authorize");
}

/**
 * Выход из Garage61: отзывает локальный токен, не трогая iRacing-учётку.
 * @returns {Promise<OkResponse>}
 */
async function garage61Logout() {
  return post("/api/garage61/logout");
}

// -- Типизированные обёртки: настройки --------------------------------------

/**
 * Всё для страницы настроек: провайдер, пути, их валидность.
 * @returns {Promise<SettingsResponse>}
 */
async function getSettings() {
  return get("/api/settings");
}

/**
 * Живая проверка пути: существует ли папка и сколько в ней `.ibt`.
 * @param {string} path
 * @returns {Promise<PathValidationResponse>}
 */
async function validatePath(path) {
  return get(`/api/settings/validate?path=${encodeURIComponent(path)}`);
}

/**
 * Записать ai.toml (провайдер). Пустой `api_key` не трогает сохранённый ключ.
 * @param {ProviderSettingsBody} body
 * @returns {Promise<ProviderSaveResponse>}
 */
async function saveProvider(body) {
  return put("/api/settings/provider", body);
}

/**
 * Сохранить пути и предпочтения дашборда.
 * @param {AppSettingsBody} body
 * @returns {Promise<AppSettingsSaveResponse>}
 */
async function saveAppSettings(body) {
  return put("/api/settings/app", body);
}

/**
 * Живой запрос к провайдеру с текущими полями формы, до Save.
 * @param {ProviderTestBody} body
 * @returns {Promise<ProviderTestResponse>}
 */
async function testProvider(body) {
  return post("/api/settings/provider/test", body);
}

/**
 * Стереть сохранённый ключ провайдера из OS credential store.
 * @param {string} kind
 * @returns {Promise<ProviderKeyDeleteResponse>}
 */
async function deleteProviderKey(kind) {
  return del(`/api/settings/provider/key?kind=${encodeURIComponent(kind)}`);
}

// -- Типизированные обёртки: профиль и live ---------------------------------

/**
 * Сводка профиля: идентичность, фавориты, скилл-оси, личные рекорды.
 * @returns {Promise<ProfileResponse>}
 */
async function getProfile() {
  return get("/api/profile");
}

/**
 * Статус live-движка: тип связи, фаза сессии, активность.
 * @returns {Promise<LiveStatusResponse>}
 */
async function getLiveStatus() {
  return get("/api/live/status");
}

// -- Задел: повороты, заметки, каталоги (UI ещё не построен) ----------------
// Обёртки готовы к использованию, когда появится UI поворотов и каталогов.

/**
 * Разметка поворотов связки трасса+машина.
 * @param {number} trackId
 * @param {number} carId
 * @returns {Promise<TurnRow[]>}
 */
async function getTurns(trackId, carId) {
  return get(`/api/tracks/${trackId}/cars/${carId}/turns`);
}

/**
 * Ручная правка границ поворота. Ставит `source='manual'`.
 * @param {number} trackId
 * @param {number} carId
 * @param {number} turnNo
 * @param {TurnEditBody} edit
 * @returns {Promise<TurnResponse>}
 */
async function editTurn(trackId, carId, turnNo, edit) {
  return patch(`/api/tracks/${trackId}/cars/${carId}/turns/${turnNo}`, edit);
}

/**
 * Заметки пилота по повороту.
 * @param {number} trackId
 * @param {number} carId
 * @param {number} turnNo
 * @returns {Promise<TurnNoteRow[]>}
 */
async function listTurnNotes(trackId, carId, turnNo) {
  return get(`/api/tracks/${trackId}/cars/${carId}/turns/${turnNo}/notes`);
}

/**
 * Добавить заметку к повороту.
 * @param {number} trackId
 * @param {number} carId
 * @param {number} turnNo
 * @param {string} note
 * @returns {Promise<TurnNoteRow>}
 */
async function addTurnNote(trackId, carId, turnNo, note) {
  return post(`/api/tracks/${trackId}/cars/${carId}/turns/${turnNo}/notes`, { note });
}

/**
 * Удалить заметку.
 * @param {number} trackId
 * @param {number} carId
 * @param {number} turnNo
 * @param {number} noteId
 * @returns {Promise<DeletedResponse>}
 */
async function deleteTurnNote(trackId, carId, turnNo, noteId) {
  return del(`/api/tracks/${trackId}/cars/${carId}/turns/${turnNo}/notes/${noteId}`);
}

/**
 * Каталог машин iRacing (из онлайн-синхронизации).
 * @returns {Promise<CatalogCarRow[]>}
 */
async function getCatalogCars() {
  return get("/api/catalog/cars");
}

/**
 * Каталог трасс iRacing (из онлайн-синхронизации).
 * @returns {Promise<CatalogTrackRow[]>}
 */
async function getCatalogTracks() {
  return get("/api/catalog/tracks");
}

// -- Экспорт ----------------------------------------------------------------

window.api = {
  // Хелперы (для SSE-стримов и нестандартных случаев в страницах)
  ApiError,
  get,
  post,
  put,
  patch,
  del,
  optional,
  // Сессии и круги
  getSessions,
  importTelemetry,
  getSessionLaps,
  getLapDetail,
  getLapTrace,
  getCompare,
  getIdealLap,
  // AI-инженер
  getAiStatus,
  getSessionSetup,
  getTrackCarThreads,
  getSessionThreads,
  getThread,
  // Аутентификация
  getAuthStatus,
  login,
  authSync,
  logout,
  // Garage61
  getGarage61Status,
  garage61Authorize,
  garage61Logout,
  // Настройки
  getSettings,
  validatePath,
  saveProvider,
  saveAppSettings,
  testProvider,
  deleteProviderKey,
  // Профиль и live
  getProfile,
  getLiveStatus,
  // Задел: повороты, заметки, каталоги
  getTurns,
  editTurn,
  listTurnNotes,
  addTurnNote,
  deleteTurnNote,
  getCatalogCars,
  getCatalogTracks,
};