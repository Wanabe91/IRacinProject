<template>
  <div class="panel accent eng-panel">
    <div class="panel-head" style="margin-bottom:12px">
      <div style="display:flex;align-items:center;gap:10px">
        <span class="title-dot"></span>
        <div class="panel-title lit">Race Engineer (AI)</div>
      </div>
    </div>

    <div class="eng-body">
      <div v-if="aiStore.aiStatus && !aiStore.aiStatus.configured" class="eng-note">
        Инженер не подключён. Задай провайдера на <a href="/settings">странице настроек</a>.
      </div>

      <template v-else-if="aiStore.aiStatus">
        <div v-if="(aiStore.aiStatus as any)?.kind === 'anthropic' && !(aiStore.aiStatus as any)?.key_present" class="eng-err">
          Ключ ({{ (aiStore.aiStatus as any)?.api_key_env || '—' }}) не найден в окружении сервера — разбор не запустится.
        </div>

        <div class="eng-chat-layout">
          <!-- Left Sidebar: History of chats sorted by time -->
          <aside class="eng-sidebar">
            <div class="sidebar-actions">
              <button
                type="button"
                class="eng-btn new-chat-btn"
                :disabled="aiStore.engineerRunning || aiStore.loadingThread"
                @click="startNewChat"
              >
                + Новый чат
              </button>

              <button
                type="button"
                class="eng-btn action-btn"
                :disabled="aiStore.engineerRunning || aiStore.loadingThread"
                @click="runEngineer"
              >
                {{ aiStore.selectedThreadId ? 'Пересобрать' : 'Разобрать круг' }}
              </button>
            </div>

            <div class="sidebar-header">
              <span class="sidebar-title" title="Все чаты для выбранной связки Машина + Трасса">Чаты (Машина + Трасса)</span>
              <span class="sidebar-count" v-if="aiStore.sortedThreads.length">{{ aiStore.sortedThreads.length }}</span>
            </div>

            <div class="chat-list" v-if="aiStore.sortedThreads && aiStore.sortedThreads.length">
              <div
                v-for="t in aiStore.sortedThreads"
                :key="t.id"
                class="chat-item"
                :class="{ active: aiStore.selectedThreadId === t.id }"
                @click="selectThread(t.id)"
              >
                <div class="chat-item-main">
                  <span class="chat-item-title">{{ t.title || `Чат #${t.id}` }}</span>
                  <span class="chat-item-time" v-if="t.created_at">{{ formatTime(t.created_at) }}</span>
                </div>
                <div class="chat-item-sub">
                  <span class="chat-item-meta" :class="{ current: t.session_id === sessionStore.activeSessionId }">
                    📍 {{ t.session_type || 'Сессия' }} #{{ t.session_id }}
                    <span v-if="t.session_id === sessionStore.activeSessionId" class="current-tag"> (Текущая)</span>
                  </span>
                  <button
                    type="button"
                    class="chat-item-del"
                    title="Удалить чат"
                    @click.stop="confirmDeleteThread(t.id)"
                  >
                    ✕
                  </button>
                </div>
              </div>
            </div>
            <div v-else class="sidebar-empty">
              Чатов пока нет
            </div>
          </aside>

          <!-- Main Chat Window -->
          <main class="eng-chat-main">
            <div class="chat-header">
              <div class="chat-header-title">
                <span class="chat-icon">🏎️</span>
                <span>{{ activeThreadTitle }}</span>
              </div>
            </div>

            <!-- Scrollable Feed -->
            <div class="chat-feed" ref="feedRef">
              <!-- Empty state -->
              <div v-if="!aiStore.loadingThread && !aiStore.engineerRunning && !hasMessages && !aiStore.engineerText" class="chat-empty">
                <div class="empty-icon">🤖</div>
                <div class="empty-title">Гонка и Телеметрия под контролем ИИ</div>
                <div class="empty-desc">
                  Нажмите «Разобрать круг» или задайте вопрос ниже, чтобы инженер проанализировал телеметрию и сетап.
                </div>
                <button
                  type="button"
                  class="eng-btn"
                  style="margin-top: 12px"
                  :disabled="aiStore.engineerRunning || aiStore.loadingThread"
                  @click="runEngineer"
                >
                  Разобрать круг
                </button>
              </div>

              <!-- Loading state -->
              <div v-if="aiStore.loadingThread" class="chat-loading">
                <span class="eng-thinking-pulse"></span>
                <span>Загрузка диалога…</span>
              </div>

              <!-- Messages list -->
              <template v-else-if="hasMessages">
                <div
                  v-for="(msg, idx) in formattedMessages"
                  :key="msg.id || idx"
                  class="chat-bubble-wrap"
                  :class="msg.role"
                >
                  <div class="bubble-avatar">
                    {{ msg.role === 'user' ? '🏎️' : '🤖' }}
                  </div>
                  <div class="bubble-content">
                    <div class="bubble-header">
                      <span class="bubble-author">{{ msg.role === 'user' ? 'Вы' : 'Race Engineer' }}</span>
                      <span class="bubble-time" v-if="msg.created_at">{{ formatTime(msg.created_at) }}</span>
                    </div>
                    <div
                      v-if="msg.role === 'assistant'"
                      class="eng-answer"
                      :class="{ streaming: aiStore.engineerRunning && idx === formattedMessages.length - 1 }"
                      v-html="renderMarkdown(msg.content)"
                    ></div>
                    <div v-else class="user-text">
                      {{ msg.content }}
                    </div>
                  </div>
                </div>
              </template>

              <!-- Fallback if only engineerText without chatMessages array -->
              <template v-else-if="aiStore.engineerText">
                <div class="chat-bubble-wrap assistant">
                  <div class="bubble-avatar">🤖</div>
                  <div class="bubble-content">
                    <div class="bubble-header">
                      <span class="bubble-author">Race Engineer</span>
                    </div>
                    <div
                      class="eng-answer"
                      :class="{ streaming: aiStore.engineerRunning }"
                      v-html="renderMarkdown(aiStore.engineerText)"
                    ></div>
                  </div>
                </div>
              </template>

              <!-- Activity indicator -->
              <div v-if="aiStore.engineerRunning || aiStore.toolActivity" class="eng-activity-bar">
                <span class="eng-thinking-pulse"></span>
                <span class="eng-activity-text">
                  {{ aiStore.toolActivity || 'Инженер размышляет над решением…' }}
                </span>
              </div>

              <!-- Error bar -->
              <div v-if="aiStore.engineerError" class="eng-err-box">
                {{ aiStore.engineerError }}
              </div>
            </div>

            <!-- Chat Input Bar -->
            <div class="chat-input-bar">
              <input
                v-model="aiStore.askText"
                type="text"
                placeholder="Спросить инженера по кругу, сетапу или времени…"
                :disabled="aiStore.engineerRunning"
                @keyup.enter="askEngineer"
              />
              <button
                type="button"
                class="eng-btn"
                :disabled="aiStore.engineerRunning || !aiStore.askText.trim()"
                @click="askEngineer"
              >
                Отправить
              </button>
            </div>
          </main>
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import { marked } from 'marked'
import { useAiEngineerStore } from '@/entities/ai-engineer/model/aiEngineerStore'
import { useSessionStore } from '@/entities/session/model/sessionStore'

