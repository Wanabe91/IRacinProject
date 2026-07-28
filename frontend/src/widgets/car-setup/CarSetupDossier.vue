<template>
  <div class="panel setup-panel">
    <!-- Шапка панели -->
    <div class="panel-head">
      <div style="display:flex;align-items:center;gap:10px">
        <span class="setup-dot"></span>
        <div class="panel-title">Car Setup Dossier</div>
        <span v-if="aiStore.setup && aiStore.setup.length" class="panel-note">
          ({{ filteredSetup.length }} параметров в {{ Object.keys(groupedSetup).length }} узлах)
        </span>
      </div>

      <div class="head-controls">
        <!-- Переключатель режима отображения -->
        <div class="view-mode-toggle">
          <button
            type="button"
            class="mode-btn"
            :class="{ active: viewMode === 'diagram' }"
            @click="viewMode = 'diagram'"
            title="Интерактивная схема болида"
          >
            🏎️ Схема
          </button>
          <button
            type="button"
            class="mode-btn"
            :class="{ active: viewMode === 'grid' }"
            @click="viewMode = 'grid'"
            title="Группировка по узлам"
          >
            📊 Категории
          </button>
        </div>

        <input
          v-if="aiStore.setup && aiStore.setup.length"
          v-model="setupQuery"
          type="text"
          class="setup-search"
          placeholder="Поиск по сетапу (напр. Camber, Wing, TC)…"
        />
      </div>
    </div>

    <div class="setup-body">
      <div v-if="aiStore.setup && aiStore.setup.length">
        
        <!-- ИНТЕРАКТИВНАЯ 2D СХЕМА ШАССИ -->
        <div v-if="viewMode === 'diagram'" class="diagram-section">
          <CarChassisDiagram
            :active-zone="selectedZone"
            :grouped-setup="groupedSetup"
            :total-setup-count="aiStore.setup.length"
            @select-zone="onSelectZone"
          />
        </div>

        <!-- КНОПКИ КАТЕГОРИЙ (В режиме таблицы/сетки) -->
        <div v-if="viewMode === 'grid' && categories.length > 1" class="category-tabs">
          <button
            type="button"
            class="cat-tab"
            :class="{ active: selectedCategory === 'all' }"
            @click="selectedCategory = 'all'"
          >
            Все группы ({{ filteredSetup.length }})
          </button>
          <button
            v-for="cat in categories"
            :key="cat"
            type="button"
            class="cat-tab"
            :class="{ active: selectedCategory === cat }"
            @click="selectedCategory = cat"
          >
            {{ formatCategoryName(cat) }} ({{ groupedSetup[cat]?.length || 0 }})
          </button>
        </div>

        <!-- СПИСОК ГРУПП И КАРТОЧЕК ПАРАМЕТРОВ -->
        <div class="setup-list">
          <div
            v-for="(group, category) in visibleGroupedSetup"
            :key="category"
            class="setup-group-card"
          >
            <div class="setup-group-header">
              <div class="setup-group-title">
                <span class="group-badge"></span>
                <span>{{ formatCategoryName(category) }}</span>
              </div>
              <span class="group-count">{{ group.length }}</span>
            </div>

            <div class="setup-rows">
              <div
                v-for="p in group"
                :key="p.path || p.key"
                class="setup-row"
                :class="{ 'has-help': !!getHelp(p), expanded: activeHelpKey === (p.path || p.key) }"
                @click="toggleHelp(p.path || p.key)"
              >
                <div class="row-main">
                  <div class="key-info">
                    <span v-if="getHelp(p)" class="param-icon">{{ getHelp(p)?.icon }}</span>
                    <span class="setup-key" :title="p.path || p.key">
                      {{ getHelp(p)?.ruName || formatKey(p) }}
                    </span>
                    <span v-if="getHelp(p)" class="orig-key">({{ formatKey(p) }})</span>
                  </div>

                  <div class="val-info">
                    <span class="setup-val">{{ p.raw || p.val }}</span>
                    <span v-if="getHelp(p)" class="help-btn" title="Нажмите для инженерной справки">
                      {{ activeHelpKey === (p.path || p.key) ? '▲' : 'ℹ️' }}
                    </span>
                  </div>
                </div>

                <!-- РАСКРЫВАЮЩАЯСЯ ИНЖЕНЕРНАЯ ПОДСКАЗКА -->
                <div v-if="activeHelpKey === (p.path || p.key) && getHelp(p)" class="help-drawer">
                  <div class="help-desc">
                    {{ getHelp(p)?.description }}
                  </div>
                  <div class="help-effects">
                    <div class="effect-item more">
                      <span class="effect-tag">▲ Увеличение:</span>
                      <span>{{ getHelp(p)?.effectMore }}</span>
                    </div>
                    <div class="effect-item less">
                      <span class="effect-tag">▼ Уменьшение:</span>
                      <span>{{ getHelp(p)?.effectLess }}</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div v-if="!filteredSetup.length" class="setup-note">
          Ничего не найдено по запросу «{{ setupQuery }}».
        </div>
      </div>
      <div v-else class="setup-note">
        Сетап не считан из <code>.ibt</code>. Запусти <code>iracing-coach reparse</code>.
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { useAiEngineerStore } from '@/entities/ai-engineer/model/aiEngineerStore'
import CarChassisDiagram from './CarChassisDiagram.vue'
import { getSetupHelp, type SetupHelp } from './setupDictionary'

