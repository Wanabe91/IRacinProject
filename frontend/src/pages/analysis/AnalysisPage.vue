<template>
  <div class="wrap">
    <div class="error-banner" v-if="error">{{ error }}</div>

    <div class="info-banner" v-if="showOfflineBanner">
      <span>
        Онлайн-каталог и профиль недоступны: регистрация OAuth2-приложений в iRacing
        заморожена. Работаем по локальным данным — таблица поворотов и дельты ниже
        считаются как обычно.
      </span>
      <button
        type="button"
        class="banner-close"
        @click="dismissBanner"
        title="Закрыть баннер"
        aria-label="Закрыть баннер"
      >
        ✕
      </button>
    </div>

    <!-- TopBar с логотипом и селектором сессий -->
    <div class="topbar">
      <div class="topbar-left">
        <router-link class="back" to="/main">← iRacing Coach</router-link>
        <div class="page-label">Анализ заезда</div>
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
        v-for="l in displayLaps"
        :key="l.id"
        type="button"
        class="lap-tab"
        :class="{ dirty: !l.is_clean, best: l.id === bestLapId }"
        :aria-pressed="l.id === lapId"
        :title="
          (l.id === bestLapId ? 'Session Best · ' : '') +
          (l.is_clean ? 'Clean · ' + fmtTime(l.lap_time) : 'Dirty' + (l.incidents ? ' · +' + l.incidents + 'x' : ''))
        "
        @click="lapId = l.id"
      >
        {{ l.lap_no }}
      </button>

      <label class="clean-only-toggle" title="Показывать только чистые круги без срезки и оффтреков">
        <input type="checkbox" v-model="onlyCleanLaps" />
        <span>Только чистые круги</span>
      </label>
    </div>

    <!-- Ряд 1: 2D Map и 3D Render -->
    <div class="row row-2">
      <div class="panel">
        <div class="panel-head">
          <div class="panel-title">2D Map · Racing Line</div>
          <div class="legend"><span>Slow</span><span class="ramp"></span><span>Fast</span></div>
        </div>
        <div class="empty">
          <div class="empty-head">Данные 2D-траектории недоступны</div>
          <div class="empty-note">
            Для 2D-карты требуются координаты положения машины (X/Y), которые отсутствуют в импортируемом .ibt.
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-head">
          <div class="panel-title">3D Render · Lap Replay</div>
          <div class="panel-note">Drag to orbit</div>
        </div>
        <div class="empty">
          <div class="empty-head">Данные 3D-модели недоступны</div>
          <div class="empty-note">
            Для 3D-воспроизведения требуются геометрия трассы и высотные отметки.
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
          <div class="panel-title lit">Время и рекомендации</div>
        </div>
        <div class="suggestions">
          <div v-if="!findings.length" class="placeholder">
            Рекомендации отсутствуют — выбран лучший круг или потери ниже порога.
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
        <div class="panel-head" style="margin-bottom:12px">
          <div class="panel-title">Turns &amp; Ideal Lap</div>
          <select v-model="idealScope" aria-label="Ideal lap scope" class="scope-select">
            <option value="all">За всю историю (трасса + авто)</option>
            <option value="session">Текущая сессия</option>
          </select>
        </div>
        <TurnsTable
          :turns="turnRows"
          :consistency="consistency"
          :topSpeed="topSpeed"
          :sessionBestTime="sessionBestTime"
          :idealSegments="idealSegments"
          :idealSummary="currentIdealSummary"
          :scopeLabel="scopeLabel"
        />
      </div>
    </div>

    <!-- Ряд 4: Настройки автомобиля -->
    <CarSetupDossier />

    <!-- Ряд 5: ИИ Инженер -->
    <AiEngineerDossier />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch } from 'vue'
import TelemetryChart from '@/widgets/telemetry-chart/TelemetryChart.vue'
import TurnsTable from '@/widgets/turns-table/TurnsTable.vue'
import CarSetupDossier from '@/widgets/car-setup/CarSetupDossier.vue'
import AiEngineerDossier from '@/widgets/ai-engineer/AiEngineerDossier.vue'
import { useAiEngineerStore } from '@/entities/ai-engineer/model/aiEngineerStore'
import { useSessionStore } from '@/entities/session/model/sessionStore'

