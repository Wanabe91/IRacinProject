import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { api } from '@/shared/api/client'

export interface DriverData {
  name: string
  custid: number
  irating: number
  license: string
}

export interface FavoriteItem {
  name: string
  subtitle?: string
  stat_label?: string
  stat_value?: string
  laps?: number
  races?: number
  stint_pct?: number
  [key: string]: unknown
}

export interface SkillItem {
  name: string
  value: number
}

export interface BestLapItem {
  rank: number
  track: string
  car: string
  time: string
  date: string
  lap_id: number
}

export interface CareerData {
  career?: {
    stats?: Array<{
      category: string
      starts: number
      wins: number
      avg_finish_position: number
    }>
  }
  irating_trend?: {
    data: Array<{ value: number }>
  }
}

export interface ProfileResponse {
  driver: DriverData
  favorites: {
    track: FavoriteItem | null
    car: FavoriteItem | null
  }
  skills: SkillItem[]
  best_laps: BestLapItem[]
  career?: CareerData
}

export const useProfileStore = defineStore('profile', () => {
  const loaded = ref(false)
  const loading = ref(false)
  const error = ref('')

  const driver = ref<DriverData>({ name: '', custid: 0, irating: 0, license: '' })
  const favorites = ref<{ track: FavoriteItem | null; car: FavoriteItem | null }>({ track: null, car: null })
  const skills = ref<SkillItem[]>([])
  const bestLaps = ref<BestLapItem[]>([])
  const career = ref<CareerData | null>(null)

  const initials = computed(() => {
    const parts = (driver.value.name || '').replace(/["':]/g, ' ').split(/\s+/).filter(Boolean)
    if (!parts.length) return '—'
    return (parts[0][0] + (parts[1] ? parts[1][0] : '')).toUpperCase()
  })

  const subtitle = computed(() => (driver.value.custid ? 'Cust ID ' + driver.value.custid : 'iRacing driver'))

  const iratingText = computed(() => {
    const v = driver.value.irating
    if (!v) return '—'
    return v >= 1000 ? (v / 1000).toFixed(2) + 'k' : String(v)
  })

  const trackTag = computed(() =>
    (favorites.value.track?.name || 'TRK').replace(/[^A-Za-z]/g, '').slice(0, 3).toUpperCase() || 'TRK'
  )

  const radar = computed(() => {
    const data = skills.value
    const n = data.length, size = 220, cx = size / 2, cy = size / 2, rmax = 82
    const ang = (i: number) => -Math.PI / 2 + i * ((Math.PI * 2) / n)
    const pt = (i: number, r: number) => ({ x: cx + Math.cos(ang(i)) * r, y: cy + Math.sin(ang(i)) * r })
    const ringPoints = (f: number) =>
      data.map((_, i) => {
        const p = pt(i, rmax * f)
        return p.x + ',' + p.y
      }).join(' ')

    const dataPts = data.map((s, i) => pt(i, (rmax * s.value) / 100))
    return {
      viewBox: '-30 -14 ' + (size + 60) + ' ' + (size + 28),
      rings: [0.25, 0.5, 0.75, 1].map(ringPoints),
      spokes: data.map((_, i) => {
        const p = pt(i, rmax)
        return { x1: cx, y1: cy, x2: p.x, y2: p.y }
      }),
      data: dataPts.map((p) => p.x + ',' + p.y).join(' '),
      dots: dataPts,
      labels: data.map((s, i) => {
        const p = pt(i, rmax + 20)
        return { x: p.x, y: p.y, text: s.name }
      }),
    }
  })

  const iratingTrend = computed(() => {
    const data = career.value?.irating_trend?.data
    if (!data || !data.length) return ''
    const xs = data.map((_, i) => i / (data.length - 1 || 1))
    const vals = data.map((d) => d.value)
    const lo = Math.min(...vals), hi = Math.max(...vals) || 1
    return data
      .map((d, i) => `${(xs[i] * 300).toFixed(1)},${(80 - ((d.value - lo) / (hi - lo || 1)) * 76).toFixed(1)}`)
      .join(' ')
  })

  async function fetchProfile() {
    loading.value = true
    error.value = ''
    try {
      const data = await api.get<ProfileResponse>('/api/profile')
      driver.value = data.driver
      favorites.value = data.favorites
      skills.value = data.skills
      bestLaps.value = data.best_laps
      career.value = data.career || null
      loaded.value = true
    } catch (e: any) {
      error.value = 'Could not load profile: ' + (e.message || String(e))
    } finally {
      loading.value = false
    }
  }

  return {
    loaded,
    loading,
    error,
    driver,
    favorites,
    skills,
    bestLaps,
    career,
    initials,
    subtitle,
    iratingText,
    trackTag,
    radar,
    iratingTrend,
    fetchProfile,
  }
})
