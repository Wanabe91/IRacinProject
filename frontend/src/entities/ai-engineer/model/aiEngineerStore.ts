import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { api, ApiError } from '@/shared/api/client'

export interface AiStatus {
  configured: boolean
  provider_kind: string
  model: string
  default_question: string
}

export interface SetupItem {
  key: string
  val: unknown
  [key: string]: unknown
}

export interface ThreadItem {
  id: number
  session_id: number
  created_at: string
  title?: string
  message_count?: number
}

export const useAiEngineerStore = defineStore('aiEngineer', () => {
  const engineerOpen = ref(false)
  const aiStatus = ref<AiStatus | null>(null)
  const setup = ref<SetupItem[]>([])
  const trackThreads = ref<ThreadItem[]>([])
  const selectedThreadId = ref<number | null>(null)
  const threadId = ref<number | null>(null)

  const engineerText = ref('')
  const toolActivity = ref('')
  const engineerRunning = ref(false)
  const engineerError = ref('')
  const loadingThread = ref(false)
  const askText = ref('')
  const engTab = ref<'chats' | 'setup'>('chats')

  let engSeq = 0
  let threadsSeq = 0

  function toggleEngineer() {
    engineerOpen.value = !engineerOpen.value
  }

  async function refreshThreads(sessionId: number, trackId?: number, carId?: number) {
    if (!sessionId) return []
    const url = trackId && carId
      ? `/api/tracks/${trackId}/cars/${carId}/threads`
      : `/api/sessions/${sessionId}/threads`
    const seq = ++threadsSeq
    try {
      const threads = await api.get<ThreadItem[]>(url)
      if (seq === threadsSeq) trackThreads.value = threads
      return threads
    } catch {
      if (seq === threadsSeq) trackThreads.value = []
      return []
    }
  }

  async function loadEngineerContext(sessionId: number, trackId?: number, carId?: number) {
    if (!sessionId) return
    loadingThread.value = true
    try {
      const [status, setupResp] = await Promise.all([
        api.get<AiStatus>('/api/ai/status'),
        api.get<{ setup: SetupItem[] }>(`/api/sessions/${sessionId}/setup`).catch(() => ({ setup: [] })),
      ])
      aiStatus.value = status
      setup.value = setupResp.setup || []

      const threads = await refreshThreads(sessionId, trackId, carId)
      const sessionThread = threads.find((t) => t.session_id === sessionId)
      const targetThread = sessionThread || (threads.length ? threads[0] : null)

      if (targetThread) {
        await loadThread(targetThread.id)
      } else {
        threadId.value = null
        selectedThreadId.value = null
        engineerText.value = ''
      }
    } catch (e) {
      console.error('Failed to load engineer context', e)
    } finally {
      loadingThread.value = false
    }
  }

  async function loadThread(tid: number) {
    if (!tid) return
    loadingThread.value = true
    try {
      const data = await api.get<{ messages: Array<{ role: string; content: string }> }>(`/api/threads/${tid}`)
      threadId.value = tid
      selectedThreadId.value = tid

      const seedQuestion = aiStatus.value?.default_question || ''
      const textParts: string[] = []
      for (const m of data.messages || []) {
        if (m.role === 'user' && m.content) {
          let userQ = m.content
          if (userQ.includes('---\n')) {
            userQ = userQ.split('---\n').pop()!.trim()
          }
          if (userQ && !userQ.startsWith('# Досье') && userQ !== seedQuestion) {
            textParts.push(`> **Вопрос:** ${userQ}`)
          }
        } else if (m.role === 'assistant' && m.content) {
          textParts.push(m.content)
        }
      }
      engineerText.value = textParts.join('\n\n')
    } catch (err: unknown) {
      engineerError.value = `Не удалось загрузить чат: ${err instanceof Error ? err.message : String(err)}`
    } finally {
      loadingThread.value = false
    }
  }

  async function deleteThread(tid: number, sessionId: number, trackId?: number, carId?: number) {
    try {
      await api.delete(`/api/threads/${tid}`)
      if (threadId.value === tid) {
        threadId.value = null
        selectedThreadId.value = null
        engineerText.value = ''
      }
      const threads = await refreshThreads(sessionId, trackId, carId)
      if (!threadId.value && threads.length) {
        await loadThread(threads[0].id)
      }
    } catch (err: unknown) {
      engineerError.value = `Не удалось удалить чат: ${err instanceof Error ? err.message : String(err)}`
    }
  }

  async function startAnalysis(sessionId: number, question = '') {
    if (engineerRunning.value) return
    engineerRunning.value = true
    engineerError.value = ''
    toolActivity.value = ''
    if (!threadId.value) engineerText.value = ''
    else if (question) engineerText.value += `\n\n> **Вопрос:** ${question}\n\n`

    const seq = ++engSeq
    const url = threadId.value
      ? `/api/threads/${threadId.value}/ask`
      : `/api/sessions/${sessionId}/dossier`

    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question }),
      })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new ApiError(response.status, body?.detail ?? response.statusText)
      }
      const reader = response.body?.getReader()
      if (!reader) return
      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const parts = buffer.split('\n\n')
        buffer = parts.pop() || ''
        for (const block of parts) {
          if (!block.trim()) continue
          for (const line of block.split('\n')) {
            if (line.startsWith('data: ')) {
              try {
                const evt = JSON.parse(line.slice(6))
                if (seq === engSeq) applyFrame(evt, sessionId)
              } catch {
                // ignore SSE json error
              }
            }
          }
        }
      }
    } catch (err: unknown) {
      if (seq === engSeq) {
        engineerError.value = `Ошибка анализа: ${err instanceof Error ? err.message : String(err)}`
        engineerRunning.value = false
      }
    }
  }

  function applyFrame(evt: any, sessionId: number) {
    if (evt.type === 'text') {
      engineerText.value += evt.text
    } else if (evt.type === 'tool') {
      const bits = Object.entries(evt.arguments || {}).map(([k, v]) => `${k}=${v}`).join(' ')
      toolActivity.value = `инженер смотрит: ${evt.name}${bits ? ' ' + bits : ''}`
    } else if (evt.type === 'truncated') {
      toolActivity.value = `достигнут потолок раундов (${evt.rounds})`
    } else if (evt.type === 'done') {
      threadId.value = evt.thread_id
      selectedThreadId.value = evt.thread_id
      if (!trackThreads.value.some((t) => t.id === evt.thread_id)) {
        refreshThreads(sessionId)
      }
      toolActivity.value = ''
      engineerRunning.value = false
    } else if (evt.type === 'title') {
      const known = trackThreads.value.find((t) => t.id === evt.thread_id)
      if (known) known.title = evt.title
      else refreshThreads(sessionId)
    } else if (evt.type === 'error') {
      engineerError.value = evt.detail
      engineerRunning.value = false
    }
  }

  return {
    engineerOpen,
    aiStatus,
    setup,
    trackThreads,
    selectedThreadId,
    threadId,
    engineerText,
    toolActivity,
    engineerRunning,
    engineerError,
    loadingThread,
    askText,
    engTab,
    toggleEngineer,
    refreshThreads,
    loadEngineerContext,
    loadThread,
    deleteThread,
    startAnalysis,
  }
})
