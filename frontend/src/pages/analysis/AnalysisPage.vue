<template>
  <div class="analysis-page">
    <HeaderNav>
      <template #actions>
        <button class="action-btn" :disabled="importing" @click="runImport">
          {{ importing ? 'Importing…' : 'Import .ibt' }}
        </button>
        <button class="action-btn accent" @click="aiStore.toggleEngineer">
          AI Analyst
        </button>
      </template>
    </HeaderNav>

    <div class="wrap">
      <!-- Session Bar / Selectors -->
      <div class="session-bar">
        <div class="select-group">
          <label>Session</label>
          <select v-model="sessionStore.activeSessionId" class="select-input">
            <option v-for="s in sessionStore.sessions" :key="s.id" :value="s.id">
              {{ s.track }} · {{ s.car }} ({{ s.started_at }})
            </option>
          </select>
        </div>

        <div class="select-group" v-if="lapStore.laps.length">
          <label>Lap</label>
          <select v-model="lapStore.activeLapId" class="select-input">
            <option v-for="l in lapStore.laps" :key="l.id" :value="l.id">
              Lap {{ l.lap_no }} — {{ formatLapTime(l.lap_time) }}
              {{ l.is_clean ? '✓' : '' }}
            </option>
          </select>
        </div>

        <div class="select-group">
          <label>Reference Scope</label>
          <select v-model="lapStore.idealScope" class="select-input">
            <option value="all">All-time Best</option>
            <option value="session">Session Best</option>
          </select>
        </div>
      </div>

      <!-- Main Layout Rows -->
      <div class="main-grid">
        <!-- Telemetry Chart Panel -->
        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">Telemetry Comparison</span>
            <span class="panel-note" v-if="lapStore.comparison">
              Reference: Lap {{ lapStore.comparison.reference_lap_id }}
            </span>
          </div>

          <TelemetryChart :trace="lapStore.trace" :refTrace="lapStore.refTrace" />
        </div>

        <!-- Turns Analysis Panel -->
        <div class="panel">
          <div class="panel-head">
            <span class="panel-title">Turn Analysis</span>
          </div>

          <TurnsTable :turns="turnRows" />
        </div>
      </div>

      <!-- Ideal Lap & Summary Footer Row -->
      <div class="panel ideal-panel" v-if="lapStore.ideal">
        <div class="panel-head">
          <span class="panel-title">Theoretical Ideal Lap</span>
        </div>
        <div class="ideal-stats">
          <div class="stat-card">
            <span class="lbl">Ideal Time</span>
            <span class="val">{{ formatLapTime(lapStore.ideal.ideal_time_s) }}</span>
          </div>
          <div class="stat-card">
            <span class="lbl">Potential Gain</span>
            <span class="val bad">{{ formatDelta(lapStore.ideal.delta_s) }}</span>
          </div>
        </div>
      </div>
    </div>

    <!-- AI Engineer Drawer -->
    <AiEngineerDossier />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import HeaderNav from '@/widgets/header-nav/HeaderNav.vue'
import TelemetryChart from '@/widgets/telemetry-chart/TelemetryChart.vue'
import TurnsTable from '@/widgets/turns-table/TurnsTable.vue'
import AiEngineerDossier from '@/widgets/ai-engineer/AiEngineerDossier.vue'

import { useSessionStore } from '@/entities/session/model/sessionStore'
import { useLapStore } from '@/entities/lap/model/lapStore'
import { useAiEngineerStore } from '@/entities/ai-engineer/model/aiEngineerStore'

import { formatLapTime, formatDelta } from '@/shared/lib/formatters'
import { api } from '@/shared/api/client'

const sessionStore = useSessionStore()
const lapStore = useLapStore()
const aiStore = useAiEngineerStore()

const importing = ref(false)

const turnRows = computed(() => {
  if (!lapStore.lapDetail || !lapStore.lapDetail.turns) return []
  return lapStore.lapDetail.turns as any[]
})

async function runImport() {
  importing.value = true
  try {
    await api.post('/api/import')
    await sessionStore.fetchSessions()
  } catch (e: any) {
    alert('Import failed: ' + (e.message || String(e)))
  } finally {
    importing.value = false
  }
}

watch(
  () => sessionStore.activeSessionId,
  (newId) => {
    if (newId != null) {
      lapStore.fetchLapsForSession(newId)
    }
  }
)

onMounted(async () => {
  await sessionStore.fetchSessions()
  if (sessionStore.activeSessionId != null) {
    await lapStore.fetchLapsForSession(sessionStore.activeSessionId)
  }
})
</script>

<style scoped>
.analysis-page {
  min-height: 100vh;
  background: var(--bg);
}

.wrap {
  max-width: 1280px;
  margin: 0 auto;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.session-bar {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 14px 18px;
  background: var(--panel);
  border: 1px solid var(--edge);
  border-radius: 12px;
  flex-wrap: wrap;
}

.select-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

label {
  font-size: 11px;
  font-family: var(--display);
  font-weight: 600;
  letter-spacing: 1px;
  text-transform: uppercase;
  color: var(--muted);
}

.select-input {
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid var(--edge);
  border-radius: 6px;
  color: var(--ink);
  padding: 6px 12px;
  font-family: var(--body);
  font-size: 14px;
}

.main-grid {
  display: grid;
  grid-template-columns: 1.6fr 1fr;
  gap: 20px;
}

.panel {
  background: var(--panel);
  border: 1px solid var(--edge);
  border-radius: 14px;
  padding: 18px;
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.panel-title {
  font-family: var(--display);
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 2px;
  text-transform: uppercase;
  color: var(--ink-dim);
}

.panel-note {
  font-size: 12px;
  color: var(--muted);
}

.ideal-stats {
  display: flex;
  gap: 24px;
}

.stat-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.stat-card .lbl {
  font-size: 11px;
  color: var(--muted);
  text-transform: uppercase;
}

.stat-card .val {
  font-family: var(--display);
  font-weight: 700;
  font-size: 24px;

  &.bad {
    color: var(--bad);
  }
}

.action-btn {
  padding: 8px 14px;
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid var(--edge);
  border-radius: 6px;
  color: var(--ink);
  font-family: var(--display);
  font-weight: 600;
  font-size: 12px;
  letter-spacing: 1px;
  text-transform: uppercase;
  transition: all 0.15s ease;

  &:hover {
    background: rgba(255, 255, 255, 0.1);
  }

  &.accent {
    background: rgba(255, 45, 45, 0.2);
    border-color: rgba(255, 45, 45, 0.4);
    color: #fff;
  }
}

@media (max-width: 960px) {
  .main-grid {
    grid-template-columns: 1fr;
  }
}
</style>
