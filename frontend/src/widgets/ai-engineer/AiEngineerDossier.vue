<template>
  <div class="ai-engineer-drawer" :class="{ open: aiStore.engineerOpen }">
    <div class="drawer-header">
      <div class="drawer-title">
        <span class="dot-accent"></span>
        <span>AI Setup Analyst</span>
      </div>
      <button class="close-btn" @click="aiStore.toggleEngineer">&times;</button>
    </div>

    <div class="drawer-body">
      <!-- Tabs -->
      <div class="eng-tabs">
        <button
          class="eng-tab"
          :class="{ on: aiStore.engTab === 'chats' }"
          @click="aiStore.engTab = 'chats'"
        >
          Chats
        </button>
        <button
          class="eng-tab"
          :class="{ on: aiStore.engTab === 'setup' }"
          @click="aiStore.engTab = 'setup'"
        >
          Setup Params
        </button>
      </div>

      <!-- Chats Tab -->
      <div v-if="aiStore.engTab === 'chats'" class="chats-view">
        <div class="thread-list">
          <div
            v-for="t in aiStore.trackThreads"
            :key="t.id"
            class="thread-item"
            :class="{ on: aiStore.selectedThreadId === t.id }"
            @click="aiStore.loadThread(t.id)"
          >
            <div class="thread-info">
              <span class="thread-name">{{ t.title || `Analysis #${t.id}` }}</span>
              <span class="thread-meta">{{ t.created_at }}</span>
            </div>
            <button
              class="thread-delete-btn"
              title="Delete thread"
              @click.stop="onDeleteThread(t.id)"
            >
              &times;
            </button>
          </div>
        </div>

        <!-- Chat Answer -->
        <div class="chat-output">
          <div v-if="aiStore.engineerRunning" class="eng-activity-bar">
            <span class="eng-thinking-pulse"></span>
            <span class="eng-activity-text">{{ aiStore.toolActivity || 'Analyst thinking…' }}</span>
          </div>

          <div v-if="aiStore.engineerError" class="eng-err">
            {{ aiStore.engineerError }}
          </div>

          <div
            v-if="aiStore.engineerText"
            class="eng-answer"
            :class="{ streaming: aiStore.engineerRunning }"
            v-html="formattedText"
          ></div>
        </div>

        <!-- Input Ask Area -->
        <div class="chat-input-area">
          <textarea
            v-model="aiStore.askText"
            placeholder="Ask AI analyst about setup or lap performance..."
            rows="2"
            @keydown.enter.prevent="submitAsk"
          ></textarea>
          <button
            class="send-btn"
            :disabled="aiStore.engineerRunning || !aiStore.askText.trim()"
            @click="submitAsk"
          >
            Send
          </button>
        </div>
      </div>

      <!-- Setup Tab -->
      <div v-else class="setup-view">
        <div v-if="aiStore.setup && aiStore.setup.length" class="setup-list">
          <div v-for="(item, idx) in aiStore.setup" :key="idx" class="setup-item">
            <span class="setup-key">{{ item.key }}</span>
            <span class="setup-val">{{ item.val }}</span>
          </div>
        </div>
        <div v-else class="empty-setup">
          No setup data for this session.
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useAiEngineerStore } from '@/entities/ai-engineer/model/aiEngineerStore'
import { useSessionStore } from '@/entities/session/model/sessionStore'

const aiStore = useAiEngineerStore()
const sessionStore = useSessionStore()

const formattedText = computed(() => {
  if (!aiStore.engineerText) return ''
  // Basic markdown formatting
  return aiStore.engineerText
    .replace(/^### (.*$)/gim, '<h3>$1</h3>')
    .replace(/^## (.*$)/gim, '<h2>$1</h2>')
    .replace(/^# (.*$)/gim, '<h1>$1</h1>')
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/g, '<em>$1</em>')
    .replace(/\n/g, '<br/>')
})

function submitAsk() {
  const q = aiStore.askText.trim()
  if (!q || !sessionStore.activeSessionId) return
  aiStore.askText = ''
  aiStore.startAnalysis(sessionStore.activeSessionId, q)
}

function onDeleteThread(tid: number) {
  if (!sessionStore.activeSessionId) return
  aiStore.deleteThread(tid, sessionStore.activeSessionId)
}
</script>

<style scoped>
.ai-engineer-drawer {
  position: fixed;
  top: 0;
  right: -420px;
  width: 400px;
  height: 100vh;
  background: rgba(14, 14, 14, 0.95);
  backdrop-filter: blur(16px);
  border-left: 1px solid var(--edge);
  box-shadow: -10px 0 30px rgba(0, 0, 0, 0.7);
  z-index: 200;
  display: flex;
  flex-direction: column;
  transition: right 0.3s cubic-bezier(0.16, 1, 0.3, 1);
}

.ai-engineer-drawer.open {
  right: 0;
}

.drawer-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 20px;
  border-bottom: 1px solid var(--edge);
}

.drawer-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-family: var(--display);
  font-size: 16px;
  font-weight: 700;
  letter-spacing: 1px;
  text-transform: uppercase;
}

.dot-accent {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 10px rgba(255, 45, 45, 0.8);
}

.close-btn {
  background: transparent;
  border: none;
  color: var(--muted);
  font-size: 24px;
  cursor: pointer;

  &:hover {
    color: var(--ink);
  }
}

.drawer-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  padding: 16px;
  overflow-y: auto;
}

.eng-tabs {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.eng-tab {
  flex: 1;
  padding: 6px 12px;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid var(--edge);
  border-radius: 6px;
  color: var(--muted);
  font-family: var(--display);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 1px;
  text-transform: uppercase;
  transition: all 0.15s ease;
}

.eng-tab.on {
  background: rgba(255, 45, 45, 0.15);
  border-color: rgba(255, 45, 45, 0.4);
  color: #fff;
}

.chats-view {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.thread-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 180px;
  overflow-y: auto;
}

.thread-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.02);
  border: 1px solid transparent;
  cursor: pointer;
}

.thread-item.on {
  background: rgba(255, 45, 45, 0.1);
  border-color: rgba(255, 45, 45, 0.3);
}

.thread-name {
  font-size: 13px;
  color: var(--ink-2);
}

.thread-meta {
  font-size: 11px;
  color: var(--muted);
}

.thread-delete-btn {
  background: transparent;
  border: none;
  color: var(--muted);
  font-size: 16px;
  cursor: pointer;

  &:hover {
    color: var(--bad);
  }
}

.chat-output {
  flex: 1;
  overflow-y: auto;
  background: rgba(0, 0, 0, 0.3);
  border: 1px solid var(--edge);
  border-radius: 8px;
  padding: 12px;
  min-height: 180px;
}

.chat-input-area {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}

textarea {
  flex: 1;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid var(--edge);
  border-radius: 6px;
  color: var(--ink);
  padding: 8px;
  font-family: var(--body);
  font-size: 13px;
  resize: none;
}

.send-btn {
  padding: 0 16px;
  background: var(--accent);
  border: none;
  border-radius: 6px;
  color: #fff;
  font-family: var(--display);
  font-weight: 700;
  letter-spacing: 1px;
  text-transform: uppercase;
}

.send-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.setup-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.setup-item {
  display: flex;
  justify-content: space-between;
  padding: 6px 8px;
  background: rgba(255, 255, 255, 0.02);
  border-radius: 4px;
  font-size: 13px;
}

.setup-key {
  color: var(--muted);
}

.setup-val {
  color: var(--ink);
}

.empty-setup {
  text-align: center;
  color: var(--muted);
  font-size: 13px;
  padding: 20px;
}
</style>
