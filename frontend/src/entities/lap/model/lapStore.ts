import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import { api } from '@/shared/api/client'

export interface Lap {
  id: number
  lap_no: number
  lap_time: number | null
  duration_s: number | null
  is_clean: boolean
  is_valid: boolean
  is_out_lap: boolean
  is_in_lap: boolean
  incidents: number
  fuel_used: number | null
}

export interface LapDetail extends Lap {
  track_map?: unknown
  track_id?: number
  car_id?: number
  [key: string]: unknown
}

export interface TraceData {
  distance_pct: number[]
  channels: Record<string, number[]>
}

export interface ComparisonData {
  reference_lap_id: number
  delta_time_s: number
  sectors?: unknown[]
  [key: string]: unknown
}

export interface IdealLapData {
  ideal_time_s: number
  delta_s: number
  components?: unknown[]
  [key: string]: unknown
}

export const useLapStore = defineStore('lap', () => {
  const laps = ref<Lap[]>([])
  const activeLapId = ref<number | null>(null)
  const idealScope = ref<'all' | 'session'>('all')

  const lapDetail = ref<LapDetail | null>(null)
  const trace = ref<TraceData | null>(null)
  const refTrace = ref<TraceData | null>(null)
  const comparison = ref<ComparisonData | null>(null)
  const ideal = ref<IdealLapData | null>(null)

  const loadingLaps = ref(false)
  const loadingTrace = ref(false)

  let lapSeq = 0
  let compSeq = 0
  let idealSeq = 0

  async function fetchLapsForSession(sessionId: number) {
    loadingLaps.value = true
    laps.value = []
    activeLapId.value = null
    try {
      laps.value = await api.get<Lap[]>(`/api/sessions/${sessionId}/laps`)
      if (laps.value.length > 0) {
        activeLapId.value = laps.value[0].id
      }
    } catch (e) {
      console.error('Failed to fetch laps', e)
    } finally {
      loadingLaps.value = false
    }
  }

  async function selectLap(lapId: number | null) {
    activeLapId.value = lapId
  }

  watch(activeLapId, async (id) => {
    const seq = ++lapSeq
    lapDetail.value = null
    trace.value = null
    comparison.value = null
    refTrace.value = null
    ideal.value = null

    if (id == null) return

    loadingTrace.value = true
    try {
      const [d, t] = await Promise.all([
        api.get<LapDetail>(`/api/laps/${id}`),
        api.get<TraceData>(`/api/laps/${id}/trace?channels=Speed,Throttle,Brake`),
      ])
      if (seq !== lapSeq) return
      lapDetail.value = d
      trace.value = t

      await loadComparison(id, idealScope.value)
      await loadIdeal(id, idealScope.value)
    } catch (e) {
      console.error('Failed to load lap detail/trace', e)
    } finally {
      if (seq === lapSeq) loadingTrace.value = false
    }
  })

  async function loadComparison(id: number, scope: 'all' | 'session') {
    const seq = ++compSeq
    let url = `/api/compare?lap=${id}`
    // If scope === 'session', reference can be best lap
    try {
      const c = await api.get<ComparisonData>(url)
      if (seq !== compSeq) return
      comparison.value = c
      if (c && c.reference_lap_id) {
        const r = await api.get<TraceData>(`/api/laps/${c.reference_lap_id}/trace?channels=Speed`)
        if (seq !== compSeq) return
        refTrace.value = r
      }
    } catch {
      if (seq === compSeq) {
        comparison.value = null
        refTrace.value = null
      }
    }
  }

  async function loadIdeal(id: number, scope: 'all' | 'session') {
    const seq = ++idealSeq
    try {
      const res = await api.get<IdealLapData>(`/api/laps/${id}/ideal?scope=${scope}`)
      if (seq === idealSeq) ideal.value = res
    } catch {
      if (seq === idealSeq) ideal.value = null
    }
  }

  watch(idealScope, (newScope) => {
    if (activeLapId.value != null) {
      loadComparison(activeLapId.value, newScope)
      loadIdeal(activeLapId.value, newScope)
    }
  })

  return {
    laps,
    activeLapId,
    idealScope,
    lapDetail,
    trace,
    refTrace,
    comparison,
    ideal,
    loadingLaps,
    loadingTrace,
    fetchLapsForSession,
    selectLap,
  }
})
