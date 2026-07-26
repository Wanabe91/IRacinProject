<template>
  <!--
    Развилка (маршрут `/main`). Отсюда два пути: разбор уже импортированных
    сессий и живая телеметрия.

    Сюда приходят двумя способами: после входа на `/` и по ссылке «без входа»
    оттуда же. Состояния входа страница не показывает вовсе — ни кнопки входа,
    ни выхода: выход живёт в настройках (`/settings`), а единственное, что
    учётки требует, — профиль, и его гейтит сервер. Поэтому здесь нет ни
    запросов, ни реактивного состояния, только разметка.
  -->
  <div class="stage">
    <AmbientBackdrop variant="stage" />

    <nav class="top-nav">
      <router-link class="nav-link" to="/profile">Profile</router-link>
      <router-link class="nav-link" to="/settings">Settings</router-link>
    </nav>

    <div class="content">

      <div class="brand">
        <!-- Тот же знак, что на входе: одна марка на весь сайт. -->
        <BrandMark :size="132" />
        <div class="brand-name">iRacing Coach</div>
      </div>

      <div class="cards">
        <router-link class="card" to="/live">
          <div class="card-eyebrow"><span class="card-dot is-live"></span><span>Live</span></div>
          <div class="card-title">Live Telemetry</div>
          <div class="card-note">Real-time fuel, pace &amp; strategist calls while you drive</div>
        </router-link>
        <router-link class="card" to="/analysis">
          <div class="card-eyebrow"><span>Review</span></div>
          <div class="card-title">Previous Runs Analysis</div>
          <div class="card-note">Break down past sessions, laps &amp; consistency</div>
        </router-link>
      </div>

    </div>
  </div>
</template>

<script setup lang="ts">
import BrandMark from '@/shared/ui/BrandMark.vue'
import AmbientBackdrop from '@/shared/ui/AmbientBackdrop.vue'
</script>

<style scoped>
.stage {
  position: relative;
  width: 100%;
  height: 100vh;
  min-height: 640px;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}

/* Навигация — ненавязчиво в углу поверх сцены. */
.top-nav {
  position: absolute;
  top: 22px;
  right: 26px;
  z-index: 3;
  display: flex;
  gap: 10px;
}
.nav-link {
  font-family: var(--display);
  font-weight: 600;
  font-size: 12px;
  letter-spacing: 3px;
  text-transform: uppercase;
  color: #9c9c9c;
  padding: 8px 14px;
  border-radius: 9px;
  border: 1px solid rgba(255, 255, 255, .14);
  background: rgba(255, 255, 255, .04);
  transition: border-color .2s ease, color .2s ease;
}
.nav-link:hover { color: #eaeaea; border-color: rgba(255, 255, 255, .4); }

.content {
  position: relative;
  z-index: 2;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 52px;
  padding: 40px;
}

.brand {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
  animation: rise .9s ease both;
}

.brand-name {
  font-family: var(--display);
  font-weight: 700;
  font-size: 44px;
  letter-spacing: 6px;
  color: #e8e8e8;
  line-height: 1;
  text-transform: uppercase;
}

.cards {
  display: flex;
  gap: 24px;
  flex-wrap: wrap;
  justify-content: center;
  animation: rise 1s ease .15s both;
}

/* Внимание: .card здесь — большая стеклянная карточка навигации (300px,
   blur, подъём на hover). На live/profile/settings тем же именем назван
   обычный контейнер-панель — это разные вещи с одним именем, поэтому смысл
   развилки остаётся в scoped-стилях этой страницы и не переезжает в
   chrome.css вместе со вторым смыслом (Задача 5). */
.card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  width: 300px;
  padding: 24px 30px;
  border-radius: 16px;
  text-align: left;
  text-decoration: none;
  background: linear-gradient(135deg, rgba(255, 255, 255, .07), rgba(255, 255, 255, .02));
  border: 1px solid rgba(255, 255, 255, .16);
  backdrop-filter: blur(8px);
  box-shadow: 0 18px 50px rgba(0, 0, 0, .5), inset 0 1px 0 rgba(255, 255, 255, .08);
  transition: transform .25s ease, box-shadow .25s ease, border-color .25s ease;
}

/* router-link по умолчанию рендерит <a>, поэтому селектор эталона a.card
   продолжает работать без изменений. */
a.card:hover,
a.card:focus-visible {
  transform: translateY(-4px);
  box-shadow: 0 26px 60px rgba(0, 0, 0, .6);
  border-color: rgba(255, 255, 255, .4);
}

a.card:focus-visible {
  outline: 2px solid rgba(255, 255, 255, .7);
  outline-offset: 3px;
}

.card-eyebrow {
  display: flex;
  align-items: center;
  gap: 10px;
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  letter-spacing: 3px;
  color: #a8a8a8;
  text-transform: uppercase;
}

.card-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: #6e6e6e;
}

/* Инлайн-стиль эталона (web/main.html:367) — цвет точки Live, тем же
   значением, но классом, а не атрибутом style в разметке. */
.card-dot.is-live { background: #7bd; }

.card-title {
  font-family: var(--display);
  font-weight: 700;
  font-size: 26px;
  color: var(--ink);
  line-height: 1.05;
}

.card-note {
  font-size: 14px;
  color: var(--ink-dim);
  letter-spacing: .3px;
}

/* Узкий экран: карточка в 300px плюс отступы по 40px не влезает в 375px и
   держится только на overflow у .stage. Отдаём ей всю ширину. */
@media (max-width: 420px) {
  .content { padding: 32px 20px; gap: 40px; }
  .card { width: 100%; }
  .brand-name { font-size: 34px; letter-spacing: 4px; }
}

/* Фон дышит бесконечно — тем, кто просил меньше движения, отдаём статику.
   .backdrop-base/.backdrop-sheen/.sweep/.track-video гасятся в AmbientBackdrop,
   .brand-mark path/circle — в BrandMark; здесь ровно два правила, которые
   принадлежат этой странице. */
@media (prefers-reduced-motion: reduce) {
  .brand,
  .cards {
    animation: none;
  }
}
</style>
