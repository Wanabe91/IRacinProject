<template>
  <div class="traces">
    <div>
      <div class="trace-head">
        <span class="lead">Скорость / Speed (km/h)</span>
        <span class="key"><span class="key-line"></span>Текущий круг</span>
        <span class="key"><span class="key-dash"></span>{{ refLabel }}</span>
      </div>
      <svg class="chart" viewBox="0 0 1000 150" height="150" preserveAspectRatio="none">
        <line
          v-for="g in [0.25, 0.5, 0.75]"
          :key="g"
          x1="0"
          :y1="150 * g"
          x2="1000"
          :y2="150 * g"
          stroke="rgba(255,255,255,.05)"
          stroke-width="1"
        />
        <path
          v-if="speedRefPath"
          :d="speedRefPath"
          fill="none"
          stroke="#8fd89a"
          stroke-width="1.5"
          stroke-dasharray="5 5"
          opacity=".8"
          vector-effect="non-scaling-stroke"
        />
        <path
          v-if="speedPath"
          :d="speedPath"
          fill="none"
          stroke="#f2f2f2"
          stroke-width="2"
          vector-effect="non-scaling-stroke"
        />
      </svg>
    </div>

    <div>
      <div class="trace-head">
        <span class="key"><span class="key-swatch" style="background: #8fd89a"></span>Газ / Throttle</span>
        <span class="key"><span class="key-swatch" style="background: #ff6b6b"></span>Тормоз / Brake</span>
      </div>
      <svg class="chart" viewBox="0 0 1000 110" height="110" preserveAspectRatio="none">
        <line
          v-for="g in [0.25, 0.5, 0.75]"
          :key="g"
          x1="0"
          :y1="110 * g"
          x2="1000"
          :y2="110 * g"
          stroke="rgba(255,255,255,.05)"
          stroke-width="1"
        />
        <path
          v-if="throttleRefPath"
          :d="throttleRefPath"
          fill="none"
          stroke="#8fd89a"
          stroke-width="1.5"
          stroke-dasharray="4 4"
          opacity=".7"
          vector-effect="non-scaling-stroke"
        />
        <path
          v-if="brakeRefPath"
          :d="brakeRefPath"
          fill="none"
          stroke="#ff6b6b"
          stroke-width="1.5"
          stroke-dasharray="4 4"
          opacity=".7"
          vector-effect="non-scaling-stroke"
        />
        <path
          v-if="throttlePath"
          :d="throttlePath"
          fill="rgba(143,216,154,.22)"
          stroke="#8fd89a"
          stroke-width="1.5"
          vector-effect="non-scaling-stroke"
        />
        <path
          v-if="brakePath"
          :d="brakePath"
          fill="rgba(255,107,107,.22)"
          stroke="#ff6b6b"
          stroke-width="1.5"
          vector-effect="non-scaling-stroke"
        />
      </svg>
    </div>

    <div>
      <div class="trace-head">
        <span class="lead">Дельта к эталону / Delta (s)</span>
      </div>
      <svg class="chart" viewBox="0 0 1000 110" height="110" preserveAspectRatio="none">
        <line
          v-if="deltaPath"
          x1="0"
          y1="55"
          x2="1000"
          y2="55"
          stroke="rgba(255,255,255,.18)"
          stroke-width="1"
        />
        <path
          v-if="deltaPath"
          :d="deltaPath"
          fill="none"
          stroke="#ff6b6b"
          stroke-width="1.8"
          vector-effect="non-scaling-stroke"
        />
      </svg>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import type { TraceData } from '@/entities/lap/model/lapStore'

const props = withDefaults(
  defineProps<{
    trace: TraceData | null
    refTrace?: TraceData | null
    refLabel?: string
    deltaPath?: string
    deltaScale?: string
  }>(),
  {
    refTrace: null,
    refLabel: 'Reference',
    deltaPath: '',
    deltaScale: '±0.5s',
  }
)

const W = 1000
const H_SPEED = 150
const H_PEDALS = 110

const speedPath = computed(() => {
  if (!props.trace || !props.trace.channels?.Speed) return ''
  const speeds = props.trace.channels.Speed
  const pct = props.trace.distance_pct || speeds.map((_, i) => i / (speeds.length - 1))
  const maxS = Math.max(...speeds, 1)

  return speeds
    .map((s, i) => {
      const x = (pct[i] * W).toFixed(1)
      const y = (H_SPEED - (s / maxS) * (H_SPEED - 20) - 10).toFixed(1)
      return `${i === 0 ? 'M' : 'L'}${x},${y}`
    })
    .join(' ')
})

