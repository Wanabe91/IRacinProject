<template>
  <div class="live-hud-widget">
    <!-- ПРИБОРНАЯ ПОЛОСА -->
    <div class="strip">
      <span class="pill flat" :class="pillClass">
        <span class="led"></span>
        <span>{{ statusText }}</span>
        <span class="rate" v-if="liveStore.streaming">· {{ liveStore.fps }} к/с</span>
      </span>
      <span class="sep">|</span>
      <template v-if="phaseLabel && liveStore.streaming">
        <span><span class="fled" :class="liveStore.phase"></span>{{ phaseLabel }}</span>
        <span class="sep">|</span>
      </template>
      <span><b>{{ speedKmh }}</b> км/ч</span>
      <span class="sep">|</span>
      <span>G<b>{{ gearLabel }}</b></span>
      <span class="sep">|</span>
      <span><b>{{ rpmLabel }}</b> об</span>
      <span class="sep">|</span>
      <span>Круг <b>{{ liveStore.lap ?? '—' }}</b> · {{ lapPctLabel }}</span>
      <span class="sep">|</span>
      <span>Осталось <b>{{ remainLabel }}</b></span>
    </div>

    <!-- СЛОТ LIVE-ДЕЛЬТЫ -->
    <div class="delta-slot" :class="{ reading: liveStore.deltaLive }">
      <span class="lbl">Δ к лучшему кругу</span>
      <span class="val" :class="liveStore.deltaClass">{{ liveStore.deltaValue }}</span>
      <span class="bar"><i class="fill" :class="liveStore.deltaClass" :style="liveStore.deltaFill"></i></span>
      <span class="soon">{{ liveStore.deltaNote }}</span>
    </div>

    <div class="cols">
      <!-- СТРАТЕГИЯ -->
      <div class="card">
        <div class="card-head">
          <span class="card-dot" :class="{ accent: fuelTight }"></span>
          <span class="card-title">Стратегия</span>
        </div>

        <div>
          <div class="k">Топливо — запас</div>
          <div class="hero" :class="fuelHeroClass">
            {{ fuelHeroValue }}<small v-if="fuelHeroUnit"> {{ fuelHeroUnit }}</small>
          </div>
          <div class="pit" :class="{ calm: pitCalm }" v-if="pitText">{{ pitText }}</div>
          <div class="sub">{{ fuelSub }}</div>
        </div>

        <div>
          <div class="k">Темп — последний круг к лучшему</div>
          <div class="hero" :class="liveStore.paceHeroClass">{{ liveStore.paceHeroValue }}</div>

          <div class="trend">
            <template v-if="lapBars.length">
              <span class="k">Темп по кругам (посл. {{ lapBars.length }})</span>
              <div class="spark">
                <i v-for="b in lapBars" :key="b.key" :class="{ slow: b.slow }" :style="{ height: b.height }"></i>
              </div>
            </template>
            <template v-else>
              <span class="k">Темп по кругам</span>
              <div class="sub">копим круги — нужно хотя бы два закрытых</div>
            </template>
          </div>
        </div>

        <div class="mini">
          <div><div class="k">Бак</div><div class="v">{{ litres(liveStore.fuel) }}</div></div>
          <div>
            <div class="k">Долить</div>
            <div class="v" :class="{ dim: liveStore.fuelToFinish === null }">{{ litres(liveStore.fuelToFinish) }}</div>
          </div>
          <div>
            <div class="k">Последний</div>
            <div class="v" :class="{ dim: !(liveStore.lastLap && liveStore.lastLap > 0) }">{{ lapTime(liveStore.lastLap ?? 0) }}</div>
          </div>
        </div>
      </div>

      <!-- ИНЖЕНЕР -->
      <div class="card">
        <div class="card-head">
          <span class="card-dot" :class="liveStore.advice.length ? 'accent' : 'muted'"></span>
          <span class="card-title">Инженер</span>
          <span class="card-note" v-if="liveStore.advice.length">{{ liveStore.advice.length }}</span>
        </div>

        <div v-if="!liveStore.advice.length" class="empty">
          Инженер выходит на связь по событиям: закрытый круг, смена флага, вылет,
          топливо впритык. Пока таких не было.
        </div>

        <template v-else>
          <div class="call">
            <div class="meta">
              <span>{{ eventLabel(liveStore.advice[0].event) }}</span><span>{{ liveStore.advice[0].at }}</span>
            </div>
            <div class="text">{{ liveStore.advice[0].text }}</div>
          </div>

          <div class="feed" v-if="liveStore.advice.length > 1">
            <div v-for="a in adviceHistory" :key="a.id" class="msg">
              <div class="meta"><span>{{ eventLabel(a.event) }}</span><span>{{ a.at }}</span></div>
              <div class="text">{{ a.text }}</div>
            </div>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useLiveTelemetryStore } from '@/entities/telemetry/model/liveTelemetryStore'

