<template>
  <div class="wrap">
    <TopBar crumb="Driver Profile" to="/main">
      <template #right>
        <span class="sync-note" v-if="lastSyncText">{{ lastSyncText }}</span>
      </template>
    </TopBar>

    <div v-if="profileStore.error" class="banner">{{ profileStore.error }}</div>

    <div class="layout" v-if="profileStore.loaded">
      <!-- LEFT: identity + favorites -->
      <div class="col">
        <div class="card identity">
          <div class="avatar">{{ profileStore.initials }}</div>
          <div>
            <div class="name">{{ profileStore.driver.name || 'Unknown driver' }}</div>
            <div class="sub">{{ profileStore.subtitle }}</div>
          </div>
          <div class="stat-row">
            <div class="stat">
              <div class="stat-num">{{ profileStore.iratingText }}</div>
              <div class="stat-label">iRating</div>
            </div>
            <div class="stat">
              <div class="stat-num ok">{{ profileStore.driver.license || '—' }}</div>
              <div class="stat-label">Safety</div>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-title">Favorites</div>
          <div class="fav">
            <div class="fav-item" v-if="profileStore.favorites.track">
              <div class="thumb">{{ profileStore.trackTag }}</div>
              <div>
                <div class="fav-eyebrow">Favorite Track</div>
                <div class="fav-name">{{ profileStore.favorites.track.name }}</div>
                <div class="fav-note">{{ profileStore.favorites.track.laps }} laps · {{ profileStore.favorites.track.races }} races</div>
              </div>
            </div>
            <div class="fav-item" v-if="profileStore.favorites.car">
              <div class="thumb">CAR</div>
              <div>
                <div class="fav-eyebrow">Favorite Car</div>
                <div class="fav-name">{{ profileStore.favorites.car.name }}</div>
                <div class="fav-note">Most driven · {{ profileStore.favorites.car.stint_pct }}% of stints</div>
              </div>
            </div>
            <div class="empty" v-if="!profileStore.favorites.track && !profileStore.favorites.car">No sessions imported yet.</div>
          </div>
        </div>
      </div>

      <!-- RIGHT: skills + career + best laps -->
      <div class="col">
        <div class="skills-row" v-if="profileStore.skills && profileStore.skills.length">
          <div class="card" v-if="profileStore.skills.length >= 3">
            <div class="card-title" style="margin-bottom:8px">Skill Profile</div>
            <div class="radar-wrap" v-if="profileStore.radar">
              <svg class="radar" :viewBox="profileStore.radar.viewBox">
                <polygon v-for="(r, i) in profileStore.radar.rings" :key="'r'+i" :points="r" fill="none" stroke="rgba(255,255,255,.09)" stroke-width="1"/>
                <line v-for="(s, i) in profileStore.radar.spokes" :key="'s'+i" :x1="s.x1" :y1="s.y1" :x2="s.x2" :y2="s.y2" stroke="rgba(255,255,255,.08)" stroke-width="1"/>
                <polygon :points="profileStore.radar.data" fill="rgba(242,242,242,.14)" stroke="#f2f2f2" stroke-width="2" stroke-linejoin="round"/>
                <circle v-for="(d, i) in profileStore.radar.dots" :key="'d'+i" :cx="d.x" :cy="d.y" r="3" fill="#ff2d2d"/>
                <text v-for="(l, i) in profileStore.radar.labels" :key="'l'+i" :x="l.x" :y="l.y" text-anchor="middle" dominant-baseline="middle"
                      font-size="10.5" font-weight="600" font-family="Barlow Semi Condensed, sans-serif" fill="#b8b8b8"
                      style="letter-spacing:1px">{{ l.text }}</text>
              </svg>
            </div>
          </div>
          <div class="card">
            <div class="card-title" style="margin-bottom:6px">Skill Breakdown</div>
            <div class="bar-row" v-for="s in profileStore.skills" :key="s.name">
              <div class="bar-head"><span>{{ s.name }}</span><span class="val">{{ s.value }}</span></div>
              <div class="bar-track"><div class="bar-fill" :style="{ width: s.value + '%' }"></div></div>
            </div>
            <div class="empty" style="font-size:11px;margin-top:4px">Derived from your own telemetry, normalised 0–100 — not iRacing ratings.</div>
          </div>
        </div>

        <div class="card" v-if="profileStore.career">
          <div class="card-title" style="margin-bottom:6px">Official Career</div>
          <table class="career-table">
            <tr v-for="c in (profileStore.career.career && profileStore.career.career.stats) || []" :key="c.category">
              <td>{{ c.category }}</td>
              <td>{{ c.starts }} starts</td>
              <td>{{ c.wins }} wins</td>
              <td>avg {{ c.avg_finish_position }}</td>
            </tr>
          </table>
          <div class="empty" v-if="!((profileStore.career.career && profileStore.career.career.stats) || []).length">No official career stats yet.</div>
          <template v-if="profileStore.iratingTrend">
            <div class="card-title" style="margin:10px 0 6px">iRating Trend</div>
            <svg viewBox="0 0 300 80" width="100%" height="80" aria-label="iRating trend">
              <polyline :points="profileStore.iratingTrend" fill="none" stroke="#7fd1ff" stroke-width="2"/>
            </svg>
          </template>
        </div>

        <div class="card">
          <div class="laps-head">
            <div class="card-title">Personal Best Laps</div>
            <span class="laps-note">All-time records</span>
          </div>
          <template v-if="profileStore.bestLaps && profileStore.bestLaps.length">
            <div class="laps-grid laps-cols">
              <span>#</span><span>Track</span><span>Car</span>
              <span style="text-align:right">Lap</span><span style="text-align:right">Date</span>
            </div>
            <div class="laps-body">
              <div class="lap laps-grid" :class="{ top: l.rank === 1 }" v-for="l in profileStore.bestLaps" :key="l.lap_id">
                <span class="lap-rank">{{ l.rank }}</span>
                <span class="lap-track">{{ l.track }}</span>
                <span class="lap-car">{{ l.car }}</span>
                <span class="lap-time">{{ l.time }}</span>
                <span class="lap-date">{{ l.date }}</span>
              </div>
            </div>
          </template>
          <div class="empty" v-else>No clean laps recorded yet — import a session to see records.</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref, computed } from 'vue'