import { api } from '@/shared/api/client'

const aiStore = useAiEngineerStore()
const sessionStore = useSessionStore()
const sessions = ref<any[]>([])
const sessionId = ref<number | null>(null)
const laps = ref<any[]>([])
const lapId = ref<number | null>(null)
const idealScope = ref<'all' | 'session'>('all')
const onlyCleanLaps = ref(true)

const displayLaps = computed(() => {
  if (!laps.value) return []
  if (!onlyCleanLaps.value) return laps.value
  const clean = laps.value.filter((l) => l.is_clean)
  return clean.length > 0 ? clean : laps.value
})

const importing = ref(false)
const importStatus = ref('')
const error = ref<string | null>(null)
const authStatus = ref<{ authenticated: boolean; online: boolean } | null>(null)

const detail = ref<any>(null)
const comparison = ref<any>(null)
const ideal = ref<any>(null)
const sessionIdeal = ref<any>(null)
const historyIdeal = ref<any>(null)
const trace = ref<any>(null)
const refTrace = ref<any>(null)

let lapSeq = 0
let idealSeq = 0

const bannerDismissed = ref(sessionStorage.getItem('analysis_info_banner_dismissed') === '1')

function dismissBanner() {
  bannerDismissed.value = true
  sessionStorage.setItem('analysis_info_banner_dismissed', '1')
}

const showOfflineBanner = computed(() => {
  if (bannerDismissed.value) return false
  if (authStatus.value === null) return false
  if (authStatus.value.authenticated) return false
  return !authStatus.value.online || !authStatus.value.authenticated
})

const activeSession = computed(() => {
  return sessions.value.find((s) => s.id === sessionId.value) || null
})

const activeLap = computed(() => {
  return laps.value.find((l) => l.id === lapId.value) || null
})

const losingDelta = computed(() => {
  if (!comparison.value) return null
  if (comparison.value.total_delta != null) return comparison.value.total_delta
  if (comparison.value.delta_time_s != null) return comparison.value.delta_time_s
  if (comparison.value.lap_duration != null && comparison.value.reference_duration != null) {
    return comparison.value.lap_duration - comparison.value.reference_duration
  }
  if (comparison.value.lap_time != null && comparison.value.reference_time != null) {
    return comparison.value.lap_time - comparison.value.reference_time
  }
  return null
})

const losing = computed(() => {
  const d = losingDelta.value
  if (d == null || !isFinite(d)) return '—'
  return `${d >= 0 ? '+' : '−'}${Math.abs(d).toFixed(3)}s`
})

const losingClass = computed(() => {
  const d = losingDelta.value
  if (d == null || !isFinite(d)) return ''
  return d > 0 ? 'bad' : 'good'
})

const turnRows = computed(() => {
  if (comparison.value && Array.isArray(comparison.value.per_turn) && comparison.value.per_turn.length) {
    return comparison.value.per_turn
  }
  if (detail.value && detail.value.turns) {
    return detail.value.turns as any[]
  }
  return []
})

const findings = computed(() => {
  if (!detail.value || !detail.value.findings) return []
  return detail.value.findings as any[]
})

const consistency = computed(() => {
  if (detail.value?.metrics?.consistency_score != null) {
    return `${(detail.value.metrics.consistency_score * 100).toFixed(0)}%`
  }
  if (detail.value?.consistency_score != null) {
    return `${(detail.value.consistency_score * 100).toFixed(0)}%`
  }
  const cleanLaps = (laps.value || []).filter((l) => l.is_clean && l.lap_time > 0)
  if (cleanLaps.length < 2) return '100%'
  const times = cleanLaps.map((l) => l.lap_time)
  const mean = times.reduce((a, b) => a + b, 0) / times.length
  const variance = times.reduce((a, b) => a + Math.pow(b - mean, 2), 0) / times.length
  const stdDev = Math.sqrt(variance)
  const score = Math.max(0, Math.min(100, Math.round((1 - (stdDev / mean) * 3) * 100)))
  return `${score}%`
})

