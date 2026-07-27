<template>
  <div class="wrap">
    <div class="error-banner" v-if="error">{{ error }}</div>

    <div class="info-banner" v-if="showOfflineBanner">
      Онлайн-каталог и профиль недоступны: регистрация OAuth2-приложений в iRacing
      заморожена. Работаем по локальным данным — таблица поворотов и дельты ниже
      считаются как обычно.
    </div>

    <!-- TopBar с логотипом и селектором сессий -->
    <div class="topbar">
      <div class="topbar-left">
        <router-link class="back" to="/main">← iRacing Coach</router-link>
        <div class="page-label">Run Analysis</div>
        <select id="sessions" v-model="sessionId" aria-label="Session">
          <option v-for="s in sessions" :key="s.id" :value="s.id">
            {{ s.track }} — {{ s.car }} — {{ s.session_type }} ({{ s.laps }})
          </option>
        </select>
        <button
          type="button"
          class="import-btn"
          :disabled="importing"
          @click="runImport"
          title="Импортировать файлы телеметрии (.ibt) из папки телеметрии в базу данных"
        >
          <span v-if="importing">Импорт...</span>
          <span v-else>↻ Импорт DB</span>
        </button>
        <span v-if="importStatus" class="import-status">{{ importStatus }}</span>
      </div>
      <div class="stats">
        <div class="stat">
          <div class="stat-label">Circuit</div>
          <div class="stat-value">{{ activeSession ? activeSession.track : '—' }}</div>
        </div>
        <div class="stat">
          <div class="stat-label">Car</div>
          <div class="stat-value">{{ activeSession ? activeSession.car : '—' }}</div>
        </div>
        <div class="stat">
          <div class="stat-label">Lap Time</div>
          <div class="stat-value big">{{ fmtTime(activeLap && activeLap.lap_time) }}</div>
        </div>
        <div class="stat">
          <div class="stat-label">Session Best</div>
          <div class="stat-value big good">{{ fmtTime(activeSession && activeSession.best) }}</div>
        </div>
        <div class="stat">
          <div class="stat-label">Losing</div>
          <div class="stat-value big" :class="losingClass">{{ losing }}</div>
        </div>
      </div>
    </div>

    <!-- Переключатель кругов -->
    <div class="laps" v-if="laps && laps.length">
      <span class="laps-label">Lap</span>
      <button
        v-for="l in laps"
        :key="l.id"
        type="button"
        class="lap-tab"
        :class="{ dirty: !l.is_clean }"
        :aria-pressed="l.id === lapId"
        :title="l.is_clean ? 'Clean · ' + fmtTime(l.lap_time) : 'Dirty' + (l.incidents ? ' · +' + l.incidents + 'x' : '')"
        @click="lapId = l.id"
      >
        {{ l.lap_no }}
      </button>
    </div>

    <!-- Ряд 1: 2D Map и 3D Render -->
    <div class="row row-2">
      <div class="panel">
        <div class="panel-head">
          <div class="panel-title">2D Map · Racing Line</div>
          <div class="legend"><span>Slow</span><span class="ramp"></span><span>Fast</span></div>
        </div>
        <div class="empty">
          <div class="empty-head">Position telemetry required</div>
          <div class="empty-note">
            The stored traces carry speed and inputs but no car position.
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-head">
          <div class="panel-title">3D Render · Lap Replay</div>
          <div class="panel-note">Drag to orbit</div>
        </div>
        <div class="empty">
          <div class="empty-head">Position telemetry required</div>
          <div class="empty-note">
            Needs track geometry and elevation; neither is among the channels this
            project imports from <code>.ibt</code>.
          </div>
        </div>
      </div>
    </div>

    <!-- Ряд 2: графики телеметрии -->
    <div class="panel">
      <div class="panel-title" style="margin-bottom:12px">Car Telemetry · Lap Distance</div>
      <TelemetryChart
        :trace="trace"
        :refTrace="refTrace"
        :refLabel="refLabel"
        :deltaPath="deltaPath"
        :deltaScale="deltaScale"
      />
    </div>

    <!-- Ряд 3: подсказки и повороты -->
    <div class="row row-wide">
      <div class="panel accent">
        <div class="panel-head" style="justify-content:flex-start;gap:8px;margin-bottom:14px">
          <span class="title-dot"></span>
          <div class="panel-title lit">Time Suggestions</div>
        </div>
        <div class="suggestions">
          <div v-if="!findings.length" class="placeholder">
            No findings — this is the reference lap, or losses are below threshold.
          </div>
          <div v-for="(f, i) in findings" :key="i" class="suggestion">
            <span class="suggestion-turn">{{ f.turn_no == null ? '—' : 'T' + f.turn_no }}</span>
            <div>
              <div class="suggestion-advice">{{ f.message }}</div>
              <div class="suggestion-detail">{{ f.rule_key }} · {{ f.severity }}</div>
            </div>
            <span class="suggestion-loss">{{ fmtDelta(f.time_loss_s) }}</span>
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-title" style="margin-bottom:12px">Turns &amp; Consistency</div>
        <TurnsTable
          :turns="turnRows"
          :consistency="consistency"
          :topSpeed="topSpeed"
          :idealGain="idealGain"
        />
      </div>
    </div>

    <!-- Ряд 4: Идеальный круг и метрики -->
    <div class="row row-wide">
      <div class="panel">
        <div class="panel-head">
          <div class="panel-title">Ideal Lap</div>
          <select v-model="idealScope" aria-label="Ideal lap scope">
            <option value="all">All history · track + car</option>
            <option value="session">This session</option>
          </select>
        </div>
        <div class="panel-note" style="margin-bottom:12px">{{ idealSummary }}</div>
        <div class="seg-head"><span>Turn</span><span class="num">Best</span><span class="num">From lap</span></div>
        <div class="seg-rows">
          <div v-for="(s, i) in idealSegments" :key="i" class="seg-row">
            <span>{{ s.turn_no == null ? '—' : 'Turn ' + s.turn_no }}</span>
            <span class="num">{{ fmtNum(s.duration_s) }}</span>
            <span class="seg-source num">#{{ s.source_lap_id }}</span>
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-title" style="margin-bottom:12px">Lap Metrics</div>
        <div class="metrics">
          <template v-for="(value, key) in metrics" :key="key">
            <span class="metric-key">{{ key }}</span>
            <span class="metric-val">{{ fmtNum(value, 4) }}</span>
          </template>
        </div>
        <div v-if="!metricCount" class="placeholder">No metrics stored for this lap.</div>
      </div>
    </div>

    <!-- Ряд 5: ИИ Инженер -->
    <AiEngineerDossier />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import TelemetryChart from '@/widgets/telemetry-chart/TelemetryChart.vue'
