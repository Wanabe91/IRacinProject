import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

export interface AdviceItem {
  id: number
  event: string
  text: string
  at: string
}

export const EVENT_LABELS: Record<string, string> = {
  braking: 'Торможение',
  throttle: 'Газ',
  apex: 'Апекс',
  gear: 'Передача',
  general: 'Общее',
}

export const useLiveTelemetryStore = defineStore('liveTelemetry', () => {
  const connected = ref(false)
  const streaming = ref(false)
  const phase = ref('waiting')
  const fps = ref(0)
  const error = ref('')

  const fuel = ref<number | null>(null)
  const fuelPerLap = ref<number | null>(null)
  const lapsOfFuel = ref<number | null>(null)
  const lapsRemain = ref<number | null>(null)
  const fuelToFinish = ref<number | null>(null)
  const lastLap = ref<number | null>(null)
  const lapTimes = ref<number[]>([])
  const paceDelta = ref<number | null>(null)
  const deltaS = ref<number | null>(null)
  const predictedLap = ref<number | null>(null)
  const refLap = ref<number | null>(null)
  const deltaState = ref<string>('no_ref')

  const speed = ref(0)
  const gear = ref(0)
  const rpm = ref(0)
  const lap = ref<number | null>(null)
  const lapDistPct = ref(0)
  const timeRemain = ref<number | null>(null)

  const advice = ref<AdviceItem[]>([])

  let ticks = 0
  let adviceId = 0
  let sawPitRoad = false
  let fpsTimer: ReturnType<typeof setInterval> | null = null
  let activeStream = false

  function signed(v: number | null | undefined, d: number): string {
    if (v === null || v === undefined) return '—'
    const s = Number(v).toFixed(d)
    return v > 0 ? `+${s}` : s.replace('-', '−')
  }

  function lapTime(v: number | null | undefined): string {
    if (v === null || v === undefined || v <= 0) return '—'
    const m = Math.floor(v / 60)
    return m ? `${m}:${(v - m * 60).toFixed(3).padStart(6, '0')}` : v.toFixed(3)
  }

  const sparkline = computed(() => {
    const xs = lapTimes.value
    if (xs.length < 2) return []
    const min = Math.min(...xs)
    const max = Math.max(...xs)
    const span = max - min || 1
    return xs.map((t, i) => ({
      key: i,
      height: `${25 + Math.round(((t - min) / span) * 75)}%`,
      slow: t > min * 1.005,
    }))
  })

  const adviceHistory = computed(() => advice.value.slice(1))

  const deltaLive = computed(() => deltaState.value === 'ok' && deltaS.value !== null && streaming.value)

  const deltaValue = computed(() => (deltaLive.value ? signed(deltaS.value, 2) : '—'))

  const deltaClass = computed(() => {
    if (!deltaLive.value) return 'dim'
    return deltaS.value !== null && deltaS.value <= 0 ? 'ok' : 'bad'
  })

  const deltaFill = computed(() => {
    if (!deltaLive.value || deltaS.value === null) return { left: '50%', width: '0%' }
    const clamped = Math.max(-1, Math.min(1, deltaS.value))
    const half = Math.abs(clamped) * 50
    return clamped <= 0
      ? { left: `${50 - half}%`, width: `${half}%` }
      : { left: '50%', width: `${half}%` }
  })

  const deltaNote = computed(() => {
    if (!streaming.value) return 'ждём поток'
    if (deltaState.value === 'no_ref') {
      return 'нет эталона: возможно, нужен импорт заезда на этой трассе и машине — точная причина в логе сервера'
    }
    const refPart = refLap.value !== null ? `эталон ${lapTime(refLap.value)}` : ''
    if (deltaState.value === 'warmup') return ['ждём линию старт-финиша', refPart].filter(Boolean).join(' · ')
    if (deltaState.value === 'pit') return ['пит-круг', refPart].filter(Boolean).join(' · ')
    const parts: string[] = []
    if (predictedLap.value !== null) parts.push(`выйдет ${lapTime(predictedLap.value)}`)
    if (refPart) parts.push(refPart)
    return parts.join(' · ')
  })

  const paceHeroClass = computed(() => {
    if (paceDelta.value === null) return 'dim'
    return paceDelta.value <= 0 ? 'ok' : 'warn'
  })

  const paceHeroValue = computed(() => signed(paceDelta.value, 2))

  function applyFrame(f: any) {
    if (f.type === 'telemetry') {
      ticks += 1
      connected.value = true
      fuel.value = f.fuel
      fuelPerLap.value = f.fuel_per_lap ?? null
      lapsOfFuel.value = f.laps_of_fuel ?? null
      lapsRemain.value = f.laps_remain ?? null
      fuelToFinish.value = f.fuel_to_finish ?? null

      if (f.on_pit_road) sawPitRoad = true
      const lt = f.last_lap_time
      const isNewLap = lt && lt > 0 && lt !== lastLap.value
      lastLap.value = lt
      if (isNewLap) {
        if (!sawPitRoad) {
          lapTimes.value = [...lapTimes.value, lt].slice(-8)
        }
        sawPitRoad = false
      }
      paceDelta.value = f.pace_delta ?? null
      deltaS.value = f.delta_s ?? null
      predictedLap.value = f.predicted_lap_s ?? null
      refLap.value = f.ref_lap_s ?? null
      deltaState.value = f.delta_state ?? 'no_ref'

      speed.value = f.speed ?? 0
      gear.value = f.gear ?? 0
      rpm.value = f.rpm ?? 0
      lap.value = f.lap ?? null
      lapDistPct.value = f.lap_dist_pct ?? 0
      timeRemain.value = f.session_time_remain ?? null
    } else if (f.type === 'advice') {
      adviceId++
      advice.value.unshift({
        id: adviceId,
        event: f.event,
        text: f.text,
        at: new Date().toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' }),
      })
      if (advice.value.length > 50) advice.value.length = 50
    } else if (f.type === 'status') {
      connected.value = f.connected
      if (f.phase === 'disconnected' || f.phase === 'finished') {
        streaming.value = false
        fps.value = 0
      } else {
        phase.value = f.phase
      }
    }
  }

  async function startStream() {
    if (activeStream) return
    activeStream = true

    if (!fpsTimer) {
      fpsTimer = setInterval(() => {
        fps.value = ticks
        ticks = 0
      }, 1000)
    }

    while (activeStream) {
      try {
        const r = await fetch('/api/live/stream')
        if (!r.ok) throw new Error(`поток недоступен (${r.status})`)
        error.value = ''
        streaming.value = true
        const reader = r.body?.getReader()
        if (!reader) break
        const decoder = new TextDecoder()
        let buffer = ''
        while (activeStream) {
          const { value, done } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          let sep: number
          while ((sep = buffer.indexOf('\n\n')) >= 0) {
            const chunk = buffer.slice(0, sep)
            buffer = buffer.slice(sep + 2)
            const line = chunk.split('\n').find((l) => l.startsWith('data:'))
            if (line) applyFrame(JSON.parse(line.slice(5).trim()))
          }
        }
      } catch (e: any) {
        error.value = `Поток телеметрии прервался: ${e.message}. Переподключаюсь.`
      }
      streaming.value = false
      fps.value = 0
      if (!activeStream) break
      await new Promise((res) => setTimeout(res, 2000))
    }
  }

  function stopStream() {
    activeStream = false
    streaming.value = false
    if (fpsTimer) {
      clearInterval(fpsTimer)
      fpsTimer = null
    }
  }

  return {
    connected,
    streaming,
    phase,
    fps,
    error,
    fuel,
    fuelPerLap,
    lapsOfFuel,
    lapsRemain,
    fuelToFinish,
    lastLap,
    lapTimes,
    paceDelta,
    deltaS,
    predictedLap,
    refLap,
    deltaState,
    deltaLive,
    deltaValue,
    deltaClass,
    deltaFill,
    deltaNote,
    paceHeroClass,
    paceHeroValue,
    speed,
    gear,
    rpm,
    lap,
    lapDistPct,
    timeRemain,
    advice,
    sparkline,
    adviceHistory,
    signed,
    lapTime,
    startStream,
    stopStream,
  }
})
