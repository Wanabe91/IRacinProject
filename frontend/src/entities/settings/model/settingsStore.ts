import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '@/shared/api/client'

export interface ProviderState {
  kind: 'anthropic' | 'openai_compat'
  model: string
  base_url: string
  max_tool_rounds: number
  api_key: string
  key_present: boolean
}

export interface AppState {
  telemetry_dir: string
  setups_dir: string
  iracing_install: string
  default_ideal_scope: 'all' | 'session'
  auto_analyse: boolean
}

export interface TelemetryValid {
  exists: boolean
  ibt_count: number
}

export const useSettingsStore = defineStore('settings', () => {
  const loaded = ref(false)
  const busy = ref(false)
  const saved = ref(false)
  const loadError = ref('')
  const syncMsg = ref('')
  const syncing = ref(false)
  const showKey = ref(false)
  const testMsg = ref('')

  const provider = ref<ProviderState>({
    kind: 'anthropic',
    model: 'claude-sonnet-5',
    base_url: '',
    max_tool_rounds: 8,
    api_key: '',
    key_present: false,
  })

  const app = ref<AppState>({
    telemetry_dir: '',
    setups_dir: '',
    iracing_install: '',
    default_ideal_scope: 'all',
    auto_analyse: false,
  })

  const telemetryDefault = ref('')
  const telemetryValid = ref<TelemetryValid>({ exists: false, ibt_count: 0 })

  async function loadSettings() {
    loadError.value = ''
    try {
      const data = await api.get<any>('/api/settings')
      provider.value = {
        kind: data.provider.kind || 'anthropic',
        model: data.provider.model || '',
        base_url: data.provider.base_url || '',
        max_tool_rounds: data.provider.max_tool_rounds || 8,
        api_key: '',
        key_present: data.provider.key_present,
      }
      app.value = { ...data.app }
      telemetryDefault.value = data.telemetry_default || ''
      telemetryValid.value = data.telemetry_valid || { exists: false, ibt_count: 0 }
      loaded.value = true
    } catch (e: any) {
      loadError.value = 'Failed to load settings: ' + (e.message || String(e))
    }
  }

  async function validateTelemetryPath() {
    const path = app.value.telemetry_dir || telemetryDefault.value
    if (!path) return
    try {
      telemetryValid.value = await api.get<TelemetryValid>(`/api/settings/validate?path=${encodeURIComponent(path)}`)
    } catch {
      telemetryValid.value = { exists: false, ibt_count: 0 }
    }
  }

  async function saveAll() {
    if (busy.value) return
    busy.value = true
    saved.value = false
    try {
      const pRes = await api.put<{ saved: boolean; key_present: boolean }>('/api/settings/provider', {
        kind: provider.value.kind,
        model: provider.value.model,
        base_url: provider.value.base_url,
        max_tool_rounds: provider.value.max_tool_rounds,
        api_key: provider.value.api_key || undefined,
      })
      provider.value.key_present = pRes.key_present
      provider.value.api_key = ''

      const aRes = await api.put<{ saved: boolean; telemetry_valid: TelemetryValid }>('/api/settings/app', app.value)
      telemetryValid.value = aRes.telemetry_valid

      saved.value = true
      setTimeout(() => {
        saved.value = false
      }, 3000)
    } catch (e: any) {
      alert('Save failed: ' + (e.message || String(e)))
    } finally {
      busy.value = false
    }
  }

  async function deleteKey() {
    try {
      await api.delete(`/api/settings/provider/key?kind=${provider.value.kind}`)
      provider.value.key_present = false
    } catch (e: any) {
      alert('Failed to delete key: ' + (e.message || String(e)))
    }
  }

  async function testProvider() {
    testMsg.value = 'Testing…'
    try {
      const res = await api.post<{ ok: boolean; error?: string }>('/api/settings/provider/test', {
        kind: provider.value.kind,
        model: provider.value.model,
        base_url: provider.value.base_url,
        api_key: provider.value.api_key || undefined,
      })
      if (res.ok) {
        testMsg.value = 'Connection successful ✓'
      } else {
        testMsg.value = 'Test failed: ' + res.error
      }
    } catch (e: any) {
      testMsg.value = 'Test failed: ' + (e.message || String(e))
    }
  }

  return {
    loaded,
    busy,
    saved,
    loadError,
    syncMsg,
    syncing,
    showKey,
    testMsg,
    provider,
    app,
    telemetryDefault,
    telemetryValid,
    loadSettings,
    validateTelemetryPath,
    saveAll,
    deleteKey,
    testProvider,
  }
})
