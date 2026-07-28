<template>
  <div class="chassis-diagram-container">
    <div class="chassis-header">
      <div class="chassis-title">
        <span class="chassis-icon">🏎️</span>
        <span>Интерактивная схема GT3 шасси</span>
      </div>
      <div class="chassis-hint">
        Выберите узел машины для просмотра и изучения настроек
      </div>
    </div>

    <div class="chassis-stage">
      <!-- SVG Схема GT3 болида -->
      <svg
        viewBox="0 0 540 760"
        class="chassis-svg"
        xmlns="http://www.w3.org/2000/svg"
      >
        <defs>
          <filter id="glow-good" x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur stdDeviation="6" result="blur" />
            <feComposite in="SourceGraphic" in2="blur" operator="over" />
          </filter>

          <!-- Градиенты GT3 кузова -->
          <linearGradient id="gt3-body-grad" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stop-color="#1e2638" stop-opacity="0.95" />
            <stop offset="40%" stop-color="#141a26" stop-opacity="0.98" />
            <stop offset="100%" stop-color="#0d111a" stop-opacity="0.98" />
          </linearGradient>

          <linearGradient id="gt3-glass-grad" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stop-color="#8fd8ba" stop-opacity="0.3" />
            <stop offset="100%" stop-color="#2d3748" stop-opacity="0.2" />
          </linearGradient>

          <linearGradient id="gt3-tire-grad" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stop-color="#1a202c" />
            <stop offset="50%" stop-color="#3a4556" />
            <stop offset="100%" stop-color="#1a202c" />
          </linearGradient>
        </defs>

        <!-- Оси выравнивания -->
        <line x1="270" y1="40" x2="270" y2="720" stroke="rgba(255,255,255,0.05)" stroke-dasharray="4 6" stroke-width="1" />
        <line x1="60" y1="210" x2="480" y2="210" stroke="rgba(255,255,255,0.05)" stroke-dasharray="4 6" stroke-width="1" />
        <line x1="60" y1="570" x2="480" y2="570" stroke="rgba(255,255,255,0.05)" stroke-dasharray="4 6" stroke-width="1" />

        <!-- Силуэт Кузова GT3 -->
        <g class="car-body-group">
          <!-- Задний диффузор GT3 -->
          <path d="M 160 660 L 380 660 L 400 720 L 140 720 Z" fill="#0d111a" stroke="rgba(255,255,255,0.15)" stroke-width="1.5" />
          <line x1="190" y1="660" x2="180" y2="720" stroke="rgba(255,255,255,0.12)" stroke-width="1.5" />
          <line x1="230" y1="660" x2="225" y2="720" stroke="rgba(255,255,255,0.15)" stroke-width="1.5" />
          <line x1="270" y1="660" x2="270" y2="720" stroke="rgba(255,255,255,0.2)" stroke-width="1.5" />
          <line x1="310" y1="660" x2="315" y2="720" stroke="rgba(255,255,255,0.15)" stroke-width="1.5" />
          <line x1="350" y1="660" x2="360" y2="720" stroke="rgba(255,255,255,0.12)" stroke-width="1.5" />

          <!-- Контур кузова GT3 (Широкие арки, агрессивные обводы) -->
          <path
            d="M 270 60
               C 230 60, 200 80, 160 95
               L 150 120
               L 140 160
               C 135 220, 140 260, 165 285
               L 160 480
               C 135 500, 130 540, 135 610
               L 145 660
               L 395 660
               L 405 610
               C 410 540, 405 500, 380 480
               L 375 285
               C 400 260, 405 220, 400 160
               L 390 120
               L 380 95
               C 340 80, 310 60, 270 60 Z"
            fill="url(#gt3-body-grad)"
            stroke="rgba(143, 216, 186, 0.35)"
            stroke-width="2"
          />

          <!-- Передний GT3 Сплиттер и канады (Canards) -->
          <path d="M 135 90 L 405 90 L 390 60 L 150 60 Z" fill="rgba(143, 216, 186, 0.15)" stroke="#8fd8ba" stroke-width="1.5" />
          <path d="M 130 110 L 150 95 L 140 125 Z" fill="#8fd8ba" />
          <path d="M 410 110 L 390 95 L 400 125 Z" fill="#8fd8ba" />

          <!-- Воздухозаборники капота GT3 (Bonnet Vents) -->
          <path d="M 220 140 L 260 140 L 255 190 L 225 190 Z" fill="rgba(0,0,0,0.3)" stroke="rgba(255,255,255,0.12)" />
          <path d="M 280 140 L 320 140 L 315 190 L 285 190 Z" fill="rgba(0,0,0,0.3)" stroke="rgba(255,255,255,0.12)" />

          <!-- Лобовое стекло GT3 -->
          <path
            d="M 205 250 C 235 235, 305 235, 335 250 L 345 340 C 305 355, 235 355, 195 340 Z"
            fill="url(#gt3-glass-grad)"
            stroke="rgba(143, 216, 186, 0.6)"
            stroke-width="1.5"
          />

          <!-- Крыша и боковые зеркала -->
          <rect x="215" y="340" width="110" height="110" rx="12" fill="rgba(0,0,0,0.2)" stroke="rgba(255,255,255,0.08)" />
          <path d="M 155 260 L 180 270 L 175 285 Z" fill="#8fd8ba" />
          <path d="M 385 260 L 360 270 L 365 285 Z" fill="#8fd8ba" />

          <!-- Заднее стекло / Капот двигателя -->
          <path d="M 220 460 L 320 460 L 330 550 L 210 550 Z" fill="rgba(255,255,255,0.02)" stroke="rgba(255,255,255,0.06)" />

          <!-- Большое Заднее Антикрыло GT3 (с боковыми пластинами - endplates) -->
          <g class="gt3-rear-wing">
            <!-- Кронштейны крыла -->
            <line x1="230" y1="625" x2="230" y2="655" stroke="#a0aec0" stroke-width="3" />
            <line x1="310" y1="625" x2="310" y2="655" stroke="#a0aec0" stroke-width="3" />
            <!-- Основной профиль крыла -->
            <rect x="110" y="640" width="320" height="20" rx="3" fill="rgba(143, 216, 186, 0.25)" stroke="#8fd8ba" stroke-width="2" />
            <!-- Левый эндплейт -->
            <rect x="100" y="630" width="12" height="40" rx="2" fill="#8fd8ba" />
            <!-- Правый эндплейт -->
            <rect x="428" y="630" width="12" height="40" rx="2" fill="#8fd8ba" />
          </g>

          <!-- Рычаги подвески GT3 -->
          <line x1="170" y1="190" x2="105" y2="180" stroke="#4a5568" stroke-width="3" />
          <line x1="170" y1="230" x2="105" y2="240" stroke="#4a5568" stroke-width="3" />
          <line x1="370" y1="190" x2="435" y2="180" stroke="#4a5568" stroke-width="3" />
          <line x1="370" y1="230" x2="435" y2="240" stroke="#4a5568" stroke-width="3" />

          <line x1="165" y1="545" x2="100" y2="535" stroke="#4a5568" stroke-width="3" />
          <line x1="165" y1="585" x2="100" y2="595" stroke="#4a5568" stroke-width="3" />
          <line x1="375" y1="545" x2="440" y2="535" stroke="#4a5568" stroke-width="3" />
          <line x1="375" y1="585" x2="440" y2="595" stroke="#4a5568" stroke-width="3" />

          <!-- Колёса GT3 (LF, RF, LR, RR) -->
          <!-- LF -->
          <rect x="50" y="160" width="55" height="100" rx="8" fill="url(#gt3-tire-grad)" stroke="rgba(255,255,255,0.25)" stroke-width="1.5" />
          <rect x="66" y="180" width="23" height="60" rx="4" fill="#12161f" stroke="#8fd8ba" stroke-width="1.5" />
          <!-- FR -->
          <rect x="435" y="160" width="55" height="100" rx="8" fill="url(#gt3-tire-grad)" stroke="rgba(255,255,255,0.25)" stroke-width="1.5" />
          <rect x="451" y="180" width="23" height="60" rx="4" fill="#12161f" stroke="#8fd8ba" stroke-width="1.5" />
          <!-- RL -->
          <rect x="40" y="515" width="60" height="115" rx="10" fill="url(#gt3-tire-grad)" stroke="rgba(255,255,255,0.25)" stroke-width="1.5" />
          <rect x="57" y="535" width="26" height="75" rx="4" fill="#12161f" stroke="#8fd8ba" stroke-width="1.5" />
          <!-- RR -->
          <rect x="440" y="515" width="60" height="115" rx="10" fill="url(#gt3-tire-grad)" stroke="rgba(255,255,255,0.25)" stroke-width="1.5" />
          <rect x="457" y="535" width="26" height="75" rx="4" fill="#12161f" stroke="#8fd8ba" stroke-width="1.5" />
        </g>

        <!-- ИНТЕРАКТИВНЫЕ ЗОНЫ (HOTSPOTS БЕЗ АНИМАЦИИ) -->

        <!-- 1. Переднее Левое Колесо (LF) -->
        <g
          class="hotspot-zone"
          :class="{ active: activeZone === 'LeftFront' }"
          @click="$emit('select-zone', 'LeftFront')"
        >
          <rect x="30" y="145" width="95" height="130" rx="14" class="zone-hitbox" />
          <circle cx="77" cy="210" r="22" class="zone-badge" />
          <text x="77" y="206" class="zone-code">LF</text>
          <text x="77" y="220" class="zone-count">{{ getZoneCount('LeftFront') }}</text>
        </g>

        <!-- 2. Переднее Правое Колесо (RF) -->
        <g
          class="hotspot-zone"
          :class="{ active: activeZone === 'RightFront' }"
          @click="$emit('select-zone', 'RightFront')"
        >
          <rect x="415" y="145" width="95" height="130" rx="14" class="zone-hitbox" />
          <circle cx="462" cy="210" r="22" class="zone-badge" />
          <text x="462" y="206" class="zone-code">RF</text>
          <text x="462" y="220" class="zone-count">{{ getZoneCount('RightFront') }}</text>
        </g>

        <!-- 3. Передняя Аэродинамика и Сплиттер (Front Aero) -->
        <g
          class="hotspot-zone"
          :class="{ active: activeZone === 'Front' }"
          @click="$emit('select-zone', 'Front')"
        >
          <path d="M 140 50 L 400 50 L 375 140 L 165 140 Z" class="zone-hitbox" />
          <circle cx="270" cy="95" r="20" class="zone-badge" />
          <text x="270" y="91" class="zone-code">FRONT</text>
          <text x="270" y="104" class="zone-count">{{ getZoneCount('Front') }}</text>
        </g>

        <!-- 4. Кокпит, Тормоза и Электроника (Cockpit) -->
        <g
          class="hotspot-zone"
          :class="{ active: activeZone === 'Cockpit' }"
          @click="$emit('select-zone', 'Cockpit')"
        >
          <rect x="180" y="240" width="180" height="220" rx="16" class="zone-hitbox" />
          <circle cx="270" cy="335" r="22" class="zone-badge" />
          <text x="270" y="331" class="zone-code">ELEC/BRK</text>
          <text x="270" y="344" class="zone-count">{{ getZoneCount('Cockpit') }}</text>
        </g>

        <!-- 5. Заднее Левое Колесо (LR) -->
        <g
          class="hotspot-zone"
          :class="{ active: activeZone === 'LeftRear' }"
          @click="$emit('select-zone', 'LeftRear')"
        >
          <rect x="20" y="500" width="100" height="145" rx="14" class="zone-hitbox" />
          <circle cx="70" cy="572" r="22" class="zone-badge" />
          <text x="70" y="568" class="zone-code">LR</text>
          <text x="70" y="582" class="zone-count">{{ getZoneCount('LeftRear') }}</text>
        </g>

        <!-- 6. Заднее Правое Колесо (RR) -->
        <g
          class="hotspot-zone"
          :class="{ active: activeZone === 'RightRear' }"
          @click="$emit('select-zone', 'RightRear')"
        >
          <rect x="420" y="500" width="100" height="145" rx="14" class="zone-hitbox" />
          <circle cx="470" cy="572" r="22" class="zone-badge" />
          <text x="470" y="568" class="zone-code">RR</text>
          <text x="470" y="582" class="zone-count">{{ getZoneCount('RightRear') }}</text>
        </g>

        <!-- 7. Задняя Аэродинамика & Антикрыло GT3 (Rear Wing) -->
        <g
          class="hotspot-zone"
          :class="{ active: activeZone === 'Rear' }"
          @click="$emit('select-zone', 'Rear')"
        >
          <path d="M 120 620 L 420 620 L 395 730 L 145 730 Z" class="zone-hitbox" />
          <circle cx="270" cy="675" r="22" class="zone-badge" />
          <text x="270" y="671" class="zone-code">REAR/WING</text>
          <text x="270" y="684" class="zone-count">{{ getZoneCount('Rear') }}</text>
        </g>
      </svg>

      <!-- Навигация кнопками -->
      <div class="chassis-quick-nav">
        <button
          type="button"
          class="nav-chip"
          :class="{ active: activeZone === 'all' }"
          @click="$emit('select-zone', 'all')"
        >
          🌐 Вся машина ({{ totalSetupCount }})
        </button>
        <button
          type="button"
          class="nav-chip"
          :class="{ active: activeZone === 'LeftFront' }"
          @click="$emit('select-zone', 'LeftFront')"
        >
          🛞 Переднее Левое (LF)
        </button>
        <button
          type="button"
          class="nav-chip"
          :class="{ active: activeZone === 'RightFront' }"
          @click="$emit('select-zone', 'RightFront')"
        >
          🛞 Переднее Правое (RF)
        </button>
        <button
          type="button"
          class="nav-chip"
          :class="{ active: activeZone === 'Front' }"
          @click="$emit('select-zone', 'Front')"
        >
          🌬️ Передний GT3 Сплиттер
        </button>
        <button
          type="button"
          class="nav-chip"
          :class="{ active: activeZone === 'Cockpit' }"
          @click="$emit('select-zone', 'Cockpit')"
        >
          ⚡ Кокпит & Электроника
        </button>
        <button
          type="button"
          class="nav-chip"
          :class="{ active: activeZone === 'LeftRear' }"
          @click="$emit('select-zone', 'LeftRear')"
        >
          🛞 Заднее Левое (LR)
        </button>
        <button
          type="button"
          class="nav-chip"
          :class="{ active: activeZone === 'RightRear' }"
          @click="$emit('select-zone', 'RightRear')"
        >
          🛞 Заднее Правое (RR)
        </button>
        <button
          type="button"
          class="nav-chip"
          :class="{ active: activeZone === 'Rear' }"
          @click="$emit('select-zone', 'Rear')"
        >
          🦅 Заднее Антикрыло GT3
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
const props = defineProps<{
  activeZone: string
  groupedSetup: Record<string, any[]>
  totalSetupCount: number
}>()

