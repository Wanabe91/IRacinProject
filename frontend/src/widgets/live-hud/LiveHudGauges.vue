<template>
  <div class="live-hud-widget">
    <!-- Telemetry strip -->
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

    <!-- Delta Slot Placeholder -->
    <div class="delta-slot">
      <span class="lbl">Δ к лучшему кругу</span>
      <span class="bar"></span>
      <span class="soon">появится отдельным этапом</span>
    </div>

    <!-- Two main cards: Strategy & Advice -->
    <div class="cols">
      <!-- Strategy Card -->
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
          <div class="sub">{{ fuelSub }}</div>
        </div>

        <!-- Sparkline -->
        <div class="trend" v-if="liveStore.sparkline.length">
          <span class="k">Темп последних 8 кругов</span>
          <div class="spark">
            <i
              v-for="s in liveStore.sparkline"
              :key="s.key"
              :style="{ height: s.height }"
              :class="{ slow: s.slow }"
            ></i>
          </div>
        </div>

        <!-- Mini indicators -->
        <div class="mini">
          <div>
            <div class="k">Бак</div>
            <div class="v">{{ formatFuel(liveStore.fuel) }}</div>
          </div>
          <div>
            <div class="k">Расход/круг</div>
            <div class="v">{{ formatFuel(liveStore.fuelPerLap) }}</div>
          </div>
          <div>
            <div class="k">Хватит на</div>
            <div class="v">{{ liveStore.lapsOfFuel != null ? liveStore.lapsOfFuel.toFixed(1) + ' кр' : '—' }}</div>
          </div>
        </div>
      </div>

      <!-- Advice Feed Card -->
      <div class="card">
        <div class="card-head">
          <span class="card-dot accent"></span>
          <span class="card-title">Подсказки</span>
        </div>

        <div v-if="liveStore.advice.length" class="call">
          <div class="meta">
            <span>{{ liveStore.advice[0].event }}</span>
            <span>{{ liveStore.advice[0].at }}</span>
          </div>
          <div class="text">{{ liveStore.advice[0].text }}</div>
        </div>

        <div v-if="liveStore.adviceHistory.length" class="feed">
          <div v-for="item in liveStore.adviceHistory" :key="item.id" class="msg">
            <div class="meta">
              <span>{{ item.event }}</span>
              <span>{{ item.at }}</span>
            </div>
            <div class="text">{{ item.text }}</div>
          </div>
        </div>

        <div v-if="!liveStore.advice.length" class="empty">
          Подсказки появятся в реальном времени во время заезда.
        </div>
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

function formatFuel(val: number | null): string {
  if (val == null || isNaN(val)) return '—'
  return `${val.toFixed(2)} л`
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
  color: var(--ink);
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

.delta-slot .lbl {
  font-family: var(--display);
  font-weight: 600;
  font-size: 12px;
  letter-spacing: 3px;
  color: #8a8a8a;
  text-transform: uppercase;
}

.delta-slot .bar {
  flex: 1;
  min-width: 140px;
  position: relative;
  height: 12px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.05);
}

.delta-slot .soon {
  font-size: 12px;
  color: #6f6f6f;
}

.cols {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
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

.card-title {
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  letter-spacing: 3px;
  color: #cfcfcf;
  text-transform: uppercase;
}

.hero {
  font-family: var(--display);
  font-weight: 700;
  font-size: 44px;
  line-height: 0.9;
  letter-spacing: -1.5px;
  margin-top: 5px;
}

.hero.ok {
  color: var(--good);
}

.hero.bad {
  color: var(--bad);
}

.hero.dim {
  color: #5a5a5a;
}

.sub {
  font-size: 12px;
  color: #6f6f6f;
  margin-top: 6px;
}

.trend .spark {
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
  color: #c9c9c9;
}

.meta {
  display: flex;
  gap: 10px;
  font-size: 10px;
  letter-spacing: 2px;
  color: #6f6f6f;
  text-transform: uppercase;
}

.empty {
  font-size: 13px;
  color: #6f6f6f;
}

.pill.flat {
  padding: 0;
  background: none;
  border: none;
  display: flex;
  align-items: center;
  gap: 6px;
}

.pill .led {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.pill.ok .led {
  background: var(--good);
}

.pill.bad .led {
  background: var(--accent);
}

.pill.neutral .led {
  background: #7a7a7a;
}
</style>