import TurnsTable from '@/widgets/turns-table/TurnsTable.vue'
import AiEngineerDossier from '@/widgets/ai-engineer/AiEngineerDossier.vue'

import { api } from '@/shared/api/client'

const sessions = ref<any[]>([])
const sessionId = ref<number | null>(null)
const laps = ref<any[]>([])
const lapId = ref<number | null>(null)
const idealScope = ref<'all' | 'session'>('all')

const importing = ref(false)
const importStatus = ref('')
const error = ref<string | null>(null)
const authStatus = ref<{ authenticated: boolean; online: boolean } | null>(null)

const detail = ref<any>(null)
const comparison = ref<any>(null)
const ideal = ref<any>(null)
const trace = ref<any>(null)
const refTrace = ref<any>(null)

let lapSeq = 0
let idealSeq = 0

const showOfflineBanner = computed(() => {
  return authStatus.value !== null && !(authStatus.value.authenticated && authStatus.value.online)
})

const activeSession = computed(() => {
  return sessions.value.find((s) => s.id === sessionId.value) || null
})

const activeLap = computed(() => {
  return laps.value.find((l) => l.id === lapId.value) || null
})

const losing = computed(() => {
  if (!comparison.value || comparison.value.delta_time_s == null) return '—'
  const d = comparison.value.delta_time_s
  return `${d >= 0 ? '+' : '−'}${Math.abs(d).toFixed(3)}s`
})

const losingClass = computed(() => {
  if (!comparison.value || comparison.value.delta_time_s == null) return ''
  return comparison.value.delta_time_s > 0 ? 'bad' : 'good'
})

const turnRows = computed(() => {
  if (!detail.value || !detail.value.turns) return []
  return detail.value.turns as any[]
})