const topSpeed = computed(() => {
  const spd = detail.value?.metrics?.speed_max_kph ?? detail.value?.metrics?.max_speed_kmh ?? detail.value?.max_speed_kmh
  if (spd == null || !isFinite(spd)) return '—'
  return Number(spd).toFixed(1)
})

const sessionBestTime = computed(() => {
  return fmtTime(activeSession.value?.best)
})

const refLabel = computed(() => {
  if (!comparison.value) return 'Reference'
  return `Lap ${comparison.value.reference_lap_no || comparison.value.reference_lap_id}`
})

const bestLapId = computed(() => {
  if (!laps.value || !laps.value.length) return null
  const cleanLaps = laps.value.filter((l) => l.is_clean && l.lap_time != null && l.lap_time > 0)
  if (!cleanLaps.length) return null
  let best = cleanLaps[0]
  for (const l of cleanLaps) {
    if (l.lap_time < best.lap_time) best = l
  }
  return best.id
})

const maxDeltaAbs = computed(() => {
  if (!comparison.value) return 0.5
  const dt = comparison.value.delta || comparison.value.delta_trace
  if (!Array.isArray(dt) || !dt.length) return 0.5
  const vals = dt.map((pt: any) => Math.abs(typeof pt === 'number' ? pt : pt.delta || 0))
  const maxVal = Math.max(...vals)
  return maxVal > 0.01 ? maxVal : 0.5
})

const deltaScale = computed(() => `±${maxDeltaAbs.value.toFixed(2)}s`)

const deltaPath = computed(() => {
  if (!comparison.value) return ''
  const dt = comparison.value.delta || comparison.value.delta_trace
  if (!Array.isArray(dt) || !dt.length) return ''
  const W = 1000
  const H = 110
  const midY = 55
  const maxVal = maxDeltaAbs.value
  const scale = (midY - 10) / maxVal

  return dt
    .map((pt: any, i: number) => {
      const x = ((i / (dt.length - 1)) * W).toFixed(1)
      const val = typeof pt === 'number' ? pt : pt.delta || 0
      const y = Math.max(5, Math.min(H - 5, midY - val * scale)).toFixed(1)
      return `${i === 0 ? 'M' : 'L'}${x},${y}`
    })
    .join(' ')
})

const idealSegments = computed(() => {
  return ideal.value?.segments || []
})

const currentIdealSummary = computed(() => {
  if (!ideal.value) return 'Расчёт идеального круга недоступен.'
  const scopeName = idealScope.value === 'session' ? 'текущая сессия' : 'вся история'
  return `Теоретическое лучшее время (${scopeName}): ${fmtTime(ideal.value.ideal_time)}`
})

const scopeLabel = computed(() => {
  return idealScope.value === 'session' ? 'Лучшее в сессии' : 'Идеал (Вся история)'
})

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
      if (sessionId.value != null) {
        sessionStore.selectSession(sessionId.value)
      }
    } else {
      sessionId.value = null
    }
  } catch (e: any) {
    error.value = `Failed to load sessions: ${e.message}`
  }
}

async function loadLapData(id: number | null) {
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
}

async function loadIdealData(id: number | null, scope: 'all' | 'session' = 'all') {
  const seq = ++idealSeq
  ideal.value = null
  sessionIdeal.value = null
  historyIdeal.value = null
  if (id == null) return
  try {
    const [res, sess, hist] = await Promise.all([
      api.get<any>(`/api/laps/${id}/ideal?scope=${scope}`).catch(() => null),
      api.get<any>(`/api/laps/${id}/ideal?scope=session`).catch(() => null),
      api.get<any>(`/api/laps/${id}/ideal?scope=all`).catch(() => null),
    ])
    if (seq === idealSeq) {
      ideal.value = res
      sessionIdeal.value = sess
      historyIdeal.value = hist
    }
  } catch {
    if (seq === idealSeq) {
      ideal.value = null
      sessionIdeal.value = null
      historyIdeal.value = null
    }
  }
}

