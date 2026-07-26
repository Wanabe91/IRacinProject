import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '@/shared/api/client'

export interface Session {
  id: number
  session_type: string
  started_at: string
  track: string
  track_id: number
  car: string
  car_id: number
  laps: number
  best: number | null
}

export const useSessionStore = defineStore('session', () => {
  const sessions = ref<Session[]>([])
  const activeSessionId = ref<number | null>(null)
  const loading = ref(false)

  async function fetchSessions() {
    loading.value = true
    try {
      sessions.value = await api.get<Session[]>('/api/sessions')
      if (sessions.value.length > 0 && activeSessionId.value === null) {
        activeSessionId.value = sessions.value[0].id
      }
    } catch (e) {
      console.error('Failed to fetch sessions', e)
    } finally {
      loading.value = false
    }
  }

  function selectSession(id: number) {
    activeSessionId.value = id
  }

  return {
    sessions,
    activeSessionId,
    loading,
    fetchSessions,
    selectSession,
  }
})
