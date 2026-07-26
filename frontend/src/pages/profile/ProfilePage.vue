<template>
  <div class="profile-page">
    <HeaderNav />

    <div class="wrap" v-if="profileStore.loaded">
      <!-- Profile Header -->
      <div class="profile-header card">
        <div class="avatar">{{ profileStore.initials }}</div>
        <div class="driver-info">
          <h1 class="driver-name">{{ profileStore.driver.name }}</h1>
          <div class="driver-meta">
            <span>{{ profileStore.subtitle }}</span>
            <span class="badge">iRating {{ profileStore.iratingText }}</span>
            <span class="badge" v-if="profileStore.driver.license">License {{ profileStore.driver.license }}</span>
          </div>
        </div>
      </div>

      <!-- Grid layout: Radar & Favorites -->
      <div class="grid">
        <div class="card">
          <div class="card-title">Skill Radar</div>
          <div class="radar-container" v-if="profileStore.radar">
            <svg :viewBox="profileStore.radar.viewBox" width="100%" height="220" aria-label="Skill radar">
              <polygon v-for="(r, i) in profileStore.radar.rings" :key="'r'+i" :points="r" fill="none" stroke="rgba(255,255,255,.05)" stroke-width="1" />
              <line v-for="(s, i) in profileStore.radar.spokes" :key="'s'+i" :x1="s.x1" :y1="s.y1" :x2="s.x2" :y2="s.y2" stroke="rgba(255,255,255,.08)" stroke-width="1" />
              <polygon :points="profileStore.radar.data" fill="rgba(242,242,242,.14)" stroke="#f2f2f2" stroke-width="2" stroke-linejoin="round" />
              <circle v-for="(d, i) in profileStore.radar.dots" :key="'d'+i" :cx="d.x" :cy="d.y" r="3" fill="#ff2d2d" />
              <text v-for="(l, i) in profileStore.radar.labels" :key="'l'+i" :x="l.x" :y="l.y" text-anchor="middle" dominant-baseline="middle" font-size="10.5" font-weight="600" font-family="Barlow Semi Condensed, sans-serif" fill="#b8b8b8">{{ l.text }}</text>
            </svg>
          </div>
        </div>

        <div class="card">
          <div class="card-title">Skill Breakdown</div>
          <div class="skills-list">
            <div v-for="s in profileStore.skills" :key="s.name" class="skill-row">
              <div class="skill-head">
                <span>{{ s.name }}</span>
                <span class="val">{{ s.value }}</span>
              </div>
              <div class="bar-track">
                <div class="bar-fill" :style="{ width: s.value + '%' }"></div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Best Laps Table -->
      <div class="card">
        <div class="card-title">Personal Best Laps</div>
        <div class="laps-table" v-if="profileStore.bestLaps.length">
          <div class="lap-head">
            <span>Rank</span>
            <span>Track</span>
            <span>Car</span>
            <span class="num">Time</span>
            <span class="num">Date</span>
          </div>
          <div v-for="l in profileStore.bestLaps" :key="l.lap_id" class="lap-row" :class="{ top: l.rank === 1 }">
            <span class="rank">#{{ l.rank }}</span>
            <span class="track">{{ l.track }}</span>
            <span class="car">{{ l.car }}</span>
            <span class="num time">{{ l.time }}</span>
            <span class="num date">{{ l.date }}</span>
          </div>
        </div>
        <div v-else class="empty">No clean laps recorded yet.</div>
      </div>
    </div>

    <div v-else-if="profileStore.loading" class="loading-state">
      Loading profile...
    </div>

    <div v-else-if="profileStore.error" class="error-banner">
      {{ profileStore.error }}
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import HeaderNav from '@/widgets/header-nav/HeaderNav.vue'
import { useProfileStore } from '@/entities/profile/model/profileStore'

const profileStore = useProfileStore()

onMounted(() => {
  profileStore.fetchProfile()
})
</script>

<style scoped>
.profile-page {
  min-height: 100vh;
  background: var(--bg);
}

.wrap {
  max-width: 1100px;
  margin: 0 auto;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.card {
  background: var(--panel);
  border: 1px solid var(--edge);
  border-radius: 14px;
  padding: 20px;
}

.profile-header {
  display: flex;
  align-items: center;
  gap: 20px;
}

.avatar {
  width: 64px;
  height: 64px;
  border-radius: 50%;
  background: var(--accent);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-family: var(--display);
  font-size: 24px;
  font-weight: 700;
}

.driver-name {
  font-family: var(--display);
  font-size: 24px;
  font-weight: 700;
}

.driver-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 4px;
  font-size: 13px;
  color: var(--muted);
}

.badge {
  padding: 2px 8px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.06);
  color: var(--ink);
}

.grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
}

.card-title {
  font-family: var(--display);
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 2px;
  text-transform: uppercase;
  color: var(--ink-dim);
  margin-bottom: 12px;
}

.skills-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.skill-row {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.skill-head {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
}

.bar-track {
  height: 6px;
  background: rgba(255, 255, 255, 0.05);
  border-radius: 3px;
  overflow: hidden;
}

.bar-fill {
  height: 100%;
  background: var(--accent);
  border-radius: 3px;
}

.laps-table {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.lap-head,
.lap-row {
  display: grid;
  grid-template-columns: 60px 1.5fr 1fr 100px 140px;
  gap: 12px;
  align-items: center;
  font-size: 13px;
}

.lap-head {
  font-family: var(--display);
  font-size: 11px;
  letter-spacing: 1px;
  text-transform: uppercase;
  color: var(--muted);
  padding: 0 8px 6px;
}

.lap-row {
  padding: 10px 8px;
  background: rgba(255, 255, 255, 0.02);
  border-radius: 6px;
}

.lap-row.top {
  border-left: 3px solid var(--accent);
  background: rgba(255, 45, 45, 0.05);
}

.num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.loading-state,
.error-banner {
  padding: 40px;
  text-align: center;
  color: var(--muted);
}
</style>
