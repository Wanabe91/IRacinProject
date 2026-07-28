<template>
  <div class="wrap">
    <TopBar crumb="Settings" to="/main">
      <template #right>
        <button class="save-btn" :class="{ 'is-saved': saved }" :disabled="busy" @click="saveAll">
          {{ saved ? 'Saved ✓' : (busy ? 'Saving…' : 'Save') }}
        </button>
      </template>
    </TopBar>

    <div v-if="settingsStore.loadError" class="banner">
      {{ settingsStore.loadError }}
    </div>

    <div class="grid" v-if="settingsStore.loaded">
      <!-- LEFT COLUMN -->
      <div class="grid-col">
        <!-- IRACING CONNECTION -->
        <div class="card">
          <div class="card-head">
            <span class="card-dot" :class="authStore.status.online ? 'accent' : 'muted'"></span>
            <span class="card-title">iRacing</span>
          </div>

          <div class="pill" :class="authStore.status.authenticated ? (authStore.status.online ? 'ok' : 'bad') : 'neutral'">
            <span class="led"></span>
            <span v-if="authStore.status.authenticated">Вошёл как {{ authStore.status.email }} · {{ authStore.status.online ? 'online' : 'offline' }}</span>
            <span v-else>Не выполнен вход</span>
          </div>

          <span class="hint" v-if="authStore.status.authenticated">Client ID: {{ authStore.status.client_id }}</span>
          <span class="hint" v-if="authStore.status.last_sync">Последняя синхронизация: {{ authStore.status.last_sync }}</span>

          <div class="row">
            <button class="mini-btn" v-if="authStore.status.authenticated" @click="doLogout">Выйти</button>
          </div>
        </div>

        <!-- GARAGE61 — внешний эталон для дашборда /analysis. Зеркало блока iRacing:
             та же разметка/классы, отдельная учётка. Вход — OAuth authorization-
             code: кнопка уводит на Garage61, callback возвращает на /settings. -->
        <div class="card">
          <div class="card-head">
            <span class="card-dot" :class="g61Store.status.authenticated ? 'accent' : 'muted'"></span>
            <span class="card-title">Garage61</span>
          </div>

          <div class="pill" :class="g61Store.status.authenticated ? (g61Store.status.online ? 'ok' : 'bad') : 'neutral'">
            <span class="led"></span>
            <span v-if="g61Store.status.authenticated">Вход выполнен · {{ g61Store.status.online ? 'online' : 'offline' }}</span>
            <span v-else>Не выполнен вход</span>
          </div>

          <span class="hint" v-if="g61Store.status.authenticated">Client ID: {{ g61Store.status.client_id }}</span>

          <div v-if="!g61Store.status.authenticated" class="config-form">
            <div class="field">
              <label>Client ID</label>
              <input type="text" v-model="g61ClientId" placeholder="ID приложения Garage61">
            </div>
            <div class="field">
              <label>Client secret</label>
              <div class="row">
                <input class="grow" :type="g61ShowSecret ? 'text' : 'password'" v-model="g61ClientSecret"
                       placeholder="Введите для установки/замены — пусто сохраняет существующий" autocomplete="off">
                <button class="mini-btn" @click="g61ShowSecret = !g61ShowSecret">{{ g61ShowSecret ? 'Hide' : 'Show' }}</button>
              </div>
              <span class="hint">Хранится в OS credential store, в файлы не пишется.</span>
            </div>
          </div>

          <div class="row">
            <button class="mini-btn" :disabled="g61Busy || !g61Store.status.authenticated && !g61ClientId" @click="doG61Login">
              {{ g61Busy ? '…' : (g61Store.status.authenticated ? 'Перевойти' : 'Войти в Garage61') }}
            </button>
            <button class="mini-btn" v-if="g61Store.status.authenticated" @click="doG61Logout">Выйти</button>
          </div>
          <span class="hint" v-if="g61Msg" style="color:#e8a0a0">{{ g61Msg }}</span>
        </div>

        <!-- FILE PATHS -->
        <div class="card">
          <div class="card-head">
            <span class="card-dot"></span>
            <span class="card-title">File Paths</span>
          </div>

          <div class="field">
            <label>Telemetry (.ibt) folder</label>
            <div class="row">
              <input class="grow" type="text" v-model="settingsStore.app.telemetry_dir"
                     :placeholder="settingsStore.telemetryDefault" @blur="settingsStore.validateTelemetryPath">
              <button class="mini-btn" @click="settingsStore.validateTelemetryPath">Check</button>
            </div>
          </div>

          <div class="field">
            <label>Setups folder</label>
            <input type="text" v-model="settingsStore.app.setups_dir" placeholder="…/Documents/iRacing/setups">
          </div>

          <div class="field">
            <label>iRacing install folder</label>
            <input type="text" v-model="settingsStore.app.iracing_install" placeholder="C:\Program Files (x86)\iRacing">
          </div>

          <div class="pill" :class="settingsStore.telemetryValid.exists ? 'ok' : 'bad'">
            <span class="led"></span>
            <span v-if="settingsStore.telemetryValid.exists">Path valid — {{ settingsStore.telemetryValid.ibt_count }} .ibt file(s) detected</span>
            <span v-else>Folder not found — check the path</span>
          </div>
        </div>
      </div>

      <!-- RIGHT COLUMN -->
      <div class="grid-col">
        <!-- AI PROVIDER -->
        <div class="card">
          <div class="card-head">
            <span class="card-dot accent"></span>
            <span class="card-title">AI Provider</span>
          </div>

          <div class="field">
            <label>Provider</label>
            <select v-model="settingsStore.provider.kind">
              <option value="anthropic">Anthropic (Claude)</option>
              <option value="openai_compat">OpenAI-compatible / local</option>
            </select>
          </div>

          <div class="field">
            <label>Model</label>
            <input type="text" v-model="settingsStore.provider.model"
                   :placeholder="settingsStore.provider.kind === 'anthropic' ? 'claude-sonnet-5' : 'llama-3.3-70b'">
          </div>

          <div class="field" v-if="settingsStore.provider.kind === 'openai_compat'">
            <label>Endpoint URL</label>
            <input type="text" v-model="settingsStore.provider.base_url" placeholder="http://localhost:11434/v1">
          </div>

          <div class="field">
            <label>API Key</label>
            <div class="row">
              <input class="grow" :type="settingsStore.showKey ? 'text' : 'password'" v-model="settingsStore.provider.api_key"
                     placeholder="Enter to set/replace — leave blank to keep current" autocomplete="off">
              <button class="mini-btn" @click="settingsStore.showKey = !settingsStore.showKey">{{ settingsStore.showKey ? 'Hide' : 'Show' }}</button>
            </div>
            <span class="hint">Stored in the OS credential store, never written to a file in this project.</span>
          </div>

          <div class="field">
            <label>Max tool rounds</label>
            <input type="number" min="1" max="20" v-model.number="settingsStore.provider.max_tool_rounds">
          </div>

          <div class="pill" :class="settingsStore.provider.key_present ? 'ok' : 'neutral'">
            <span class="led"></span>
            <span v-if="settingsStore.provider.key_present">Key stored</span>
            <span v-else>No key stored — enter one above and save</span>
          </div>

          <div class="row">
            <button class="mini-btn" :disabled="testStatus === 'testing'" @click="runTest">
              {{ testStatus === 'testing' ? 'Testing…' : 'Test connection' }}
            </button>
            <button class="mini-btn" v-if="settingsStore.provider.key_present" @click="settingsStore.deleteKey">Clear stored key</button>
          </div>
          <div class="pill" :class="testStatus === 'ok' ? 'ok' : 'bad'" v-if="testStatus === 'ok' || testStatus === 'bad'">
            <span class="led"></span>
            <span v-if="testStatus === 'ok'">Provider reachable</span>
            <span v-else>{{ testError }}</span>
          </div>
        </div>
      </div>

      <!-- PREFERENCES (бывший Future Settings) -->
      <div class="card span grid-full future">
        <div class="card-head">
          <span class="card-dot muted"></span>
          <span class="card-title">Preferences</span>
        </div>

        <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:start">
          <div class="field">
            <label>Default ideal-lap scope</label>
            <select v-model="settingsStore.app.default_ideal_scope">
              <option value="all">All history (track + car)</option>
              <option value="session">This session only</option>
            </select>
            <span class="hint">Which laps the ideal lap is built from on the analysis dashboard.</span>
          </div>

          <div class="field">
            <label>Import</label>
            <div class="toggle" style="padding-top:4px">
              <div class="box">
                <input id="autoAnalyse" type="checkbox" v-model="settingsStore.app.auto_analyse">
                <label for="autoAnalyse" style="text-transform:none;letter-spacing:.2px;font-size:14px;color:#cfcfcf">
                  Recompute analysis after import
                </label>
              </div>
            </div>
            <span class="hint">Turns, references and coaching are rebuilt automatically after each import.</span>
          </div>
        </div>

        <div class="future-note">
          Room to grow — candidates for this section:
          <b>units</b> (metric / imperial), <b>fuel s/L for pace correction</b>,
          <b>clean-lap strictness</b> (incidents / off-track tolerance),
          <b>damper hf/lf split threshold</b>, <b>auto-reparse on new channels</b>,
          <b>engineer auto-run on session open</b>, <b>journal export path</b>.
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import TopBar from '@/shared/ui/TopBar.vue'
import { useSettingsStore } from '@/entities/settings/model/settingsStore'
import { useAuthStore } from '@/entities/auth/model/authStore'
import { useGarage61Store } from '@/entities/garage61/model/garage61Store'
import { api } from '@/shared/api/client'