const findings = computed(() => {
  if (!detail.value || !detail.value.findings) return []
  return detail.value.findings as any[]
})

const consistency = computed(() => {
  if (!detail.value || detail.value.consistency_score == null) return '—'
  return `${(detail.value.consistency_score * 100).toFixed(0)}%`
})

const topSpeed = computed(() => {
  if (!detail.value || detail.value.max_speed_kmh == null) return '—'
  return detail.value.max_speed_kmh.toFixed(1)
})

const idealGain = computed(() => {
  if (!ideal.value || ideal.value.delta_s == null) return '—'
  return `-${ideal.value.delta_s.toFixed(3)}s`
})

const refLabel = computed(() => {
  if (!comparison.value) return 'Reference'
  return `Lap ${comparison.value.reference_lap_no || comparison.value.reference_lap_id}`
})

const deltaScale = computed(() => '±0.5s')

const deltaPath = computed(() => {
  if (!comparison.value || !comparison.value.delta_trace) return ''
  const dt = comparison.value.delta_trace
  if (!Array.isArray(dt) || !dt.length) return ''
  const W = 1000
  const H = 110
  const midY = 55
  const scale = 50

  return dt
    .map((pt: any, i: number) => {
      const x = ((i / (dt.length - 1)) * W).toFixed(1)
      const val = typeof pt === 'number' ? pt : pt.delta || 0
      const y = (midY - val * scale).toFixed(1)
      return `${i === 0 ? 'M' : 'L'}${x},${y}`
    })
    .join(' ')
})

const idealSegments = computed(() => {
  if (!ideal.value || !ideal.value.components) return []
  return ideal.value.components as any[]
})

const idealSummary = computed(() => {
  if (!ideal.value) return 'No ideal lap calculated.'
  return `Theoretical ideal time: ${fmtTime(ideal.value.ideal_time_s)} (Potential gain: -${fmtNum(ideal.value.delta_s)}s)`
})

const metrics = computed(() => {
  if (!detail.value || !detail.value.metrics) return {}
  return detail.value.metrics as Record<string, number>
})

const metricCount = computed(() => Object.keys(metrics.value).length)

function fmtTime(sec?: number | null): string {
  if (sec == null || !isFinite(sec)) return '—'
  const m = Math.floor(sec / 60)
  const s = sec - m * 60
  return m > 0 ? `${m}:${s.toFixed(3).padStart(6, '0')}` : s.toFixed(3)
}

function fmtDelta(d?: number | null): string {
  if (d == null || !isFinite(d)) return '—'
  return `${d >= 0 ? '+' : '−'}${Math.abs(d).toFixed(3)}s`
}

function fmtNum(v?: number | null, digits = 3): string {
  if (v == null || !isFinite(v)) return '—'
  return Number(v).toFixed(digits)
}

async function reloadSessions() {
  const currentId = sessionId.value
  try {
    sessions.value = (await api.get<any[]>('/api/sessions')) || []
    if (sessions.value.length) {
      if (!sessions.value.some((s) => s.id === currentId)) {
        sessionId.value = sessions.value[0].id
      }
    } else {
      sessionId.value = null
    }
  } catch (e: any) {
    error.value = `Failed to load sessions: ${e.message}`
  }
}

async function runImport() {
  if (importing.value) return
  importing.value = true
  importStatus.value = ''
  try {
    const res = await api.post<any>('/api/import')
    await reloadSessions()
    if (res.imported_files > 0) {
      importStatus.value = `Импортировано: ${res.imported_files} (кругов: ${res.laps_imported})`
    } else {
      importStatus.value = `Новых файлов не найдено (${res.skipped_files} пропущено)`
    }
    setTimeout(() => {
      if (importStatus.value) importStatus.value = ''
    }, 5000)
  } catch (err: any) {
    error.value = `Ошибка импорта: ${err.message}`
  } finally {
    importing.value = false
  }
}

onMounted(async () => {
  try {
    authStatus.value = await api.get<{ authenticated: boolean; online: boolean }>('/api/auth/status')
  } catch {
    authStatus.value = { authenticated: false, online: false }
  }
  await reloadSessions()
})

