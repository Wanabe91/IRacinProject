<template>
  <div class="panel accent eng-panel">
    <div class="panel-head" style="margin-bottom:0">
      <div style="display:flex;align-items:center;gap:8px">
        <span class="title-dot"></span>
        <div class="panel-title lit">Race Engineer</div>
      </div>
      <button type="button" class="eng-toggle" @click="aiStore.toggleEngineer">
        {{ aiStore.engineerOpen ? 'Свернуть' : 'Открыть' }}
      </button>
    </div>

    <div v-if="aiStore.engineerOpen" class="eng-body">
      <div class="eng-grid">
        <div>
          <div class="setup-header">
            <div class="panel-title">
              Setup <span v-if="aiStore.setup && aiStore.setup.length" class="panel-note">({{ filteredSetup.length }})</span>
            </div>
            <input
              v-if="aiStore.setup && aiStore.setup.length"
              v-model="setupQuery"
              type="text"
              class="setup-search"
              placeholder="Поиск по сетапу…"
            />
          </div>
          <div v-if="aiStore.setup && aiStore.setup.length" class="eng-setup">
            <div v-for="(group, category) in groupedSetup" :key="category" class="setup-group">
              <div class="setup-group-title">{{ category }}</div>
              <div v-for="p in group" :key="p.path || p.key" class="setup-row">
                <span class="setup-key" :title="p.path || p.key">{{ p.shortKey || p.key }}</span>
                <span class="setup-val">{{ p.raw || p.val }}</span>
              </div>
            </div>
            <div v-if="!filteredSetup.length" class="eng-note" style="padding:10px 0">
              Ничего не найдено по запросу «{{ setupQuery }}».
            </div>
          </div>
          <div v-else class="eng-note">
            Сетап не считан из <code>.ibt</code>. Запусти <code>iracing-coach reparse</code>.
          </div>
        </div>

        <div>
          <div v-if="aiStore.aiStatus && !aiStore.aiStatus.configured" class="eng-note">
            Инженер не подключён. Задай провайдера на <a href="/settings">странице настроек</a>.
          </div>

          <template v-else-if="aiStore.aiStatus">
            <div v-if="(aiStore.aiStatus as any)?.kind === 'anthropic' && !(aiStore.aiStatus as any)?.key_present" class="eng-err">
              Ключ ({{ (aiStore.aiStatus as any)?.api_key_env || '—' }}) не найден в окружении сервера — разбор не запустится.
            </div>

            <div class="eng-actions">
              <button type="button" class="eng-btn" :disabled="aiStore.engineerRunning || aiStore.loadingThread" @click="runEngineer">
                {{ aiStore.selectedThreadId ? 'Пересобрать' : 'Разобрать' }}
              </button>
              <select
                v-if="aiStore.trackThreads && aiStore.trackThreads.length"
                v-model="aiStore.selectedThreadId"
                class="thread-select"
                aria-label="История чатов"
                @change="aiStore.loadThread(aiStore.selectedThreadId!)"
              >
                <option v-for="t in aiStore.trackThreads" :key="t.id" :value="t.id">
                  {{ t.title || `Analysis #${t.id}` }}
                </option>
              </select>
              <span class="panel-note">{{ (aiStore.aiStatus as any)?.kind || aiStore.aiStatus.provider_kind }} · {{ aiStore.aiStatus.model }}</span>
            </div>

            <div v-if="aiStore.engineerRunning || aiStore.loadingThread || aiStore.toolActivity" class="eng-activity-bar">
              <span class="eng-thinking-pulse"></span>
              <span class="eng-activity-text">
                {{ aiStore.loadingThread ? 'Загрузка истории диалога…' : (aiStore.toolActivity || 'Инженер размышляет над решением…') }}
              </span>
            </div>

            <div class="eng-answer" :class="{ streaming: aiStore.engineerRunning }" v-html="renderedEngineerText"></div>
            <div v-if="aiStore.engineerError" class="eng-err">{{ aiStore.engineerError }}</div>

            <div v-if="aiStore.selectedThreadId" class="eng-ask">
              <input
                v-model="aiStore.askText"
                type="text"
                placeholder="Спросить инженера…"
                :disabled="aiStore.engineerRunning"
                @keyup.enter="askEngineer"
              />
              <button
                type="button"
                class="eng-btn secondary"
                :disabled="aiStore.engineerRunning || !aiStore.askText.trim()"
                @click="askEngineer"
              >
                Спросить
              </button>
            </div>
          </template>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { useAiEngineerStore } from '@/entities/ai-engineer/model/aiEngineerStore'
import { useSessionStore } from '@/entities/session/model/sessionStore'

const aiStore = useAiEngineerStore()
const sessionStore = useSessionStore()

const setupQuery = ref('')