const liveStore = useLiveTelemetryStore()

const speedKmh = computed(() => Math.round((liveStore.speed || 0) * 3.6))
const gearLabel = computed(() => (liveStore.gear === 0 ? 'N' : liveStore.gear === -1 ? 'R' : String(liveStore.gear)))
const rpmLabel = computed(() => Math.round(liveStore.rpm || 0))
const lapPctLabel = computed(() => `${((liveStore.lapDistPct || 0) * 100).toFixed(0)}%`)

const remainLabel = computed(() => {
  if (liveStore.timeRemain == null || liveStore.timeRemain < 0) return '—'
  const m = Math.floor(liveStore.timeRemain / 60)
  return `${m} мин`
})

const statusText = computed(() => {
  if (liveStore.streaming) return 'Поток активен'
  if (liveStore.connected) return 'Сим запущен'
  return 'Ожидание сима'
})

const pillClass = computed(() => {
  if (liveStore.streaming) return 'ok'
  if (liveStore.connected) return 'neutral'
  return 'bad'
})

const phaseLabel = computed(() => {
  const map: Record<string, string> = {
    racing: 'Гонка',
    qualifying: 'Квалификация',
    practice: 'Практика',
    warmup: 'Разминка',
    cooldown: 'Заминка',
  }
  return map[liveStore.phase] || liveStore.phase
})

const fuelTight = computed(() => {
  return liveStore.fuelToFinish != null && liveStore.fuelToFinish > 0
})

const fuelHeroClass = computed(() => {
  if (liveStore.lapsOfFuel == null) return 'dim'
  if (fuelTight.value) return 'bad'
  return 'ok'
})

const fuelHeroValue = computed(() => {
  if (liveStore.lapsOfFuel == null) return '—'
  return liveStore.lapsOfFuel.toFixed(1)
})

const fuelHeroUnit = computed(() => (liveStore.lapsOfFuel != null ? 'кругов' : ''))

const fuelSub = computed(() => {
  if (liveStore.fuelToFinish == null) return 'Рассчитываем запас...'
  if (liveStore.fuelToFinish > 0) return `Не хватает ${liveStore.fuelToFinish.toFixed(1)} л до финиша`
  return 'Топлива достаточно до финиша'
})

const pitCalm = computed(() => !fuelTight.value)

const pitText = computed(() => {
  if (fuelTight.value && liveStore.fuelToFinish != null) {
    return `Заезд на пит-стоп: долей ${liveStore.fuelToFinish.toFixed(1)} л`
  }
  return 'Хватает до финиша'
})

const lapBars = computed(() => {
  if (!liveStore.sparkline || !liveStore.sparkline.length) return []
  return liveStore.sparkline
})

const adviceHistory = computed(() => {
  return liveStore.adviceHistory || []
})

function litres(v: number | null): string {
  if (v == null || isNaN(v)) return '—'
  return `${v.toFixed(1)} л`
}

function lapTime(sec: number): string {
  if (!sec || sec <= 0) return '—'
  const m = Math.floor(sec / 60)
  const s = sec - m * 60
  return `${m}:${s.toFixed(3).padStart(6, '0')}`
}

function eventLabel(e: string): string {
  const map: Record<string, string> = {
    lap: 'Круг',
    flag: 'Флаг',
    incident: 'Вылет',
    fuel: 'Топливо',
  }
  return map[e] || e
}
</script>

<style scoped>
.live-hud-widget {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.strip {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 16px;
  padding: 9px 14px;
  border-radius: 10px;
  font-size: 13px;
  color: #9c9c9c;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.08);
  font-variant-numeric: tabular-nums;
}

.strip b {
  color: var(--ink-2);
  font-weight: 700;
}

.strip .sep {
  color: #3a3a3a;
}

.delta-slot {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 14px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px dashed rgba(255, 255, 255, 0.18);
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.025), rgba(255, 255, 255, 0.008));
}

.delta-slot.reading {
  border-style: solid;
  border-color: rgba(255, 255, 255, 0.10);
}

.delta-slot .lbl {
  font-family: var(--display);
  font-weight: 600;
  font-size: 12px;
  letter-spacing: 3px;
  color: #8a8a8a;
  text-transform: uppercase;
}

.delta-slot .val {
  font-family: var(--display);
  font-weight: 700;
  font-size: 34px;
  line-height: 1;
  font-variant-numeric: tabular-nums;
  min-width: 116px;
  text-align: right;
}

.delta-slot .val.ok {
  color: var(--good);
}

.delta-slot .val.bad {
  color: var(--accent);
}

.delta-slot .val.dim {
  color: #5a5a5a;
}

.delta-slot .bar {
  flex: 1;
  min-width: 140px;
  position: relative;
  height: 12px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.05);
}

.delta-slot .bar::before {
  content: '';
  position: absolute;
  left: 50%;
  top: -3px;
  width: 1px;
  height: 18px;
  background: rgba(255, 255, 255, 0.2);
}