async function runImport() {
  if (importing.value) return
  importing.value = true
  importStatus.value = ''
  try {
    const res = await api.post<any>('/api/import')
    await reloadSessions()

    if (sessionId.value != null) {
      laps.value = (await api.get<any[]>(`/api/sessions/${sessionId.value}/laps`)) || []
      if (laps.value.length && (!lapId.value || !laps.value.some((l) => l.id === lapId.value))) {
        lapId.value = laps.value[0].id
      }
      aiStore.loadEngineerContext(sessionId.value)
      if (lapId.value != null) {
        await Promise.all([
          loadLapData(lapId.value),
          loadIdealData(lapId.value, idealScope.value),
        ])
      }
    }

    if (res.imported_files > 0) {
      importStatus.value = `Импортировано: ${res.imported_files} (кругов: ${res.laps_imported})`
    } else {
      importStatus.value = `Выполнен репарс и обновление данных (${res.skipped_files} файлов обработано)`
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
  sessionStore.selectSession(id)
  try {
    laps.value = (await api.get<any[]>(`/api/sessions/${id}/laps`)) || []
    lapId.value = laps.value.length ? laps.value[0].id : null
    aiStore.loadEngineerContext(id)
  } catch (e: any) {
    error.value = `Failed to load laps: ${e.message}`
  }
})

watch(lapId, async (id) => {
  await loadLapData(id)
})

watch([lapId, idealScope], async ([id, scope]) => {
  await loadIdealData(id, scope)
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

.scope-select {
  font-family: var(--display);
  font-weight: 600;
  font-size: 12px;
  color: var(--ink-2);
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 6px;
  padding: 5px 10px;
  cursor: pointer;
  outline: none;
  transition: all 0.15s ease;
}

.scope-select:hover {
  background: rgba(255, 255, 255, 0.08);
  border-color: rgba(255, 255, 255, 0.25);
  color: var(--ink);
}

.scope-select option,
#sessions option {
  background: #141418;
  color: var(--ink-2);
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

.clean-only-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
  font-family: var(--display);
  font-size: 12px;
  color: var(--ink-3);
  cursor: pointer;
  user-select: none;
  white-space: nowrap;
}

.clean-only-toggle input {
  cursor: pointer;
  accent-color: var(--accent);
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
  min-width: 36px;
  height: 32px;
  padding: 0 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  cursor: pointer;
  white-space: nowrap;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.1);
  color: var(--ink-3);
  transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
  box-sizing: border-box;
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

.lap-tab.dirty {
  color: var(--bad);
  border-color: rgba(255, 107, 107, 0.25);
}

.lap-tab.dirty:hover {
  border-color: rgba(255, 107, 107, 0.5);
  color: #ff8585;
}

.lap-tab.dirty[aria-pressed="true"] {
  background: rgba(255, 107, 107, 0.16);
  border-color: rgba(255, 107, 107, 0.5);
  color: #ff6b6b;
}

.lap-tab.best {
  border-color: rgba(143, 216, 154, 0.4);
  color: #8fd89a;
}

.lap-tab.best:hover {
  border-color: rgba(143, 216, 154, 0.6);
  color: #a9cfb0;
}

.lap-tab.best[aria-pressed="true"] {
  background: rgba(143, 216, 154, 0.2);
  border-color: rgba(143, 216, 154, 0.65);
  color: #8fd89a;
  box-shadow: 0 0 12px rgba(143, 216, 154, 0.25);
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
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

.banner-close {
  background: transparent;
  border: none;
  color: #e6b54a;
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
  padding: 2px 6px;
  border-radius: 4px;
  opacity: 0.7;
  transition: opacity 0.15s, background 0.15s;
  flex-shrink: 0;
}

.banner-close:hover {
  opacity: 1;
  background: rgba(230, 181, 74, 0.2);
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