const aiStore = useAiEngineerStore()
const setupQuery = ref('')
const selectedCategory = ref<string>('all')
const selectedZone = ref<string>('all')
const viewMode = ref<'diagram' | 'grid'>('diagram')
const activeHelpKey = ref<string | null>(null)

function toggleHelp(key: string) {
  if (activeHelpKey.value === key) {
    activeHelpKey.value = null
  } else {
    activeHelpKey.value = key
  }
}

function getCategory(item: any): string {
  if (item.category) return String(item.category)
  if (item.path && typeof item.path === 'string') {
    const parts = item.path.split('.')
    if (parts.length > 1) return parts[0] + '.' + parts[1]
  }
  return 'General'
}

function formatCategoryName(category: string): string {
  const map: Record<string, string> = {
    'Chassis.LeftFront': '🛞 Переднее Левое (LF)',
    'Chassis.RightFront': '🛞 Переднее Правое (RF)',
    'Chassis.LeftRear': '🛞 Заднее Левое (LR)',
    'Chassis.RightRear': '🛞 Заднее Правое (RR)',
    'Chassis.Front': '🌬️ Передняя Ось / Сплиттер',
    'Chassis.Rear': '🦅 Задняя Ось / Крыло / Дифф',
    'Chassis.InCarDials': '⚡ Кокпит & Регуляторы',
    'Chassis.InCarAdjustments': '⚡ Настройки в кабине',
    'Chassis.InCarDialsAndPowerClass': '⚡ Электроника',
    'Tires.LeftFront': '🛞 Шина Передняя Левая',
    'Tires.RightFront': '🛞 Шина Передняя Правая',
    'Tires.LeftRear': '🛞 Шина Задняя Левая',
    'Tires.RightRear': '🛞 Шина Задняя Правая',
    'Dampers.LeftFront': '🔩 Амортизаторы LF',
    'Dampers.RightFront': '🔩 Амортизаторы RF',
    'Dampers.LeftRear': '🔩 Амортизаторы LR',
    'Dampers.RightRear': '🔩 Амортизаторы RR',
  }

  if (map[category]) return map[category]

  return category
    .replace(/^Chassis\./, '')
    .replace(/^Tires\./, 'Шины ')
    .replace(/^Dampers\./, 'Амортизаторы ')
}

function formatKey(item: any): string {
  if (item.shortKey) return item.shortKey
  if (item.path && typeof item.path === 'string') {
    const parts = item.path.split('.')
    if (parts.length > 1) {
      return parts.slice(2).join(' · ') || parts[parts.length - 1]
    }
  }
  return item.key || item.path || '—'
}

function getHelp(item: any): SetupHelp | null {
  const fullPath = item.path || item.key || ''
  return getSetupHelp(fullPath)
}

function onSelectZone(zone: string) {
  selectedZone.value = zone
  activeHelpKey.value = null
}

const filteredSetup = computed(() => {
  if (!aiStore.setup) return []
  let items = aiStore.setup

  // Фильтр по схеме/узлу
  if (selectedZone.value !== 'all') {
    const zoneLower = selectedZone.value.toLowerCase()
    items = items.filter((p: any) => {
      const path = (p.path || p.key || '').toLowerCase()
      if (zoneLower === 'cockpit') {
        return (
          path.includes('incardials') ||
          path.includes('adjustments') ||
          path.includes('brake') ||
          path.includes('abs') ||
          path.includes('tc')
        )
      }
      return path.includes(zoneLower)
    })
  }

  // Поиск по строке
  const q = setupQuery.value.trim().toLowerCase()
  if (!q) return items

  return items.filter((p: any) => {
    const k = (p.path || p.key || '').toLowerCase()
    const v = (p.raw || p.val || '').toLowerCase()
    const help = getHelp(p)
    const ruName = (help?.ruName || '').toLowerCase()
    const desc = (help?.description || '').toLowerCase()

    return k.includes(q) || v.includes(q) || ruName.includes(q) || desc.includes(q)
  })
})

const groupedSetup = computed(() => {
  const groups: Record<string, any[]> = {}
  for (const item of filteredSetup.value) {
    const cat = getCategory(item)
    if (!groups[cat]) groups[cat] = []
    groups[cat].push(item)
  }
  return groups
})

const categories = computed(() => Object.keys(groupedSetup.value))

const visibleGroupedSetup = computed(() => {
  if (selectedCategory.value === 'all' || !groupedSetup.value[selectedCategory.value]) {
    return groupedSetup.value
  }
  return {
    [selectedCategory.value]: groupedSetup.value[selectedCategory.value]
  }
})
</script>

