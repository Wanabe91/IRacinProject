<template>
  <div class="turns-table-component">
    <!-- Banner with theoretical ideal lap summary for selected scope -->
    <div v-if="idealSummary" class="ideal-banner">
      <span class="banner-icon">⚡</span>
      <span class="banner-text">{{ idealSummary }}</span>
    </div>

    <!-- Integrated Turns Table with 3 data columns driven by global scope select -->
    <div class="turn-head">
      <span>Turn</span>
      <span class="num">Текущий круг</span>
      <span class="num">Δ к Эталону</span>
      <span class="num">{{ scopeLabel || 'Эталон' }}</span>
    </div>

    <div class="turn-rows">
      <div v-if="!mergedTurns.length" class="placeholder">
        {{ turnsPlaceholder || 'Нет данных по поворотам' }}
      </div>

      <div v-for="t in mergedTurns" :key="t.turn_no" class="turn-row">
        <span class="turn-name">Turn {{ t.turn_no }}</span>

        <!-- 1. Current Lap Time in this Turn Segment -->
        <span class="turn-lap-time num">
          {{ getLapTime(t) != null ? fmtNum(getLapTime(t)) + 's' : '—' }}
        </span>

        <!-- 2. Delta to Reference Lap -->
        <span
          class="turn-delta num"
          :style="{ color: (t.delta_s ?? 0) > 0 ? 'var(--bad)' : (t.delta_s != null ? 'var(--good)' : 'var(--muted)') }"
        >
          {{ fmtDelta(t.delta_s) }}
        </span>

        <!-- 3. Reference/Ideal Sector Time & Source Lap -->
        <span class="turn-sector num">
          <template v-if="getIdeal(t.turn_no)">
            <span class="sector-time">{{ fmtNum(getIdeal(t.turn_no)?.duration_s) }}s</span>
            <span class="sector-source" :title="'Круг #' + getIdeal(t.turn_no)?.source_lap_id">
              #{{ getIdeal(t.turn_no)?.source_lap_id }}
            </span>
          </template>
          <template v-else>—</template>
        </span>
      </div>
    </div>

    <!-- Stats Summary Tiles -->
    <div class="tiles">
      <div class="tile">
        <div class="tile-value">{{ consistency }}</div>
        <div class="tile-label">Consistency</div>
      </div>
      <div class="tile">
        <div class="tile-value">{{ topSpeed }}</div>
        <div class="tile-label">Top km/h</div>
      </div>
      <div class="tile">
        <div class="tile-value good">{{ sessionBestTime }}</div>
        <div class="tile-label">Session Best</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

export interface TurnData {
  turn_no: number
  lap_s?: number | null
  best?: number | null
  delta_s?: number | null
  duration_s?: number | null
  [key: string]: any
}

const props = withDefaults(
  defineProps<{
    turns?: TurnData[]
    turnsPlaceholder?: string
    consistency?: string
    topSpeed?: string
    sessionBestTime?: string
    idealSegments?: any[]
    idealSummary?: string
    scopeLabel?: string
  }>(),
  {
    turns: () => [],
    turnsPlaceholder: 'Нет данных по поворотам',
    consistency: '—',
    topSpeed: '—',
    sessionBestTime: '—',
    idealSegments: () => [],
    idealSummary: '',
    scopeLabel: 'Эталон',
  }
)

const idealMap = computed(() => {
  const map = new Map<number, any>()
  for (const s of props.idealSegments || []) {
    if (s.turn_no != null) map.set(s.turn_no, s)
  }
  return map
})

const mergedTurns = computed(() => {
  const map = new Map<number, TurnData>()
  for (const t of props.turns || []) {
    if (t.turn_no != null) {
      map.set(t.turn_no, { ...t })
    }
  }
  for (const s of props.idealSegments || []) {
    if (s.turn_no != null && !map.has(s.turn_no)) {
      map.set(s.turn_no, { turn_no: s.turn_no })
    }
  }
  const list = Array.from(map.values())
  list.sort((a, b) => a.turn_no - b.turn_no)
  return list
})

function getIdeal(turnNo: number) {
  return idealMap.value.get(turnNo)
}

function getLapTime(t: TurnData): number | null {
  if (t.lap_s != null && isFinite(t.lap_s)) return t.lap_s
  if (t.duration_s != null && isFinite(t.duration_s)) return t.duration_s
  if (t.lap_duration != null && isFinite(t.lap_duration)) return t.lap_duration
  if (t.best != null && isFinite(t.best)) return t.best

  const refSeg = getIdeal(t.turn_no)
  if (t.delta_s != null && refSeg && refSeg.duration_s != null) {
    return refSeg.duration_s + t.delta_s
  }
  return null
}

function fmtNum(v?: number | null): string {
  if (v == null || !isFinite(v)) return '—'
  return Number(v).toFixed(3)
}

function fmtDelta(d?: number | null): string {
  if (d == null || !isFinite(d)) return '—'
  return `${d >= 0 ? '+' : '−'}${Math.abs(d).toFixed(3)}s`
}
</script>

<style scoped>
.turns-table-component {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 12px;
}

.ideal-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  background: rgba(255, 45, 45, 0.08);
  border: 1px solid rgba(255, 45, 45, 0.25);
  color: var(--ink-2);
}

.banner-icon {
  font-size: 14px;
}

.banner-text {
  font-family: var(--display);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.3px;
}

.turn-head,
.turn-row {
  display: grid;
  grid-template-columns: 1fr 1.2fr 1.2fr 1.2fr;
  gap: 8px 12px;
  align-items: center;
}

.turn-head {
  font-family: var(--display);
  font-size: 11px;
  letter-spacing: 1px;
  color: var(--muted);
  text-transform: uppercase;
  padding: 0 8px 4px;
}

.turn-rows {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.turn-row {
  padding: 8px 10px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.025);
  border: 1px solid rgba(255, 255, 255, 0.04);
  transition: all 0.15s ease;
}

.turn-row:hover {
  background: rgba(255, 255, 255, 0.05);
  border-color: rgba(255, 255, 255, 0.1);
}

.turn-name {
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  color: #d0d0d0;
}

.num {
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.turn-lap-time {
  font-size: 13px;
  color: #fff;
  font-weight: 600;
}

.turn-delta {
  font-family: var(--display);
  font-weight: 700;
  font-size: 13px;
}

.turn-sector {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  font-size: 13px;
}

.sector-time {
  color: var(--ink-2);
  font-weight: 600;
}

.sector-source {
  font-size: 10px;
  color: var(--ink-3);
  background: rgba(255, 255, 255, 0.06);
  padding: 1px 5px;
  border-radius: 4px;
}

.tiles {
  display: flex;
  gap: 12px;
  margin-top: 4px;
}

.tile {
  flex: 1;
  text-align: center;
  padding: 10px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.025);
  border: 1px solid rgba(255, 255, 255, 0.06);
}

.tile-value {
  font-family: var(--display);
  font-weight: 700;
  font-size: 22px;
  color: var(--ink);
}

.tile-value.good {
  color: var(--good);
}

.tile-label {
  font-size: 10px;
  letter-spacing: 2px;
  color: var(--muted);
  text-transform: uppercase;
  margin-top: 2px;
}

.placeholder {
  font-size: 13px;
  color: var(--muted);
  padding: 12px 0;
  text-align: center;
}
</style>
