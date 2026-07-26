<template>
  <div class="turns-table-widget">
    <div class="turn-head">
      <span>Turn</span>
      <span class="num">Lap</span>
      <span class="num">Best</span>
      <span class="num">Delta</span>
    </div>

    <div class="turn-rows" v-if="turns && turns.length">
      <div
        v-for="t in turns"
        :key="t.turn_no"
        class="turn-row"
        @click="$emit('select-turn', t)"
      >
        <span class="turn-name">T{{ t.turn_no }} {{ t.name ? `(${t.name})` : '' }}</span>
        <span class="num turn-lap">{{ formatDuration(t.duration_s) }}</span>
        <span class="num turn-best">{{ formatDuration(t.ref_duration_s) }}</span>
        <span class="num turn-delta" :style="{ color: deltaColor(t.delta_s) }">
          {{ formatDelta(t.delta_s) }}
        </span>
      </div>
    </div>
    <div v-else class="empty-turns">
      No turn analysis data available for this lap.
    </div>
  </div>
</template>

<script setup lang="ts">
import { formatDelta } from '@/shared/lib/formatters'

export interface TurnRow {
  turn_no: number
  name?: string
  duration_s?: number
  ref_duration_s?: number
  delta_s?: number
  [key: string]: any
}

defineProps<{
  turns?: TurnRow[]
}>()

defineEmits<{
  (e: 'select-turn', turn: TurnRow): void
}>()

function formatDuration(s?: number): string {
  if (s == null || isNaN(s)) return '—'
  return s.toFixed(3) + 's'
}

function deltaColor(d?: number): string {
  if (d == null) return 'var(--ink-dim)'
  if (d > 0.01) return 'var(--bad)'
  if (d < -0.01) return 'var(--good)'
  return 'var(--ink)'
}
</script>

<style scoped>
.turns-table-widget {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.turn-head,
.turn-row {
  display: grid;
  grid-template-columns: 1fr 68px 68px 75px;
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
  background: rgba(255, 255, 255, 0.02);
  cursor: pointer;
  transition: background 0.15s ease;
}

.turn-row:hover {
  background: rgba(255, 255, 255, 0.06);
}

.turn-name {
  font-size: 14px;
  color: #d0d0d0;
}

.num {
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.turn-lap {
  font-size: 14px;
  color: var(--ink-2);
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

.empty-turns {
  padding: 16px;
  text-align: center;
  font-size: 13px;
  color: var(--muted);
}
</style>