watch(sessionId, async (id) => {
  if (id == null) return
  try {
    laps.value = (await api.get<any[]>(`/api/sessions/${id}/laps`)) || []
    lapId.value = laps.value.length ? laps.value[0].id : null
  } catch (e: any) {
    error.value = `Failed to load laps: ${e.message}`
  }
})

watch(lapId, async (id) => {
  const seq = ++lapSeq
  detail.value = null
  comparison.value = null
  trace.value = null
  refTrace.value = null
  error.value = null
  if (id == null) return

  try {
    const [d, t] = await Promise.all([
      api.get<any>(`/api/laps/${id}`),
      api.get<any>(`/api/laps/${id}/trace?channels=Speed,Throttle,Brake`),
    ])
    if (seq !== lapSeq) return
    detail.value = d
    trace.value = t

    try {
      const c = await api.get<any>(`/api/compare?lap=${id}`)
      if (seq === lapSeq) {
        comparison.value = c
        if (c && c.reference_lap_id) {
          const r = await api.get<any>(`/api/laps/${c.reference_lap_id}/trace?channels=Speed`)
          if (seq === lapSeq) refTrace.value = r
        }
      }
    } catch {
      if (seq === lapSeq) comparison.value = null
    }
  } catch (err: any) {
    if (seq === lapSeq) error.value = `Failed to load lap data: ${err.message}`
  }
})

watch([lapId, idealScope], async ([id, scope]) => {
  const seq = ++idealSeq
  ideal.value = null
  if (id == null) return
  try {
    const res = await api.get<any>(`/api/laps/${id}/ideal?scope=${scope}`)
    if (seq === idealSeq) ideal.value = res
  } catch {
    if (seq === idealSeq) ideal.value = null
  }
})
</script>

<style scoped>
.page-label {
  font-family: var(--display);
  font-weight: 600;
  font-size: 12px;
  letter-spacing: 3px;
  color: var(--muted);
  text-transform: uppercase;
}

.stats {
  display: flex;
  align-items: center;
  gap: 30px;
  flex-wrap: wrap;
}

.stat {
  text-align: center;
}

.stat-label {
  font-size: 11px;
  letter-spacing: 2px;
  color: var(--muted);
  text-transform: uppercase;
  white-space: nowrap;
}

.stat-value {
  font-family: var(--display);
  font-weight: 600;
  font-size: 16px;
  white-space: nowrap;
}

.stat-value.big {
  font-weight: 700;
  font-size: 18px;
}

.stat-value.good {
  color: var(--good);
}

.stat-value.bad {
  color: var(--bad);
}

#sessions {
  width: 380px;
  max-width: 100%;
  font-family: var(--display);
  font-weight: 600;
  font-size: 14px;
  color: var(--ink-2);
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 8px;
  padding: 6px 10px;
}

.import-btn {
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  letter-spacing: 1px;
  text-transform: uppercase;
  padding: 7px 14px;
  border-radius: 8px;
  cursor: pointer;
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.14);
  color: var(--ink-2);
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
  transition: all 0.15s ease;
}

.import-btn:hover:not(:disabled) {
  background: rgba(255, 45, 45, 0.14);
  border-color: rgba(255, 45, 45, 0.4);
  color: #ff7a7a;
}

.import-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.import-status {
  font-size: 12px;
  color: var(--good);
  white-space: nowrap;
}

.laps {
  display: flex;
  align-items: center;
  gap: 8px;
  overflow-x: auto;
  padding-bottom: 2px;
}

.laps-label {
  font-size: 11px;
  letter-spacing: 2px;
  color: var(--muted);
  text-transform: uppercase;
  margin-right: 4px;
  white-space: nowrap;
}

.lap-tab {
  font-family: var(--display);
  font-weight: 600;
  font-size: 14px;
  padding: 6px 16px;
  border-radius: 8px;
  cursor: pointer;
  white-space: nowrap;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.1);
  color: var(--ink-3);
  transition: border-color 0.15s ease, color 0.15s ease;
}

.lap-tab:hover {
  border-color: rgba(255, 255, 255, 0.3);
  color: var(--ink);
}

.lap-tab[aria-pressed="true"] {
  background: rgba(255, 45, 45, 0.14);
  border-color: rgba(255, 45, 45, 0.4);
  color: #ff7a7a;
}