<style scoped>
.setup-panel {
  margin-top: 14px;
}

.setup-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--good);
  box-shadow: 0 0 10px rgba(143, 216, 186, 0.7);
  flex: none;
}

.setup-body {
  margin-top: 14px;
}

.head-controls {
  display: flex;
  align-items: center;
  gap: 12px;
}

.view-mode-toggle {
  display: flex;
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 8px;
  padding: 2px;
}

.mode-btn {
  font-family: var(--display);
  font-size: 11px;
  font-weight: 600;
  color: var(--muted);
  background: transparent;
  border: none;
  border-radius: 6px;
  padding: 4px 10px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.mode-btn:hover {
  color: #fff;
}

.mode-btn.active {
  background: rgba(143, 216, 186, 0.18);
  color: var(--good);
  font-weight: 700;
}

.setup-search {
  font-family: var(--body);
  font-size: 12px;
  color: var(--ink-2);
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 8px;
  padding: 5px 12px;
  width: 240px;
  transition: all 0.15s ease;
}

.setup-search:focus {
  outline: none;
  border-color: rgba(143, 216, 186, 0.5);
  background: rgba(255, 255, 255, 0.07);
}

.diagram-section {
  margin-bottom: 20px;
}

.category-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 14px;
}

.cat-tab {
  font-family: var(--display);
  font-weight: 600;
  font-size: 12px;
  letter-spacing: 0.3px;
  color: var(--muted);
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 8px;
  padding: 5px 12px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.cat-tab:hover {
  background: rgba(255, 255, 255, 0.07);
  color: #fff;
}

.cat-tab.active {
  background: rgba(143, 216, 186, 0.14);
  border-color: rgba(143, 216, 186, 0.4);
  color: var(--good);
}

.setup-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 16px;
  max-height: 580px;
  overflow-y: auto;
  padding-right: 6px;
}

.setup-group-card {
  display: flex;
  flex-direction: column;
  background: rgba(255, 255, 255, 0.02);
  border: 1px solid rgba(255, 255, 255, 0.06);
  border-radius: 12px;
  padding: 12px 14px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.25);
  transition: border-color 0.2s ease;
}

.setup-group-card:hover {
  border-color: rgba(255, 255, 255, 0.12);
}

.setup-group-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-bottom: 8px;
  margin-bottom: 8px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.setup-group-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-family: var(--display);
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 0.5px;
  color: var(--good);
}

.group-badge {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--good);
}

.group-count {
  font-family: var(--display);
  font-size: 11px;
  font-weight: 600;
  color: var(--muted);
  background: rgba(255, 255, 255, 0.05);
  padding: 2px 8px;
  border-radius: 10px;
}

.setup-rows {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.setup-row {
  display: flex;
  flex-direction: column;
  padding: 6px 8px;
  border-radius: 6px;
  font-size: 12px;
  background: rgba(255, 255, 255, 0.015);
  border: 1px solid transparent;
  transition: all 0.15s ease;
}

.setup-row.has-help {
  cursor: pointer;
}

.setup-row:hover {
  background: rgba(255, 255, 255, 0.04);
  border-color: rgba(255, 255, 255, 0.08);
}

.setup-row.expanded {
  background: rgba(143, 216, 186, 0.05);
  border-color: rgba(143, 216, 186, 0.25);
}

.row-main {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.key-info {
  display: flex;
  align-items: center;
  gap: 6px;
  overflow: hidden;
  margin-right: 8px;
}

.param-icon {
  font-size: 13px;
  flex: none;
}

.setup-key {
  color: #e2e8f0;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.orig-key {
  font-size: 10px;
  color: #718096;
  white-space: nowrap;
}

.val-info {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: none;
}

.setup-val {
  color: #ffffff;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  background: rgba(255, 255, 255, 0.06);
  padding: 2px 6px;
  border-radius: 4px;
}

.help-btn {
  font-size: 11px;
  opacity: 0.7;
  transition: opacity 0.15s ease;
}

.setup-row:hover .help-btn {
  opacity: 1;
}

.help-drawer {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px stroke rgba(255, 255, 255, 0.06);
  font-size: 11px;
  line-height: 1.45;
  color: #cbd5e0;
}

.help-desc {
  margin-bottom: 6px;
  color: #e2e8f0;
}

.help-effects {
  display: flex;
  flex-direction: column;
  gap: 4px;
  background: rgba(0, 0, 0, 0.25);
  padding: 6px 8px;
  border-radius: 6px;
}

.effect-item {
  display: flex;
  gap: 6px;
}

.effect-item.more .effect-tag {
  color: #68d391;
  font-weight: 700;
  flex: none;
}

.effect-item.less .effect-tag {
  color: #f6ad55;
  font-weight: 700;
  flex: none;
}

.setup-note {
  font-size: 13px;
  color: var(--muted);
  padding: 14px 0;
}
</style>