defineEmits<{
  (e: 'select-zone', zone: string): void
}>()

function getZoneCount(zoneKey: string): number {
  if (!props.groupedSetup) return 0
  let count = 0
  for (const cat of Object.keys(props.groupedSetup)) {
    const isMatchingCat =
      cat.toLowerCase().includes(zoneKey.toLowerCase()) ||
      (zoneKey === 'Cockpit' && (cat.toLowerCase().includes('incardials') || cat.toLowerCase().includes('adjustments') || cat.toLowerCase().includes('brakes')))
    
    if (isMatchingCat) {
      count += props.groupedSetup[cat]?.length || 0
    }
  }
  return count
}
</script>

<style scoped>
.chassis-diagram-container {
  display: flex;
  flex-direction: column;
  background: rgba(18, 24, 36, 0.65);
  backdrop-filter: blur(12px);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 14px;
  padding: 16px;
  box-shadow: 0 8px 32px rgba(0, 0, 0, 0.35);
}

.chassis-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}

.chassis-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-family: var(--display);
  font-size: 14px;
  font-weight: 700;
  color: var(--good);
  letter-spacing: 0.8px;
  text-transform: uppercase;
}

.chassis-icon {
  font-size: 16px;
}

.chassis-hint {
  font-size: 12px;
  color: var(--muted);
}