const router = useRouter()
const settingsStore = useSettingsStore()
const authStore = useAuthStore()
const g61Store = useGarage61Store()

const testStatus = ref<'idle' | 'testing' | 'ok' | 'bad'>('idle')
const testError = ref('')

const g61Busy = ref(false)
const g61Msg = ref('')
const g61ClientId = ref('')
const g61ClientSecret = ref('')
const g61ShowSecret = ref(false)

const busy = ref(false)
const saved = ref(false)

onMounted(async () => {
  await Promise.all([
    settingsStore.loadSettings(),
    authStore.checkStatus(),
    g61Store.checkStatus(),
  ])
  g61ClientId.value = g61Store.status.client_id || ''
})

async function saveAll() {
  if (busy.value) return
  busy.value = true
  saved.value = false
  try {
    await settingsStore.saveAll()
    // Garage61-параметры шлём только если пилот что-то ввёл: пустой client_id
    // не сохраняем (бэкенд всё равно даст 422), а пустой secret означает
    // «оставить прежний».
    if (g61ClientId.value.trim() && !g61Store.status.authenticated) {
      try {
        await g61Store.saveApp(g61ClientId.value, g61ClientSecret.value)
        g61ClientSecret.value = ''
      } catch (e: any) {
        alert('Garage61: ' + (e.message || String(e)))
      }
    }
    saved.value = true
    setTimeout(() => { saved.value = false }, 3000)
  } finally {
    busy.value = false
  }
}

