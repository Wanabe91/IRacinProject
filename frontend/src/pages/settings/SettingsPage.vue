<template>
  <div class="wrap">
    <TopBar crumb="Settings" to="/main">
      <template #right>
        <button class="save-btn" :class="{ 'is-saved': settingsStore.saved }" :disabled="settingsStore.busy" @click="settingsStore.saveAll">
          {{ settingsStore.saved ? 'Saved ✓' : (settingsStore.busy ? 'Saving…' : 'Save') }}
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
            <button class="mini-btn" :disabled="syncing" @click="doSync">
              {{ syncing ? '…' : 'Синхронизировать' }}
            </button>
            <button class="mini-btn" @click="doLogout">Выйти</button>
          </div>
          <span class="hint" v-if="syncMsg">{{ syncMsg }}</span>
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
            <span class="hint">Used by <b style="color:#b0b0b0">iracing-coach import</b> when run without a path.</span>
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
import { api } from '@/shared/api/client'

const router = useRouter()
const settingsStore = useSettingsStore()
const authStore = useAuthStore()

const syncing = ref(false)
const syncMsg = ref('')
const testStatus = ref<'idle' | 'testing' | 'ok' | 'bad'>('idle')
const testError = ref('')

onMounted(async () => {
  await Promise.all([
    settingsStore.loadSettings(),
    authStore.checkStatus(),
  ])
})

async function doSync() {
  syncing.value = true
  syncMsg.value = ''
  try {
    const res = await api.post<{ message?: string }>('/api/auth/sync')
    syncMsg.value = res.message || 'Синхронизация завершена'
    await authStore.checkStatus()
  } catch (e: any) {
    syncMsg.value = 'Ошибка синхронизации: ' + (e.message || String(e))
  } finally {
    syncing.value = false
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
