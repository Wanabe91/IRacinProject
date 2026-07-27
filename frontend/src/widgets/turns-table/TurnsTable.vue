<template>
  <div class="turns-table-component">
    <div class="turn-head">
      <span>Turn</span>
      <span class="num">Best</span>
      <span class="num">Delta</span>
    </div>
    <div class="turn-rows">
      <div v-if="!turns || !turns.length" class="placeholder">
        {{ turnsPlaceholder || 'No turns data for this lap' }}
      </div>
      <div v-for="t in turns" :key="t.turn_no" class="turn-row">
        <span class="turn-name">Turn {{ t.turn_no }}</span>
        <span class="turn-best num">{{ t.best == null ? '—' : fmtNum(t.best) }}</span>
        <span
          class="turn-delta num"
          :style="{ color: (t.delta_s ?? 0) > 0 ? 'var(--bad)' : 'var(--good)' }"
        >
          {{ fmtDelta(t.delta_s) }}
        </span>
      </div>
    </div>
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
        <div class="tile-value good">{{ idealGain }}</div>
        <div class="tile-label">Ideal gain</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
export interface TurnData {
  turn_no: number
  best?: number | null
  delta_s?: number | null
  [key: string]: any
}

withDefaults(
  defineProps<{
    turns?: TurnData[]
    turnsPlaceholder?: string
    consistency?: string
    topSpeed?: string
    idealGain?: string
  }>(),
  {
    turns: () => [],
    turnsPlaceholder: 'No turns data for this lap',
    consistency: '—',
    topSpeed: '—',
    idealGain: '—',
  }
)

function fmtNum(v?: number | null): string {
  if (v == null || !isFinite(v)) return '—'
  return v.toFixed(3)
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
}

.turn-head,
.turn-row {
  display: grid;
  grid-template-columns: 1fr auto auto;
  gap: 8px 12px;
  align-items: center;
}

.turn-head {
  font-size: 11px;
  letter-spacing: 1px;
  color: var(--muted);
  text-transform: uppercase;
  padding: 0 8px 8px;
}

.turn-rows {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.turn-row {
  padding: 9px 8px;
  border-radius: 8px;
  background: rgba(255, 255, 255, .02);
}

.turn-name {
  font-size: 14px;
  color: #d0d0d0;
}

.num {
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.turn-best {
  font-size: 14px;
  color: #9c9c9c;
}

.turn-delta {
  font-family: var(--display);
  font-weight: 700;
  font-size: 15px;
}

.tiles {
  display: flex;
  gap: 12px;
  margin-top: 14px;
}

.tile {
  flex: 1;
  text-align: center;
  padding: 12px;
  border-radius: 10px;
  background: rgba(255, 255, 255, .025);
  border: 1px solid rgba(255, 255, 255, .06);
}

.tile-value {
  font-family: var(--display);
  font-weight: 700;
  font-size: 24px;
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
  padding: 8px 0;
}
</style>
