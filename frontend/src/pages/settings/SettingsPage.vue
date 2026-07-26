<template>
  <div class="settings-page">
    <HeaderNav>
      <template #actions>
        <button class="save-btn" :class="{ 'is-saved': settingsStore.saved }" :disabled="settingsStore.busy" @click="settingsStore.saveAll">
          {{ settingsStore.saved ? 'Saved ✓' : (settingsStore.busy ? 'Saving…' : 'Save Settings') }}
        </button>
      </template>
    </HeaderNav>

    <div class="wrap" v-if="settingsStore.loaded">
      <div v-if="settingsStore.loadError" class="banner">
        {{ settingsStore.loadError }}
      </div>

      <div class="grid">
        <!-- AI Provider Column -->
        <div class="card">
          <div class="card-head">
            <span class="card-dot accent"></span>
            <span class="card-title">AI Provider Configuration</span>
          </div>

          <div class="field">
            <label>Provider Kind</label>
            <select v-model="settingsStore.provider.kind" class="input">
              <option value="anthropic">Anthropic (Claude)</option>
              <option value="openai_compat">OpenAI-compatible / local</option>
            </select>
          </div>

          <div class="field">
            <label>Model Name</label>
            <input type="text" v-model="settingsStore.provider.model" class="input" placeholder="claude-sonnet-5" />
          </div>

          <div class="field" v-if="settingsStore.provider.kind === 'openai_compat'">
            <label>Endpoint Base URL</label>
            <input type="text" v-model="settingsStore.provider.base_url" class="input" placeholder="http://localhost:11434/v1" />
          </div>

          <div class="field">
            <label>API Key</label>
            <div class="row">
              <input :type="settingsStore.showKey ? 'text' : 'password'" v-model="settingsStore.provider.api_key" class="input grow" placeholder="Enter new API key or leave empty" />
              <button class="mini-btn" @click="settingsStore.showKey = !settingsStore.showKey">
                {{ settingsStore.showKey ? 'Hide' : 'Show' }}
              </button>
            </div>
            <span class="hint">Stored in OS credential store, never in plain files.</span>
          </div>

          <div class="field">
            <label>Max Tool Rounds</label>
            <input type="number" min="1" max="20" v-model.number="settingsStore.provider.max_tool_rounds" class="input" />
          </div>

          <div class="actions">
            <button class="mini-btn" @click="settingsStore.testProvider">Test Connection</button>
            <button class="mini-btn danger" v-if="settingsStore.provider.key_present" @click="settingsStore.deleteKey">Delete Stored Key</button>
          </div>
          <span class="test-msg" v-if="settingsStore.testMsg">{{ settingsStore.testMsg }}</span>
        </div>

        <!-- File Paths & Preferences Column -->
        <div class="card">
          <div class="card-head">
            <span class="card-dot"></span>
            <span class="card-title">File Paths & App Preferences</span>
          </div>

          <div class="field">
            <label>Telemetry (.ibt) Folder</label>
            <div class="row">
              <input type="text" v-model="settingsStore.app.telemetry_dir" class="input grow" :placeholder="settingsStore.telemetryDefault" @blur="settingsStore.validateTelemetryPath" />
              <button class="mini-btn" @click="settingsStore.validateTelemetryPath">Check</button>
            </div>
          </div>

          <div class="pill" :class="settingsStore.telemetryValid.exists ? 'ok' : 'bad'">
            <span class="led"></span>
            <span v-if="settingsStore.telemetryValid.exists">
              Valid path — {{ settingsStore.telemetryValid.ibt_count }} .ibt files detected
            </span>
            <span v-else>Folder not found</span>
          </div>

          <div class="field">
            <label>Setups Folder</label>
            <input type="text" v-model="settingsStore.app.setups_dir" class="input" placeholder="…/Documents/iRacing/setups" />
          </div>

          <div class="field">
            <label>iRacing Install Directory</label>
            <input type="text" v-model="settingsStore.app.iracing_install" class="input" placeholder="C:\Program Files (x86)\iRacing" />
          </div>

          <div class="field">
            <label>Default Ideal Lap Scope</label>
            <select v-model="settingsStore.app.default_ideal_scope" class="input">
              <option value="all">All-time Best</option>
              <option value="session">Session Best</option>
            </select>
          </div>

          <div class="field checkbox-field">
            <label class="checkbox-label">
              <input type="checkbox" v-model="settingsStore.app.auto_analyse" />
              <span>Auto-analyse turns and references on telemetry import</span>
            </label>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import HeaderNav from '@/widgets/header-nav/HeaderNav.vue'
import { useSettingsStore } from '@/entities/settings/model/settingsStore'

const settingsStore = useSettingsStore()

onMounted(() => {
  settingsStore.loadSettings()
})
</script>

<style scoped>
.settings-page {
  min-height: 100vh;
  background: var(--bg);
}

.wrap {
  max-width: 1100px;
  margin: 0 auto;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}

.card {
  background: var(--panel);
  border: 1px solid var(--edge);
  border-radius: 14px;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.card-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.card-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #c9c9c9;
}

.card-dot.accent {
  background: var(--accent);
  box-shadow: 0 0 8px rgba(255, 45, 45, 0.7);
}

.card-title {
  font-family: var(--display);
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 2px;
  text-transform: uppercase;
  color: var(--ink-dim);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

label {
  font-size: 11px;
  font-family: var(--display);
  font-weight: 600;
  letter-spacing: 1px;
  text-transform: uppercase;
  color: var(--muted);
}

.input {
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid var(--edge);
  border-radius: 6px;
  color: var(--ink);
  padding: 8px 12px;
  font-family: var(--body);
  font-size: 14px;
}

.row {
  display: flex;
  gap: 8px;
}

.grow {
  flex: 1;
}

.mini-btn {
  padding: 8px 12px;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid var(--edge);
  border-radius: 6px;
  color: var(--ink);
  font-family: var(--display);
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;

  &:hover {
    background: rgba(255, 255, 255, 0.12);
  }

  &.danger {
    color: var(--bad);
    border-color: rgba(255, 45, 45, 0.3);

    &:hover {
      background: rgba(255, 45, 45, 0.15);
    }
  }
}

.actions {
  display: flex;
  gap: 8px;
}

.hint {
  font-size: 11px;
  color: var(--muted);
}

.pill {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 6px;
  font-size: 13px;
}

.pill.ok {
  background: rgba(143, 216, 154, 0.08);
  color: var(--good);
}

.pill.bad {
  background: rgba(255, 45, 45, 0.08);
  color: var(--bad);
}

.pill .led {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.checkbox-label {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.save-btn {
  padding: 8px 16px;
  background: var(--accent);
  border: none;
  border-radius: 6px;
  color: #fff;
  font-family: var(--display);
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 1px;
  text-transform: uppercase;
}

.test-msg {
  font-size: 12px;
  color: var(--ink-dim);
}
</style>