marked.setOptions({
  gfm: true,
  breaks: true,
})

const aiStore = useAiEngineerStore()
const sessionStore = useSessionStore()
const feedRef = ref<HTMLElement | null>(null)

const activeThreadTitle = computed(() => {
  if (!aiStore.selectedThreadId) return 'Новый разбор'
  const found = aiStore.trackThreads.find((t) => t.id === aiStore.selectedThreadId)
  return found?.title || `Чат #${aiStore.selectedThreadId}`
})

const hasMessages = computed(() => {
  return aiStore.chatMessages && aiStore.chatMessages.length > 0
})

const formattedMessages = computed(() => {
  return aiStore.chatMessages || []
})

function renderMarkdown(text: string): string {
  if (!text) return ''
  return marked.parse(text) as string
}

function formatTime(isoStr?: string): string {
  if (!isoStr) return ''
  try {
    const d = new Date(isoStr)
    const day = String(d.getDate()).padStart(2, '0')
    const month = String(d.getMonth() + 1).padStart(2, '0')
    const hours = String(d.getHours()).padStart(2, '0')
    const minutes = String(d.getMinutes()).padStart(2, '0')
    return `${day}.${month} ${hours}:${minutes}`
  } catch {
    return isoStr
  }
}

function getActiveSessionId(): number | null {
  return sessionStore.activeSessionId
}