import TopBar from '@/shared/ui/TopBar.vue'
import { useProfileStore } from '@/entities/profile/model/profileStore'
import { useAuthStore } from '@/entities/auth/model/authStore'

const profileStore = useProfileStore()
const authStore = useAuthStore()

const now = ref(Date.now())
let timer: ReturnType<typeof setInterval> | undefined

onMounted(() => {
  profileStore.fetchProfile()
  authStore.checkStatus()
  timer = setInterval(() => { now.value = Date.now() }, 10000)
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})

const lastSyncText = computed(() => {
  const iso = authStore.status.last_sync
  if (!iso) return ''
  const t = new Date(iso).getTime()
  if (isNaN(t)) return ''
  const s = Math.max(0, Math.round((now.value - t) / 1000))
  if (s < 60) return 'Обновлено только что'
  const m = Math.floor(s / 60)
  if (m < 60) return `Обновлено ${m} мин назад`
  const h = Math.floor(m / 60)
  return `Обновлено ${h} ч назад`
})
</script>

<style scoped>
.layout {
  display: grid;
  grid-template-columns: 340px 1fr;
  gap: 14px;
  align-items: start;
  max-width: 1180px;
  width: 100%;
  margin: 0 auto;
}

.sync-note {
  font-size: 12px;
  color: var(--muted);
  letter-spacing: .5px;
}

.col {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.card {
  border-radius: 14px;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.04), rgba(255, 255, 255, 0.015));
  border: 1px solid rgba(255, 255, 255, 0.09);
  padding: 20px;
}

.card.identity {
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.05), rgba(255, 255, 255, 0.02));
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 14px;
  text-align: center;
  padding: 22px;
}

.card-title {
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  letter-spacing: 3px;
  color: #a8a8a8;
  text-transform: uppercase;
}

.avatar {
  width: 104px;
  height: 104px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, rgba(255, 45, 45, 0.18), rgba(255, 255, 255, 0.05));
  border: 1px solid rgba(255, 255, 255, 0.14);
  font-family: var(--display);
  font-weight: 700;
  font-size: 38px;
  color: #f2f2f2;
  letter-spacing: 1px;
}

.name {
  font-family: var(--display);
  font-weight: 700;
  font-size: 26px;
  color: var(--ink);
  line-height: 1.05;
}

