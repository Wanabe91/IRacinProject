// Бутстрап settings.html. Вынесен из инлайн-<script>, чтобы Vue мог грузиться с
// `defer` параллельно с разбором HTML (см. login.js — там же обоснование).
const { createApp, ref, reactive, onMounted } = Vue;

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(body?.detail ?? response.statusText);
  return body;
}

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

    async function loadAuth() {
      try {
        Object.assign(auth, await fetchJson("/api/auth/status"));
      } catch (err) {
        // статус иРейсинга не блокирует остальную страницу настроек
      }
    }

    async function doSync() {
      syncing.value = true;
      syncMsg.value = "";
      try {
        const body = await fetchJson("/api/auth/sync", { method: "POST" });
        syncMsg.value = `машин ${body.cars}, трасс ${body.tracks}`;
      } catch (err) {
        syncMsg.value = err.message;
      } finally {
        await loadAuth();
        syncing.value = false;
      }
    }

    async function doLogout() {
      await fetchJson("/api/auth/logout", { method: "POST" });
      window.location.href = "/";
    }

    async function loadSettings() {
      try {
        const data = await fetchJson("/api/settings");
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
        Object.assign(telemetry_valid, await fetchJson(
          "/api/settings/validate?path=" + encodeURIComponent(path)));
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
          fetchJson("/api/settings/provider", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              kind: provider.kind, model: provider.model,
              api_key: provider.api_key || null, base_url: provider.base_url,
              max_tool_rounds: provider.max_tool_rounds,
            }),
          }),
          fetchJson("/api/settings/app", {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              telemetry_dir: app.telemetry_dir, setups_dir: app.setups_dir,
              iracing_install: app.iracing_install,
              default_ideal_scope: app.default_ideal_scope,
              auto_analyse: app.auto_analyse,
            }),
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
        const result = await fetchJson("/api/settings/provider/test", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            kind: provider.kind, model: provider.model,
            api_key: provider.api_key || null, base_url: provider.base_url,
          }),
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
        await fetchJson("/api/settings/provider/key?kind=" + encodeURIComponent(provider.kind), {
          method: "DELETE",
        });
        provider.key_present = false;
      } catch (err) {
        loadError.value = "Clear failed: " + err.message;
      }
    }

    onMounted(() => { loadSettings(); loadAuth(); });
    return { loaded, loadError, busy, saved, telemetryDefault, telemetry_valid,
             provider, app, checkTelemetry, saveAll,
             showKey, testStatus, testError, testProvider, clearKey,
             auth, syncing, syncMsg, doSync, doLogout };
  },
}).mount("#app");