function selectThread(tid: number) {
  if (aiStore.engineerRunning || aiStore.loadingThread) return
  aiStore.loadThread(tid)
}

function runEngineer() {
  const sid = getActiveSessionId()
  if (sid != null) {
    aiStore.startAnalysis(sid)
  }
}

function askEngineer() {
  const q = aiStore.askText.trim()
  const sid = getActiveSessionId()
  if (!q || sid == null) return
  aiStore.askText = ''
  aiStore.startAnalysis(sid, q)
}

function startNewChat() {
  aiStore.selectedThreadId = null
  aiStore.threadId = null
  aiStore.engineerText = ''
  aiStore.chatMessages = []
  aiStore.engineerError = ''
}

function confirmDeleteThread(tid: number) {
  const sid = getActiveSessionId()
  if (sid != null) {
    aiStore.deleteThread(tid, sid)
  }
}

watch(
  [() => aiStore.engineerText, () => aiStore.chatMessages.length, () => aiStore.toolActivity],
  async () => {
    await nextTick()
    if (feedRef.value) {
      feedRef.value.scrollTop = feedRef.value.scrollHeight
    }
  }
)
</script>

<style scoped>
.eng-panel {
  margin-top: 14px;
}

.title-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 8px rgba(255, 45, 45, 0.7);
  flex: none;
}

.provider-badge {
  font-family: var(--display);
  font-size: 11px;
  letter-spacing: 0.5px;
  color: var(--ink-3);
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 4px;
  padding: 2px 7px;
}

.eng-toggle {
  font-family: var(--display);
  font-weight: 600;
  font-size: 12px;
  letter-spacing: 2px;
  text-transform: uppercase;
  color: var(--ink-3);
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 8px;
  padding: 6px 14px;
  cursor: pointer;
}

.eng-toggle:hover {
  border-color: rgba(255, 255, 255, 0.3);
  color: var(--ink);
}

.eng-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin-top: 14px;
}

/* 2-Column Chat Layout */
.eng-chat-layout {
  display: grid;
  grid-template-columns: 280px 1fr;
  gap: 14px;
  min-height: 540px;
}

/* Left Sidebar */
.eng-sidebar {
  background: rgba(0, 0, 0, 0.25);
  border: 1px solid var(--edge);
  border-radius: 10px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: 560px;
  overflow: hidden;
}

.sidebar-actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.sidebar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 6px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.sidebar-title {
  font-family: var(--display);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 1.5px;
  text-transform: uppercase;
  color: var(--ink-3);
}

.sidebar-count {
  font-family: var(--display);
  font-size: 10px;
  font-weight: 700;
  background: rgba(255, 255, 255, 0.08);
  color: var(--ink-2);
  padding: 1px 6px;
  border-radius: 10px;
}

.chat-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  overflow-y: auto;
  flex: 1;
  padding-right: 2px;
}

