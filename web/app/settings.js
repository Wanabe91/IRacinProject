// @ts-check
// Бутстрап settings.html. Вынесен из инлайн-<script>, чтобы Vue мог грузиться с
// `defer` параллельно с разбором HTML (см. login.js — там же обоснование).
//
// HTTP-обёртки живут в `web/app/api.js` (подключается до этого файла), открывают
// `window.api`. Локальный `fetchJson()` удалён — используется типизированный слой.

/**
 * @typedef {import('/static/api-types').SettingsResponse} SettingsResponse
 * @typedef {import('/static/api-types').AuthStatusResponse} AuthStatusResponse
 * @typedef {import('/static/api-types').SyncResponse} SyncResponse
 * @typedef {import('/static/api-types').OkResponse} OkResponse
 * @typedef {import('/static/api-types').PathValidationResponse} PathValidationResponse
 * @typedef {import('/static/api-types').ProviderSaveResponse} ProviderSaveResponse
 * @typedef {import('/static/api-types').ProviderTestResponse} ProviderTestResponse
 * @typedef {import('/static/api-types').ProviderKeyDeleteResponse} ProviderKeyDeleteResponse
 * @typedef {import('/static/api-types').AppSettingsSaveResponse} AppSettingsSaveResponse
 * @typedef {import('/static/api-types').Garage61StatusResponse} Garage61StatusResponse
 * @typedef {import('/static/api-types').Garage61AuthorizeResponse} Garage61AuthorizeResponse
 */

const { createApp, ref, reactive, onMounted } = Vue;
const api = window.api;

createApp({
  setup() {
    const loaded = ref(false);
    const loadError = ref("");
    const busy = ref(false);
    const saved = ref(false);
    const telemetryDefault = ref("");
    const telemetry_valid = reactive({ exists: false, ibt_count: 0 });

    const provider = reactive({
      kind: "anthropic", model: "", api_key: "", base_url: "",
      max_tool_rounds: 8, key_present: false, error: "",
    });
    const showKey = ref(false);
    const testStatus = ref("idle");
    const testError = ref("");
    const app = reactive({
      telemetry_dir: "", setups_dir: "", iracing_install: "",
      default_ideal_scope: "all", auto_analyse: true,
    });

    const auth = reactive({ authenticated: false, email: "", client_id: "", online: false, last_sync: null });
    const syncing = ref(false);
    const syncMsg = ref("");

    // Garage61 — второй онлайн-источник рядом с iRacing: внешние эталоны для
    // дашборда /analysis. Учётка отдельная (OAuth authorization-code с PKCE),
    // client_id/redirect_uri конфигурируются через CLI `garage61 login` (Этап 1);
    // здесь — только статус и вход/выход. Зеркало блока iRacing выше.
    const g61 = reactive({
      authenticated: false, client_id: "", redirect_uri: "", online: false,
    });
    const g61Busy = ref(false);
    const g61Msg = ref("");

    async function loadG61() {
      try {
        Object.assign(g61, await api.getGarage61Status());
      } catch (err) {
        // статус Garage61 не блокирует остальные настройки
      }
    }

    async function g61Login() {
      if (g61Busy.value) return;
      g61Busy.value = true;
      g61Msg.value = "";
      try {
        const res = await api.garage61Authorize();
        // OAuth-танец: браузер уходит на Garage61, возвращается по callback,
        // который редиректит обратно на /settings — там loadG61 в onMounted
        // подхватит новый статус. g61Busy не сбрасываем: страница всё равно
        // уходит.
        window.location.href = res.authorize_url;
      } catch (err) {
        g61Msg.value = "Не удалось начать вход Garage61: " + (err.message || err);
        g61Busy.value = false;
      }
    }

    async function g61Logout() {
      try {
        await api.garage61Logout();
        await loadG61();
      } catch (err) {
        g61Msg.value = "Выход не удался: " + (err.message || err);
      }
    }

    async function loadAuth() {
      try {
        Object.assign(auth, await api.getAuthStatus());
      } catch (err) {
        // статус иРейсинга не блокирует остальную страницу настроек
      }
    }

    async function doSync() {
      syncing.value = true;
      syncMsg.value = "";
      try {
        const body = await api.authSync();
        syncMsg.value = `машин ${body.cars}, трасс ${body.tracks}`;
      } catch (err) {
        syncMsg.value = err.message;
      } finally {
        await loadAuth();
        syncing.value = false;
      }
    }

    async function doLogout() {
      await api.logout();
      window.location.href = "/";
    }

    async function loadSettings() {
      try {
        const data = await api.getSettings();
        Object.assign(provider, data.provider);
        Object.assign(app, data.app);
        Object.assign(telemetry_valid, data.telemetry_valid);
        telemetryDefault.value = data.telemetry_default;
        loaded.value = true;
      } catch (err) {
        loadError.value = "Could not load settings: " + err.message;
      }
    }

    async function checkTelemetry() {
      const path = app.telemetry_dir || telemetryDefault.value;
      try {
        Object.assign(telemetry_valid, await api.validatePath(path));
      } catch (err) {
        Object.assign(telemetry_valid, { exists: false, ibt_count: 0 });
      }
    }

    async function saveAll() {
      if (busy.value) return;
      loadError.value = "";
      busy.value = true;
      try {
        const [prov] = await Promise.all([
          api.saveProvider({
            kind: provider.kind, model: provider.model,
            api_key: provider.api_key || null, base_url: provider.base_url,
            max_tool_rounds: provider.max_tool_rounds,
          }),
          api.saveAppSettings({
            telemetry_dir: app.telemetry_dir, setups_dir: app.setups_dir,
            iracing_install: app.iracing_install,
            default_ideal_scope: app.default_ideal_scope,
            auto_analyse: app.auto_analyse,
          }),
        ]);
        provider.key_present = prov.key_present;
        provider.api_key = "";
        provider.error = "";
        await checkTelemetry();
        saved.value = true;
        setTimeout(() => (saved.value = false), 1800);
      } catch (err) {
        loadError.value = "Save failed: " + err.message;
      } finally {
        busy.value = false;
      }
    }

    async function testProvider() {
      testStatus.value = "testing";
      testError.value = "";
      try {
        const result = await api.testProvider({
          kind: provider.kind, model: provider.model,
          api_key: provider.api_key || null, base_url: provider.base_url,
        });
        testStatus.value = result.ok ? "ok" : "bad";
        testError.value = result.ok ? "" : (result.error || "Provider test failed");
      } catch (err) {
        testStatus.value = "bad";
        testError.value = err.message;
      }
    }

    async function clearKey() {
      try {
        await api.deleteProviderKey(provider.kind);
        provider.key_present = false;
      } catch (err) {
        loadError.value = "Clear failed: " + err.message;
      }
    }

    onMounted(() => { loadSettings(); loadAuth(); loadG61(); });
    return { loaded, loadError, busy, saved, telemetryDefault, telemetry_valid,
             provider, app, checkTelemetry, saveAll,
             showKey, testStatus, testError, testProvider, clearKey,
             auth, syncing, syncMsg, doSync, doLogout,
             g61, g61Busy, g61Msg, g61Login, g61Logout };
  },
}).mount("#app");