async function doG61Login() {
  if (g61Busy.value) return
  g61Busy.value = true
  g61Msg.value = ''
  try {
    await g61Store.login()
  } catch (e: any) {
    g61Msg.value = 'Не удалось начать вход Garage61: ' + (e.message || String(e))
    g61Busy.value = false
  }
}

async function doG61Logout() {
  g61Msg.value = ''
  try {
    await g61Store.logout()
  } catch (e: any) {
    g61Msg.value = 'Выход не удался: ' + (e.message || String(e))
  }
}

async function doLogout() {
  try {
    await authStore.logout()
  } finally {
    router.push('/')
  }
}

async function runTest() {
  testStatus.value = 'testing'
  testError.value = ''
  try {
    const res = await api.post<{ ok: boolean; error?: string }>('/api/settings/provider/test', {
      kind: settingsStore.provider.kind,
      model: settingsStore.provider.model,
      base_url: settingsStore.provider.base_url,
      api_key: settingsStore.provider.api_key || undefined,
    })
    if (res.ok) {
      testStatus.value = 'ok'
    } else {
      testStatus.value = 'bad'
      testError.value = res.error || 'Test failed'
    }
  } catch (e: any) {
    testStatus.value = 'bad'
    testError.value = e.message || String(e)
  }
}
</script>