.chat-item {
  padding: 9px 11px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.06);
  cursor: pointer;
  transition: all 0.15s ease;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.chat-item:hover {
  background: rgba(255, 255, 255, 0.07);
  border-color: rgba(255, 255, 255, 0.15);
}

.chat-item.active {
  background: rgba(255, 45, 45, 0.12);
  border-color: rgba(255, 45, 45, 0.4);
}

.chat-item-main {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
}

.chat-item-title {
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  color: #fff;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chat-item-time {
  font-size: 10px;
  color: var(--ink-3);
  white-space: nowrap;
}

.chat-item-sub {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.chat-item-meta {
  font-size: 11px;
  color: var(--ink-3);
}

.chat-item-meta.current {
  color: #ff7a7a;
  font-weight: 600;
}

.current-tag {
  font-size: 10px;
  opacity: 0.9;
}

.chat-item-del {
  border: none;
  background: transparent;
  color: var(--ink-3);
  font-size: 13px;
  cursor: pointer;
  padding: 2px 5px;
  border-radius: 4px;
  opacity: 0.5;
  transition: all 0.15s ease;
}

.chat-item-del:hover {
  color: #ff5555;
  opacity: 1;
  background: rgba(255, 0, 0, 0.15);
}

.sidebar-empty {
  font-size: 12px;
  color: var(--ink-3);
  text-align: center;
  padding: 20px 0;
}

/* Main Chat Area */
.eng-chat-main {
  background: rgba(0, 0, 0, 0.3);
  border: 1px solid var(--edge);
  border-radius: 10px;
  display: flex;
  flex-direction: column;
  height: 560px;
  overflow: hidden;
}

.chat-header {
  padding: 10px 14px;
  border-bottom: 1px solid var(--edge);
  background: rgba(255, 255, 255, 0.02);
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.chat-header-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-family: var(--display);
  font-weight: 700;
  font-size: 14px;
  color: #fff;
}

.chat-icon {
  font-size: 15px;
}

.chat-feed {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.chat-empty {
  margin: auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  max-width: 360px;
  padding: 20px;
}

.empty-icon {
  font-size: 42px;
  margin-bottom: 8px;
}

.empty-title {
  font-family: var(--display);
  font-weight: 700;
  font-size: 15px;
  color: #fff;
  margin-bottom: 6px;
}

.empty-desc {
  font-size: 13px;
  color: var(--ink-3);
  line-height: 1.4;
}

.chat-loading {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--ink-3);
  font-size: 13px;
  margin: auto;
}

.chat-bubble-wrap {
  display: flex;
  gap: 10px;
  max-width: 88%;
}

.chat-bubble-wrap.user {
  align-self: flex-end;
  flex-direction: row-reverse;
}

.chat-bubble-wrap.assistant {
  align-self: flex-start;
  width: 100%;
}

.bubble-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.12);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 14px;
  flex-shrink: 0;
}

.bubble-content {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.user .bubble-content {
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 12px 12px 2px 12px;
  padding: 10px 14px;
}

.assistant .bubble-content {
  background: rgba(18, 18, 22, 0.9);
  border: 1px solid rgba(255, 45, 45, 0.25);
  border-radius: 12px 12px 12px 2px;
  padding: 12px 16px;
  width: 100%;
}

.bubble-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.bubble-author {
  font-family: var(--display);
  font-weight: 700;
  font-size: 11px;
  letter-spacing: 0.5px;
  color: var(--ink-3);
  text-transform: uppercase;
}

.assistant .bubble-author {
  color: #ff7a7a;
}

.bubble-time {
  font-size: 10px;
  color: var(--ink-3);
}

.user-text {
  font-size: 14px;
  color: #fff;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-word;
}

.eng-answer {
  line-height: 1.6;
  font-size: 14px;
  color: var(--ink-2);
  min-height: 22px;
}

.eng-answer :deep(.md-p) {
  margin-bottom: 8px;
}

.eng-answer :deep(.md-h1),
.eng-answer :deep(.md-h2),
.eng-answer :deep(.md-h3) {
  font-family: var(--display);
  font-weight: 700;
  color: #fff;
  margin: 12px 0 6px 0;
  letter-spacing: 0.5px;
}

.eng-answer :deep(.md-h1) {
  font-size: 16px;
  border-bottom: 1px solid var(--edge);
  padding-bottom: 4px;
}

.eng-answer :deep(.md-h2) {
  font-size: 15px;
  color: #ff7a7a;
}

.eng-answer :deep(.md-h3) {
  font-size: 14px;
  color: #cfcfcf;
}

.eng-answer :deep(.md-inline-code) {
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.15);
  border-radius: 4px;
  padding: 2px 6px;
  font-family: monospace;
  font-size: 13px;
  color: #ff7a7a;
}

