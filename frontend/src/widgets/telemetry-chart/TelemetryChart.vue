<template>
  <div class="telemetry-chart-widget">
    <div class="trace-head">
      <span class="lead">Trace Analysis</span>
      <div class="key">
        <span class="key-line"></span> Current Lap Speed
      </div>
      <div class="key" v-if="refTrace">
        <span class="key-dash"></span> Best Ref Speed
      </div>
      <div class="key">
        <span class="key-swatch" style="background: #8fd89a"></span> Throttle
      </div>
      <div class="key">
        <span class="key-swatch" style="background: #ff6b6b"></span> Brake
      </div>
    </div>

    <!-- Speed Chart -->
    <svg class="chart" viewBox="0 0 800 160" aria-label="Speed trace">
      <defs>
        <linearGradient id="speedGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#ffffff" stop-opacity="0.2" />
          <stop offset="100%" stop-color="#ffffff" stop-opacity="0.0" />
        </linearGradient>
      </defs>
      <!-- Grid -->
      <line x1="0" y1="40" x2="800" y2="40" stroke="rgba(255,255,255,.05)" />
      <line x1="0" y1="80" x2="800" y2="80" stroke="rgba(255,255,255,.05)" />
      <line x1="0" y1="120" x2="800" y2="120" stroke="rgba(255,255,255,.05)" />

      <!-- Ref Speed Path (Dashed) -->
      <path v-if="refSpeedPath" :d="refSpeedPath" fill="none" stroke="#8fd89a" stroke-width="1.5" stroke-dasharray="4,4" opacity="0.75" />

      <!-- Current Speed Fill & Path -->
      <path v-if="speedFillPath" :d="speedFillPath" fill="url(#speedGrad)" />
      <path v-if="speedPath" :d="speedPath" fill="none" stroke="#f2f2f2" stroke-width="2" />
    </svg>

    <!-- Pedals Chart (Throttle & Brake) -->
    <div class="trace-head" style="margin-top: 12px">
      <span class="lead">Inputs</span>
    </div>
    <svg class="chart" viewBox="0 0 800 100" aria-label="Pedal trace">
      <!-- Grid -->
      <line x1="0" y1="50" x2="800" y2="50" stroke="rgba(255,255,255,.05)" />

      <!-- Throttle (Green) -->
      <path v-if="throttlePath" :d="throttlePath" fill="none" stroke="#8fd89a" stroke-width="2" />

      <!-- Brake (Red) -->
      <path v-if="brakePath" :d="brakePath" fill="none" stroke="#ff6b6b" stroke-width="2" />
    </svg>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { TraceData } from '@/entities/lap/model/lapStore'

const props = defineProps<{
  trace: TraceData | null
  refTrace: TraceData | null
}>()

const W = 800
const H_SPEED = 160
const H_PEDALS = 100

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

const speedFillPath = computed(() => {
  if (!speedPath.value) return ''
  return `${speedPath.value} L${W},${H_SPEED} L0,${H_SPEED} Z`
})

const refSpeedPath = computed(() => {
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

const throttlePath = computed(() => {
  if (!props.trace || !props.trace.channels?.Throttle) return ''
  const th = props.trace.channels.Throttle
  const pct = props.trace.distance_pct || th.map((_, i) => i / (th.length - 1))

  return th
    .map((v, i) => {
      const x = (pct[i] * W).toFixed(1)
      const y = (H_PEDALS - (v / 100) * (H_PEDALS - 10) - 5).toFixed(1)
      return `${i === 0 ? 'M' : 'L'}${x},${y}`
    })
    .join(' ')
})

const brakePath = computed(() => {
  if (!props.trace || !props.trace.channels?.Brake) return ''
  const br = props.trace.channels.Brake
  const pct = props.trace.distance_pct || br.map((_, i) => i / (br.length - 1))

  return br
    .map((v, i) => {
      const x = (pct[i] * W).toFixed(1)
      const y = (H_PEDALS - (v / 100) * (H_PEDALS - 10) - 5).toFixed(1)
      return `${i === 0 ? 'M' : 'L'}${x},${y}`
    })
    .join(' ')
})
</script>

<style scoped>
.telemetry-chart-widget {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.trace-head {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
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
}

.key-dash {
  width: 14px;
  height: 0;
  border-top: 2px dashed var(--good);
}

.key-swatch {
  width: 12px;
  height: 8px;
  border-radius: 2px;
}

.chart {
  width: 100%;
  display: block;
}
</style>