.lap-tab.dirty::after {
  content: "•";
  margin-left: 6px;
  color: var(--bad);
}

.error-banner {
  margin: 0 0 14px;
  padding: 10px 14px;
  border-radius: 10px;
  border: 1px solid var(--bad);
  background: rgba(255, 107, 107, 0.12);
  color: var(--bad);
  font-family: var(--body);
  font-size: 14px;
}

.info-banner {
  margin: 0 0 14px;
  padding: 10px 14px;
  border-radius: 10px;
  border: 1px solid rgba(230, 181, 74, 0.5);
  background: rgba(230, 181, 74, 0.1);
  color: #e6b54a;
  font-family: var(--body);
  font-size: 14px;
}

.row {
  display: grid;
  gap: 14px;
}

.row-2 {
  grid-template-columns: 1fr 1fr;
}

.row-wide {
  grid-template-columns: 1.3fr 1fr;
}

.panel {
  border-radius: 14px;
  background: var(--panel);
  border: 1px solid var(--edge);
  padding: 16px;
  min-width: 0;
}

.panel.accent {
  background: var(--panel-strong);
  border-color: rgba(255, 255, 255, 0.12);
}

.panel-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 8px;
}

.panel-title {
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  letter-spacing: 3px;
  color: #a8a8a8;
  text-transform: uppercase;
}

.panel-title.lit {
  color: #cfcfcf;
}

.panel-note {
  font-size: 11px;
  color: var(--muted);
}

.title-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 8px rgba(255, 45, 45, 0.7);
  flex: none;
}

.legend {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  color: var(--muted);
}

.ramp {
  width: 70px;
  height: 8px;
  border-radius: 4px;
  background: linear-gradient(90deg, #555, #f2f2f2);
}

.empty {
  width: 100%;
  aspect-ratio: 420 / 240;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  text-align: center;
  padding: 16px;
  border-radius: 10px;
  background: radial-gradient(120% 120% at 50% 30%, rgba(255, 255, 255, 0.04), transparent);
  border: 1px dashed rgba(255, 255, 255, 0.12);
}

.empty-head {
  font-family: var(--display);
  font-weight: 600;
  font-size: 14px;
  letter-spacing: 1px;
  color: #9c9c9c;
}

.empty-note {
  font-size: 12px;
  color: #6f6f6f;
  max-width: 34ch;
  line-height: 1.4;
}

.suggestions {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.suggestion {
  display: grid;
  grid-template-columns: 44px 1fr auto;
  gap: 12px;
  align-items: center;
  padding: 11px 13px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.025);
  border: 1px solid rgba(255, 255, 255, 0.06);
}

.suggestion-turn {
  font-family: var(--display);
  font-weight: 700;
  font-size: 15px;
  color: #cfcfcf;
  text-align: center;
}

.suggestion-advice {
  font-size: 14px;
  color: var(--ink-2);
  line-height: 1.3;
}

.suggestion-detail {
  font-size: 12px;
  color: var(--muted);
  margin-top: 2px;
}

.suggestion-loss {
  font-family: var(--display);
  font-weight: 700;
  font-size: 17px;
  color: var(--bad);
  white-space: nowrap;
}

.seg-head,
.seg-row {
  display: grid;
  grid-template-columns: 1fr auto auto;
  gap: 8px 12px;
  align-items: center;
}

.seg-head {
  font-size: 11px;
  letter-spacing: 1px;
  color: var(--muted);
  text-transform: uppercase;
  padding: 0 8px 8px;
}

.seg-rows {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 260px;
  overflow-y: auto;
}

.seg-row {
  padding: 8px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.02);
  font-size: 14px;
}

.seg-source {
  font-size: 12px;
  color: var(--muted);
}

.metrics {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 4px 12px;
  max-height: 300px;
  overflow-y: auto;
}

.metric-key {
  font-size: 13px;
  color: #b0b0b0;
}

.metric-val {
  font-size: 13px;
  color: var(--ink-2);
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.placeholder {
  font-size: 13px;
  color: var(--muted);
  padding: 8px 0;
}

@media (max-width: 900px) {
  .row-2,
  .row-wide {
    grid-template-columns: 1fr;
  }
  .stats {
    gap: 18px;
  }
}
</style>