.eng-answer.streaming::after {
  content: "▍";
  color: var(--accent);
  animation: eng-blink 1s steps(1) infinite;
}

@keyframes eng-blink {
  50% {
    opacity: 0;
  }
}

.eng-btn {
  font-family: var(--display);
  font-weight: 700;
  font-size: 12px;
  letter-spacing: 1px;
  text-transform: uppercase;
  color: #ffdada;
  background: rgba(255, 45, 45, 0.16);
  border: 1px solid rgba(255, 45, 45, 0.4);
  border-radius: 8px;
  padding: 8px 14px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.eng-btn:hover:not(:disabled) {
  background: rgba(255, 45, 45, 0.28);
  color: #fff;
}

.eng-btn:disabled {
  opacity: 0.45;
  cursor: default;
}

.eng-btn.new-chat-btn {
  background: rgba(255, 255, 255, 0.06);
  border-color: rgba(255, 255, 255, 0.18);
  color: #fff;
}

.eng-btn.new-chat-btn:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.12);
}

.eng-btn.action-btn {
  width: 100%;
}

.eng-err-box {
  font-size: 13px;
  color: var(--bad);
  background: rgba(255, 0, 0, 0.08);
  border: 1px solid rgba(255, 0, 0, 0.25);
  padding: 8px 12px;
  border-radius: 6px;
}

.eng-note {
  font-size: 13px;
  color: var(--muted);
  line-height: 1.4;
}

.eng-note a {
  color: #ff7a7a;
}

.eng-activity-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 4px 0;
  padding: 6px 10px;
  border-radius: 6px;
  background: rgba(255, 45, 45, 0.08);
  border: 1px solid rgba(255, 45, 45, 0.25);
}

.eng-activity-text {
  font-family: var(--display);
  font-size: 12px;
  font-weight: 600;
  color: var(--accent-soft);
  letter-spacing: 0.5px;
}

.eng-thinking-pulse {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 10px rgba(255, 45, 45, 0.8);
  animation: eng-pulse 1.2s ease-in-out infinite;
  flex-shrink: 0;
}

@keyframes eng-pulse {
  0%, 100% {
    transform: scale(0.8);
    opacity: 0.5;
  }
  50% {
    transform: scale(1.3);
    opacity: 1;
  }
}

.chat-input-bar {
  display: flex;
  gap: 8px;
  padding: 12px 14px;
  border-top: 1px solid var(--edge);
  background: rgba(0, 0, 0, 0.2);
}

.chat-input-bar input {
  flex: 1;
  min-width: 0;
  font-family: var(--body);
  font-size: 13px;
  color: var(--ink-2);
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 8px;
  padding: 8px 12px;
}

.chat-input-bar input:focus-visible {
  outline: 2px solid rgba(255, 255, 255, 0.4);
  outline-offset: 1px;
}

@media (max-width: 800px) {
  .eng-chat-layout {
    grid-template-columns: 1fr;
  }

  .eng-sidebar {
    max-height: 240px;
  }

  .eng-chat-main {
    height: 440px;
  }
}
</style>