<style scoped>
input, select {
  font-family: var(--body);
  width: 100%;
  padding: 11px 13px;
  border-radius: 9px;
  background: var(--field-bg);
  border: 1px solid var(--field-border);
  color: var(--ink-2);
  font-size: 14px;
}
input:focus, select:focus { outline: none; border-color: rgba(255, 255, 255, .4); }
input::placeholder { color: #6a6a6a; }
select option { background: #141414; }

.save-btn {
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  letter-spacing: 2px;
  text-transform: uppercase;
  padding: 9px 22px;
  border-radius: 9px;
  cursor: pointer;
  background: rgba(255, 45, 45, .14);
  border: 1px solid rgba(255, 45, 45, .4);
  color: var(--accent-soft);
  transition: all .2s ease;
}
.save-btn.is-saved {
  background: rgba(143, 216, 154, .14);
  border-color: rgba(143, 216, 154, .4);
  color: var(--good-soft);
}
.save-btn:disabled { opacity: .5; cursor: default; }

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  align-items: start;
  max-width: 1100px;
  width: 100%;
  margin: 0 auto;
}

.grid-col {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.card {
  border-radius: 14px;
  background: linear-gradient(135deg, rgba(255, 255, 255, .04), rgba(255, 255, 255, .015));
  border: 1px solid rgba(255, 255, 255, .09);
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.card.span, .grid-full { grid-column: 1 / -1; }
.card.future {
  background: linear-gradient(135deg, rgba(255, 255, 255, .025), rgba(255, 255, 255, .008));
  border: 1px dashed rgba(255, 255, 255, .16);
}

.card-head { display: flex; align-items: center; gap: 8px; }
.card-dot { width: 7px; height: 7px; border-radius: 50%; background: #c9c9c9; }
.card-dot.accent { background: var(--accent); box-shadow: 0 0 8px rgba(255, 45, 45, .7); }
.card-dot.muted { background: #5a5a5a; }
.card-title {
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  letter-spacing: 3px;
  color: #cfcfcf;
  text-transform: uppercase;
}

.field { display: flex; flex-direction: column; gap: 7px; }
.config-form { display: flex; flex-direction: column; gap: 12px; }
.field label {
  font-size: 11px;
  letter-spacing: 2px;
  color: var(--muted);
  text-transform: uppercase;
}
.field .hint { font-size: 12px; color: #6f6f6f; letter-spacing: .2px; }
.row { display: flex; gap: 8px; }
.row .grow { flex: 1; min-width: 0; }

.mini-btn {
  padding: 0 16px;
  border-radius: 9px;
  background: rgba(255, 255, 255, .06);
  border: 1px solid var(--field-border);
  color: #c9c9c9;
  font-size: 13px;
  font-family: var(--body);
  cursor: pointer;
  white-space: nowrap;
}
.mini-btn:hover { border-color: rgba(255, 255, 255, .3); }

.toggle { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.toggle .box { display: flex; align-items: center; gap: 10px; }
.toggle input[type=checkbox] { width: 18px; height: 18px; accent-color: var(--accent); cursor: pointer; }

.banner {
  padding: 11px 14px;
  border-radius: 9px;
  background: rgba(255, 45, 45, .08);
  border: 1px solid rgba(255, 45, 45, .28);
  color: #e8a0a0;
  font-size: 13px;
}

.future-note { font-size: 13px; color: #7a7a7a; line-height: 1.5; }
.future-note b { color: #b0b0b0; font-weight: 600; }

@media (max-width: 760px) {
  .grid { grid-template-columns: 1fr; }
}
</style>