const speedRefPath = computed(() => {
  if (!props.refTrace || !props.refTrace.channels?.Speed) return ''
  const speeds = props.refTrace.channels.Speed
  const pct = props.refTrace.distance_pct || speeds.map((_, i) => i / (speeds.length - 1))
  const maxS = Math.max(...speeds, 1)

  return speeds
    .map((s, i) => {
      const x = (pct[i] * W).toFixed(1)
      const y = (H_SPEED - (s / maxS) * (H_SPEED - 20) - 10).toFixed(1)
      return `${i === 0 ? 'M' : 'L'}${x},${y}`
    })
    .join(' ')
})

function getPedalDivisor(arr: number[]): number {
  if (!arr || !arr.length) return 1
  let max = 0
  for (let i = 0; i < arr.length; i++) {
    if (arr[i] > max) max = arr[i]
  }
  return max > 1.05 ? 100 : 1
}

const throttlePath = computed(() => {
  if (!props.trace || !props.trace.channels?.Throttle) return ''
  const th = props.trace.channels.Throttle
  const pct = props.trace.distance_pct || th.map((_, i) => i / (th.length - 1))
  const divisor = getPedalDivisor(th)

  const pts = th.map((v, i) => {
    const norm = Math.min(Math.max(v / divisor, 0), 1)
    const x = (pct[i] * W).toFixed(1)
    const y = (H_PEDALS - norm * (H_PEDALS - 10) - 5).toFixed(1)
    return `${i === 0 ? 'M' : 'L'}${x},${y}`
  })
  return `${pts.join(' ')} L${W},${H_PEDALS} L0,${H_PEDALS} Z`
})

const throttleRefPath = computed(() => {
  if (!props.refTrace || !props.refTrace.channels?.Throttle) return ''
  const th = props.refTrace.channels.Throttle
  const pct = props.refTrace.distance_pct || th.map((_, i) => i / (th.length - 1))
  const divisor = getPedalDivisor(th)

  return th
    .map((v, i) => {
      const norm = Math.min(Math.max(v / divisor, 0), 1)
      const x = (pct[i] * W).toFixed(1)
      const y = (H_PEDALS - norm * (H_PEDALS - 10) - 5).toFixed(1)
      return `${i === 0 ? 'M' : 'L'}${x},${y}`
    })
    .join(' ')
})

const brakePath = computed(() => {
  if (!props.trace || !props.trace.channels?.Brake) return ''
  const br = props.trace.channels.Brake
  const pct = props.trace.distance_pct || br.map((_, i) => i / (br.length - 1))
  const divisor = getPedalDivisor(br)

  const pts = br.map((v, i) => {
    const norm = Math.min(Math.max(v / divisor, 0), 1)
    const x = (pct[i] * W).toFixed(1)
    const y = (H_PEDALS - norm * (H_PEDALS - 10) - 5).toFixed(1)
    return `${i === 0 ? 'M' : 'L'}${x},${y}`
  })
  return `${pts.join(' ')} L${W},${H_PEDALS} L0,${H_PEDALS} Z`
})

const brakeRefPath = computed(() => {
  if (!props.refTrace || !props.refTrace.channels?.Brake) return ''
  const br = props.refTrace.channels.Brake
  const pct = props.refTrace.distance_pct || br.map((_, i) => i / (br.length - 1))
  const divisor = getPedalDivisor(br)

  return br
    .map((v, i) => {
      const norm = Math.min(Math.max(v / divisor, 0), 1)
      const x = (pct[i] * W).toFixed(1)
      const y = (H_PEDALS - norm * (H_PEDALS - 10) - 5).toFixed(1)
      return `${i === 0 ? 'M' : 'L'}${x},${y}`
    })
    .join(' ')
})
</script>

<style scoped>
.traces {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.trace-head {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 4px;
  font-size: 11px;
  letter-spacing: 1px;
  color: var(--muted);
  text-transform: uppercase;
}

.trace-head .lead {
  color: var(--ink);
}

.key {
  display: flex;
  align-items: center;
  gap: 5px;
}

.key-line {
  width: 14px;
  height: 2px;
  background: var(--ink);
  display: inline-block;
}

.key-dash {
  width: 14px;
  height: 0;
  border-top: 2px dashed var(--good);
  display: inline-block;
}

.key-swatch {
  width: 12px;
  height: 8px;
  display: inline-block;
  border-radius: 2px;
}

.chart {
  width: 100%;
  display: block;
}
</style>
