<template>
  <div class="main-page">
    <div class="stage">
      <!-- Background Video -->
      <video class="track-video" autoplay loop muted playsinline src="/track_loop.webm"></video>
      <div class="video-overlay"></div>

      <!-- Main Hub Cards -->
      <div class="content">
        <div class="header">
          <h1 class="brand"><span class="accent">iR</span>acing Coach</h1>
          <p class="subtitle">Система телеметрии и ИИ-анализа мастерства пилота</p>
        </div>

        <div class="cards-grid">
          <router-link to="/analysis" class="hub-card">
            <div class="card-icon">📊</div>
            <div class="card-title">Run Analysis</div>
            <div class="card-desc">Глубокий разбор импортированных сессий, сравнение с эталоном и подсказки по поворотам.</div>
          </router-link>

          <router-link to="/live" class="hub-card">
            <div class="card-icon">⚡</div>
            <div class="card-title">Live Telemetry</div>
            <div class="card-desc">Телеметрия реального времени, расчет топлива и подсказки прямо во время заезда.</div>
          </router-link>
        </div>

        <div class="footer-links">
          <router-link to="/profile" class="sub-link">Профиль пилота</router-link>
          <span class="sep">•</span>
          <router-link to="/settings" class="sub-link">Настройки</router-link>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.main-page {
  position: relative;
  min-height: 100vh;
  background: #0a0a0a;
  overflow: hidden;
}

.stage {
  position: relative;
  width: 100%;
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
}

.track-video {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
  opacity: 0.35;
  filter: saturate(0.8) contrast(1.1);
}

.video-overlay {
  position: absolute;
  inset: 0;
  background: radial-gradient(circle at center, rgba(10, 10, 10, 0.4) 0%, rgba(10, 10, 10, 0.9) 100%);
}

.content {
  position: relative;
  z-index: 10;
  max-width: 800px;
  width: 90%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 32px;
  text-align: center;
}

.brand {
  font-family: var(--display);
  font-size: 48px;
  font-weight: 800;
  letter-spacing: 2px;
  text-transform: uppercase;
  color: var(--ink);
}

.accent {
  color: var(--accent);
}

.subtitle {
  font-size: 16px;
  color: var(--ink-dim);
  margin-top: 8px;
}

.cards-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 24px;
  width: 100%;
}

.hub-card {
  padding: 32px 24px;
  border-radius: 16px;
  background: rgba(255, 255, 255, 0.03);
  backdrop-filter: blur(12px);
  border: 1px solid var(--edge);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-decoration: none;
  transition: all 0.25s cubic-bezier(0.16, 1, 0.3, 1);
}

.hub-card:hover {
  transform: translateY(-4px);
  background: rgba(255, 255, 255, 0.06);
  border-color: rgba(255, 45, 45, 0.4);
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.5), 0 0 20px rgba(255, 45, 45, 0.15);
}

.card-icon {
  font-size: 36px;
  margin-bottom: 12px;
}

.card-title {
  font-family: var(--display);
  font-size: 20px;
  font-weight: 700;
  letter-spacing: 1px;
  text-transform: uppercase;
  color: var(--ink);
  margin-bottom: 8px;
}

.card-desc {
  font-size: 13px;
  color: var(--muted);
  line-height: 1.5;
}

.footer-links {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 14px;
}

.sub-link {
  color: var(--ink-dim);
  font-family: var(--display);
  font-weight: 600;
  letter-spacing: 1px;
  text-transform: uppercase;
  transition: color 0.15s ease;
}

.sub-link:hover {
  color: var(--ink);
}

.sep {
  color: var(--muted);
}
</style>