.sub {
  font-size: 13px;
  letter-spacing: 1px;
  color: var(--muted);
  margin-top: 2px;
}

.stat-row {
  display: flex;
  gap: 10px;
  width: 100%;
}

.stat {
  flex: 1;
  padding: 12px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.07);
}

.stat-num {
  font-family: var(--display);
  font-weight: 700;
  font-size: 22px;
  color: var(--ink);
}

.stat-num.ok {
  color: var(--good);
}

.stat-label {
  font-size: 10px;
  letter-spacing: 2px;
  color: var(--muted);
  text-transform: uppercase;
  margin-top: 2px;
}

.fav {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 14px;
}

.fav-item {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 12px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.025);
  border: 1px solid rgba(255, 255, 255, 0.06);
}

.thumb {
  width: 64px;
  height: 44px;
  border-radius: 8px;
  flex-shrink: 0;
  background: repeating-linear-gradient(45deg, rgba(255, 255, 255, 0.05), rgba(255, 255, 255, 0.05) 6px, rgba(255, 255, 255, 0.02) 6px, rgba(255, 255, 255, 0.02) 12px);
  border: 1px solid rgba(255, 255, 255, 0.08);
  display: flex;
  align-items: center;
  justify-content: center;
  font-family: var(--display);
  font-weight: 700;
  font-size: 12px;
  color: #7a7a7a;
  letter-spacing: 1px;
}

.fav-eyebrow {
  font-size: 10px;
  letter-spacing: 2px;
  color: var(--muted);
  text-transform: uppercase;
}

.fav-name {
  font-family: var(--display);
  font-weight: 600;
  font-size: 18px;
  color: var(--ink);
}

.fav-note {
  font-size: 12px;
  color: #9c9c9c;
}

.skills-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  align-items: stretch;
}

.radar-wrap {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 1;
}

.radar {
  width: 100%;
  max-width: 260px;
}

.bar-row {
  margin-bottom: 12px;
}

.bar-head {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  color: #c9c9c9;
  margin-bottom: 4px;
}

.bar-head .val {
  color: var(--ink);
  font-weight: 600;
}

.bar-track {
  height: 7px;
  border-radius: 4px;
  background: rgba(255, 255, 255, 0.07);
  overflow: hidden;
}

.bar-fill {
  height: 100%;
  border-radius: 4px;
  background: linear-gradient(90deg, #8a8a8a, #f2f2f2);
}

.laps-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.laps-note {
  font-size: 12px;
  color: var(--muted);
}

.laps-grid {
  display: grid;
  grid-template-columns: 26px 1fr 1fr auto auto;
  gap: 8px 14px;
  align-items: center;
}

.laps-cols {
  font-size: 11px;
  letter-spacing: 1px;
  color: var(--muted);
  text-transform: uppercase;
  padding: 0 10px 8px;
}

.laps-body {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.lap {
  padding: 11px 10px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.02);
  border: 1px solid rgba(255, 255, 255, 0.05);
}

.lap.top {
  background: rgba(255, 45, 45, 0.1);
  border-color: rgba(255, 45, 45, 0.32);
}

.lap-rank {
  font-family: var(--display);
  font-weight: 700;
  font-size: 14px;
  color: #9c9c9c;
}

.lap.top .lap-rank {
  color: var(--accent-soft);
}

.lap-track {
  font-size: 14px;
  color: #e8e8e8;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.lap-car {
  font-size: 13px;
  color: #9c9c9c;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.lap-time {
  font-family: var(--display);
  font-weight: 700;
  font-size: 16px;
  color: var(--ink);
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.lap-date {
  font-size: 12px;
  color: var(--muted);
  text-align: right;
  white-space: nowrap;
}

.career-table {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 10px;
}

.career-table td {
  padding: 7px 6px;
  font-size: 13px;
  color: #c9c9c9;
  border-bottom: 1px solid rgba(255, 255, 255, 0.06);
}

.career-table td:first-child {
  font-family: var(--display);
  font-weight: 600;
  color: var(--ink);
  letter-spacing: 0.5px;
}

.career-table tr:last-child td {
  border-bottom: none;
}

.empty {
  color: #7a7a7a;
  font-size: 14px;
  padding: 8px 2px;
}

@media (max-width: 860px) {
  .layout {
    grid-template-columns: 1fr;
  }
  .skills-row {
    grid-template-columns: 1fr;
  }
}
</style>