.chassis-stage {
  display: grid;
  grid-template-columns: 340px 1fr;
  gap: 20px;
  align-items: center;
}

.chassis-svg {
  width: 100%;
  height: auto;
  max-height: 420px;
  filter: drop-shadow(0 10px 20px rgba(0, 0, 0, 0.5));
}

.hotspot-zone {
  cursor: pointer;
  transition: opacity 0.15s ease;
}

.zone-hitbox {
  fill: rgba(255, 255, 255, 0.01);
  stroke: rgba(255, 255, 255, 0.08);
  stroke-width: 1.5;
  transition: all 0.15s ease;
}

.hotspot-zone:hover .zone-hitbox {
  fill: rgba(143, 216, 186, 0.08);
  stroke: rgba(143, 216, 186, 0.5);
}

.hotspot-zone.active .zone-hitbox {
  fill: rgba(143, 216, 186, 0.16);
  stroke: var(--good);
  stroke-width: 2.5;
  filter: url(#glow-good);
}

.zone-badge {
  fill: #141a26;
  stroke: rgba(255, 255, 255, 0.2);
  stroke-width: 1.5;
  transition: all 0.15s ease;
}

.hotspot-zone:hover .zone-badge {
  fill: #1c2636;
  stroke: var(--good);
}

.hotspot-zone.active .zone-badge {
  fill: var(--good);
  stroke: #fff;
}

.zone-code {
  font-family: var(--display);
  font-weight: 800;
  font-size: 10px;
  fill: #a0aec0;
  text-anchor: middle;
  letter-spacing: 0.5px;
}

.hotspot-zone.active .zone-code {
  fill: #0c1017;
}

.zone-count {
  font-family: var(--body);
  font-weight: 700;
  font-size: 10px;
  fill: #fff;
  text-anchor: middle;
}

.hotspot-zone.active .zone-count {
  fill: #0c1017;
}

.chassis-quick-nav {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.nav-chip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 14px;
  font-family: var(--display);
  font-size: 12px;
  font-weight: 600;
  color: var(--ink-2);
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 8px;
  cursor: pointer;
  text-align: left;
  transition: all 0.15s ease;
}

.nav-chip:hover {
  background: rgba(255, 255, 255, 0.07);
  border-color: rgba(143, 216, 186, 0.3);
  color: #fff;
}

.nav-chip.active {
  background: rgba(143, 216, 186, 0.14);
  border-color: var(--good);
  color: var(--good);
  font-weight: 700;
}

@media (max-width: 860px) {
  .chassis-stage {
    grid-template-columns: 1fr;
  }
}
</style>