const filteredSetup = computed(() => {
  if (!aiStore.setup) return []
  const q = setupQuery.value.trim().toLowerCase()
  if (!q) return aiStore.setup
  return aiStore.setup.filter((p: any) => {
    const k = (p.path || p.key || '').toLowerCase()
    const v = (p.raw || p.val || '').toLowerCase()
    return k.includes(q) || v.includes(q)
  })
})

const groupedSetup = computed(() => {
  const groups: Record<string, any[]> = {}
  for (const item of filteredSetup.value) {
    const cat = String((item as any).category || 'General')
    if (!groups[cat]) groups[cat] = []
    groups[cat].push(item)
  }
  return groups
})

const renderedEngineerText = computed(() => {
  if (!aiStore.engineerText) return ''
  return aiStore.engineerText
    .replace(/^### (.*$)/gim, '<h3 class="md-h3">$1</h3>')
    .replace(/^## (.*$)/gim, '<h2 class="md-h2">$1</h2>')
    .replace(/^# (.*$)/gim, '<h1 class="md-h1">$1</h1>')
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.*?)\*/g, '<em>$1</em>')
    .replace(/`([^`]+)`/g, '<code class="md-inline-code">$1</code>')
    .replace(/\n/g, '<br/>')
})

function runEngineer() {
  if (sessionStore.activeSessionId != null) {
    aiStore.startAnalysis(sessionStore.activeSessionId)
  }
}

function askEngineer() {
  const q = aiStore.askText.trim()
  if (!q || sessionStore.activeSessionId == null) return
  aiStore.askText = ''
  aiStore.startAnalysis(sessionStore.activeSessionId, q)
}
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

.eng-grid {
  display: grid;
  grid-template-columns: 1fr 1.5fr;
  gap: 18px;
  align-items: start;
}

.eng-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
  margin-bottom: 10px;
}

.eng-btn {
  font-family: var(--display);
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 1px;
  text-transform: uppercase;
  color: #ffdada;
  background: rgba(255, 45, 45, 0.16);
  border: 1px solid rgba(255, 45, 45, 0.4);
  border-radius: 8px;
  padding: 8px 16px;
  cursor: pointer;
}

.eng-btn:hover:not(:disabled) {
  background: rgba(255, 45, 45, 0.26);
  color: #fff;
}

.eng-btn:disabled {
  opacity: 0.45;
  cursor: default;
}

.eng-btn.secondary {
  background: rgba(255, 255, 255, 0.04);
  border-color: rgba(255, 255, 255, 0.14);
  color: var(--ink-2);
}

.eng-btn.secondary:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.08);
  color: var(--ink);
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

.eng-err {
  font-size: 13px;
  color: var(--bad);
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
  margin: 8px 0;
  padding: 6px 10px;
  border-radius: 6px;
  background: rgba(255, 45, 45, 0.08);
  border: 1px solid rgba(255, 45, 45, 0.25);
}

.eng-activity-text {
  font-family: var(--display);
  font-size: 13px;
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

.thread-select {
  font-family: var(--display);
  font-weight: 600;
  font-size: 12px;
  color: var(--ink-2);
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 6px;
  padding: 5px 8px;
  cursor: pointer;
  max-width: 220px;
}

.setup-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.setup-search {
  font-family: var(--body);
  font-size: 12px;
  color: var(--ink-2);
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 6px;
  padding: 3px 8px;
  width: 130px;
  transition: all 0.15s ease;
}

.setup-search:focus {
  outline: none;
  border-color: rgba(255, 45, 45, 0.4);
  background: rgba(255, 255, 255, 0.07);
}

.eng-setup {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 380px;
  overflow-y: auto;
  padding-right: 4px;
}

.setup-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.setup-group-title {
  font-family: var(--display);
  font-weight: 700;
  font-size: 11px;
  letter-spacing: 2px;
  color: var(--muted);
  text-transform: uppercase;
  padding: 2px 4px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  margin-bottom: 3px;
}

.setup-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 3px 6px;
  border-radius: 4px;
  font-size: 12px;
  transition: background 0.15s ease;
}

.setup-row:hover {
  background: rgba(255, 255, 255, 0.04);
}

.setup-key {
  color: #a8a8a8;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  margin-right: 8px;
}

.setup-val {
  color: #fff;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.eng-ask {
  display: flex;
  gap: 8px;
  margin-top: 12px;
}

.eng-ask input {
  flex: 1;
  min-width: 0;
  font-family: var(--body);
  font-size: 14px;
  color: var(--ink-2);
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 8px;
  padding: 8px 12px;
}

.eng-ask input:focus-visible {
  outline: 2px solid rgba(255, 255, 255, 0.4);
  outline-offset: 1px;
}

@media (max-width: 900px) {
  .eng-grid {
    grid-template-columns: 1fr;
  }
}
</style>
