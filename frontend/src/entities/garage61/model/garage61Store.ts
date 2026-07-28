import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '@/shared/api/client'

export interface Garage61Status {
  authenticated: boolean
  client_id: string | null
  redirect_uri: string | null
  online: boolean
}

export const useGarage61Store = defineStore('garage61', () => {
  const status = ref<Garage61Status>({
    authenticated: false,
    client_id: null,
    redirect_uri: null,
    online: false,
  })
  const loading = ref(false)

  async function checkStatus() {
    loading.value = true
    try {
      const data = await api.get<Garage61Status>('/api/garage61/status')
      status.value = data
    } catch (e) {
      console.error('Failed to fetch Garage61 status', e)
    } finally {
      loading.value = false
    }
  }

  async function login() {
    const res = await api.get<{ authorize_url: string; state: string }>('/api/garage61/authorize')
    window.location.href = res.authorize_url
  }

  async function saveApp(clientId: string, clientSecret: string) {
    const res = await api.put<{ saved: boolean; secret_present: boolean }>(
      '/api/garage61/credentials',
      { client_id: clientId, client_secret: clientSecret },
    )
    await checkStatus()
    return res
  }

  async function logout() {
    await api.post<{ ok: boolean }>('/api/garage61/logout')
    await checkStatus()
  }

  return {
    status,
    loading,
    checkStatus,
    login,
    saveApp,
    logout,
  }
})
