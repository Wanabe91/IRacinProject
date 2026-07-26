import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '@/shared/api/client'

export interface AuthStatus {
  authenticated: boolean
  email: string | null
  client_id: string | null
  online: boolean
  last_sync: string | null
}

export const useAuthStore = defineStore('auth', () => {
  const status = ref<AuthStatus>({
    authenticated: false,
    email: null,
    client_id: null,
    online: false,
    last_sync: null,
  })
  const loading = ref(false)

  async function checkStatus() {
    loading.value = true
    try {
      const data = await api.get<AuthStatus>('/api/auth/status')
      status.value = data
    } catch (e) {
      console.error('Failed to fetch auth status', e)
    } finally {
      loading.value = false
    }
  }

  async function login(credentials: { email: string; password: string; client_id: string; client_secret: string }) {
    await api.post<{ ok: boolean }>('/api/auth/login', credentials)
    await checkStatus()
  }

  async function logout() {
    await api.post<{ ok: boolean }>('/api/auth/logout')
    await checkStatus()
  }

  return {
    status,
    loading,
    checkStatus,
    login,
    logout,
  }
})