.delta-slot .fill {
  position: absolute;
  top: 0;
  bottom: 0;
  border-radius: 6px;
  transition: left 0.1s linear, width 0.1s linear;
}

.delta-slot .fill.ok {
  background: var(--good);
}

.delta-slot .fill.bad {
  background: var(--accent);
}

.delta-slot .soon {
  font-size: 12px;
  color: #6f6f6f;
}

.pill.flat {
  padding: 0;
  background: none;
  border: none;
}

.fled {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
  margin-right: 6px;
  vertical-align: middle;
  background: #7a7a7a;
}

.fled.green {
  background: var(--good);
  box-shadow: 0 0 8px rgba(143, 216, 154, 0.5);
}

.fled.yellow {
  background: #e8d27a;
  box-shadow: 0 0 8px rgba(232, 210, 122, 0.5);
}

.fled.red {
  background: var(--accent);
  box-shadow: 0 0 8px rgba(255, 45, 45, 0.5);
}

.fled.white {
  background: #e8e8e8;
}

.fled.checkered {
  background: linear-gradient(45deg, #e8e8e8 25%, #2a2a2a 25% 50%, #e8e8e8 50% 75%, #2a2a2a 75%);
  background-size: 4px 4px;
}

.cols {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  align-items: start;
}

.card {
  border-radius: 14px;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.04), rgba(255, 255, 255, 0.015));
  border: 1px solid rgba(255, 255, 255, 0.09);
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

.card-dot.muted {
  background: #5a5a5a;
}

.card-title {
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  letter-spacing: 3px;
  color: #cfcfcf;
  text-transform: uppercase;
}

.card-note {
  margin-left: auto;
  font-size: 12px;
  color: #6f6f6f;
  letter-spacing: 0.2px;
}

.k {
  font-size: 11px;
  letter-spacing: 2px;
  color: var(--muted);
  text-transform: uppercase;
}

.sub {
  font-size: 12px;
  color: #6f6f6f;
  margin-top: 6px;
  line-height: 1.4;
  font-variant-numeric: tabular-nums;
}

.hero {
  font-family: var(--display);
  font-weight: 700;
  font-size: 44px;
  line-height: 0.9;
  letter-spacing: -1.5px;
  margin-top: 5px;
  font-variant-numeric: tabular-nums;
}

.hero small {
  font-size: 15px;
  font-weight: 600;
  letter-spacing: 0;
  color: var(--muted);
  margin-left: 6px;
}

.hero.ok {
  color: var(--good);
}

.hero.warn {
  color: var(--accent-soft);
}

.hero.bad {
  color: var(--accent);
}

.hero.dim {
  color: #5a5a5a;
}

.trend {
  margin-top: 12px;
}

.trend .k {
  display: block;
  margin-bottom: 6px;
}

.spark {
  display: flex;
  align-items: flex-end;
  gap: 3px;
  height: 34px;
}

.spark i {
  flex: 1;
  border-radius: 2px 2px 0 0;
  background: rgba(143, 216, 154, 0.5);
}

.spark i.slow {
  background: rgba(255, 122, 122, 0.7);
}

.pit {
  font-size: 14px;
  font-weight: 600;
  color: #e8a0a0;
  margin-top: 8px;
  font-variant-numeric: tabular-nums;
}

.pit.calm {
  color: var(--good-soft);
}

.mini {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px 14px;
  padding-top: 14px;
  border-top: 1px solid rgba(255, 255, 255, 0.07);
}

.mini .v {
  font-family: var(--display);
  font-weight: 700;
  font-size: 18px;
  margin-top: 3px;
  font-variant-numeric: tabular-nums;
}

.mini .v.dim {
  color: #5a5a5a;
}

.call {
  border-left: 2px solid rgba(255, 45, 45, 0.6);
  padding: 2px 0 2px 13px;
}

.call .text {
  font-size: 16px;
  line-height: 1.4;
  color: #ececec;
  margin-top: 5px;
}

.feed {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 300px;
  overflow-y: auto;
}

.msg {
  border-left: 2px solid rgba(255, 45, 45, 0.32);
  padding: 6px 0 6px 13px;
}

.msg .text {
  font-size: 13px;
  line-height: 1.45;
  margin-top: 4px;
  color: #c9c9c9;
}

.call .meta,
.msg .meta {
  display: flex;
  gap: 10px;
  align-items: baseline;
  font-size: 10px;
  letter-spacing: 2px;
  color: #6f6f6f;
  text-transform: uppercase;
}

.empty {
  font-size: 13px;
  color: #6f6f6f;
  line-height: 1.5;
}

@media (max-width: 900px) {
  .cols {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 520px) {
  .strip {
    font-size: 12px;
    gap: 6px 12px;
  }
  .strip .sep {
    display: none;
  }
  .hero {
    font-size: 36px;
  }
  .mini {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
