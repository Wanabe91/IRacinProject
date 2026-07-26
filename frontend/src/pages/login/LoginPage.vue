<template>
  <!--
    Вход по макету Claude Design (Login.dc.html) — с него сайт и открывается
    (маршрут `/`). Учётка нужна только онлайн-слою (каталог машин/трасс,
    профиль, синк); локальный анализ работает без неё, отсюда вторая ссылка —
    «без входа», она ведёт на ту же развилку `/main`, что и успешный вход.

    Страница читает `?next=` и после входа уводит туда — так гейт `/profile`
    возвращает пилота на страницу, куда он шёл. Значение подставляется только
    если это внутренний путь (см. `safeNext` ниже).
  -->
  <div class="login-page">
    <div class="panel">
      <!-- Фон: ролик с трассы, под ним — дрейфующие заливки как запасной слой
           на случай, если видео не загрузилось (тот же приём, что на главной). -->
      <AmbientBackdrop variant="panel" />

      <div class="brand-side">
        <div class="brand-head">
          <!-- Та же заглушка логотипа, что на главной: траектория через
               поворот с отмеченным апексом. Один файл на весь сайт. -->
          <BrandMark :size="74" />
          <div>
            <h1 class="brand-name">iRacing<br>Coach</h1>
            <p class="brand-note">Telemetry, lap analysis and an AI race engineer — signed in with your
              iRacing account.</p>
          </div>
        </div>
        <div class="brand-foot">
          <span class="live-dot" aria-hidden="true"></span>
          <span>Secure OAuth2 sign-in</span>
        </div>
      </div>

      <form class="form-side" @submit.prevent="submit">
        <div>
          <div class="lbl">Welcome back</div>
          <div class="form-title">Sign in</div>
        </div>

        <div class="rows">
          <input class="fld" v-model="email" type="email" autocomplete="username"
                 placeholder="Email" required>
          <input class="fld" v-model="password" type="password" autocomplete="current-password"
                 placeholder="Password" required>
        </div>

        <div class="divider" aria-hidden="true">
          <span></span><span class="divider-label">OAuth2 app</span><span></span>
        </div>

        <div class="pair">
          <input class="fld" v-model="clientId" type="text" autocomplete="off"
                 placeholder="Client ID" required>
          <input class="fld" v-model="clientSecret" type="password" autocomplete="off"
                 placeholder="Client secret" required>
        </div>

        <p class="hint">From your OAuth2 app in the iRacing member site (Account &rarr; OAuth2
          Applications).</p>

        <p class="error" v-if="error">{{ error }}</p>

        <button class="enter" type="submit" :disabled="busy">
          {{ busy ? 'Signing in…' : 'Enter →' }}
        </button>

        <router-link class="skip" to="/main">Continue without signing in &rarr;</router-link>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/entities/auth/model/authStore'
import BrandMark from '@/shared/ui/BrandMark.vue'
import AmbientBackdrop from '@/shared/ui/AmbientBackdrop.vue'

const router = useRouter()
const authStore = useAuthStore()

const email = ref('')
const password = ref('')
const clientId = ref('')
const clientSecret = ref('')
const error = ref('')
const busy = ref(false)

/** Куда уводить после входа: `?next=` только внутренним путём, иначе развилка.
 *  Обратный слэш проверяется наравне с прямым: `/\evil.com` браузер разбирает
 *  ровно как `//evil.com` — адрес чужого домена. */
function safeNext(): string {
  const raw = new URLSearchParams(location.search).get('next') ?? ''
  return /^\/(?![/\\])/.test(raw) ? raw : '/main'
}

async function submit() {
  busy.value = true
  error.value = ''
  try {
    await authStore.login({
      email: email.value,
      password: password.value,
      client_id: clientId.value,
      client_secret: clientSecret.value,
    })
    router.push(safeNext())
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
/* Центрирование панели — в эталоне было на body (web/login.html:29-37); body
   теперь общий для всех страниц, поэтому переезжает на корень компонента. */
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px;
}

.panel {
  position: relative;
  width: 100%;
  max-width: 960px;
  min-height: 600px;
  border-radius: 22px;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, .1);
  display: flex;
  box-shadow: 0 40px 100px rgba(0, 0, 0, .65);
}

/* -- брендовая половина -------------------------------------------------- */

.brand-side {
  position: relative;
  flex: 1;
  padding: 56px 48px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 40px;
  border-right: 1px solid rgba(255, 255, 255, .08);
}

.brand-head {
  display: flex;
  flex-direction: column;
  gap: 28px;
}

.brand-name {
  font-family: var(--display);
  font-weight: 700;
  font-size: 44px;
  letter-spacing: 4px;
  color: #f0f0f0;
  line-height: 1;
  text-transform: uppercase;
}

.brand-note {
  margin-top: 16px;
  font-size: 15px;
  color: var(--ink-dim);
  max-width: 250px;
  line-height: 1.55;
}

.brand-foot {
  display: flex;
  align-items: center;
  gap: 8px;
}

.live-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 8px rgba(255, 45, 45, .7);
  animation: flicker 1.6s ease-in-out infinite;
}

.brand-foot span:last-child {
  font-size: 12px;
  letter-spacing: 2px;
  color: #8a8a8a;
  text-transform: uppercase;
}

/* -- форма --------------------------------------------------------------- */

.form-side {
  position: relative;
  width: 420px;
  flex-shrink: 0;
  padding: 56px 46px;
  background: rgba(12, 12, 12, .55);
  backdrop-filter: blur(14px);
  display: flex;
  flex-direction: column;
  gap: 18px;
  animation: rise .7s ease both;
}

.lbl {
  font-size: 11px;
  letter-spacing: 2px;
  color: #8a8a8a;
  text-transform: uppercase;
}

.form-title {
  font-family: var(--display);
  font-weight: 700;
  font-size: 32px;
  color: var(--ink);
  text-transform: uppercase;
  letter-spacing: 1px;
}

.rows {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.pair { display: flex; gap: 10px; }

.fld {
  width: 100%;
  min-width: 0;
  padding: 13px 15px;
  border-radius: 10px;
  background: rgba(255, 255, 255, .04);
  border: 1px solid rgba(255, 255, 255, .14);
  color: #eaeaea;
  font-family: var(--body);
  font-size: 15px;
  outline: none;
  transition: border-color .2s ease, background .2s ease;
}
.fld::placeholder { color: #7d7d7d; }
.fld:focus { border-color: rgba(255, 255, 255, .5); background: rgba(255, 255, 255, .06); }

.divider {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 2px 0;
}
.divider span:first-child,
.divider span:last-child { flex: 1; height: 1px; background: rgba(255, 255, 255, .1); }
.divider-label {
  font-size: 10px;
  letter-spacing: 2px;
  color: #6f6f6f;
  text-transform: uppercase;
}

.hint {
  font-size: 12px;
  color: #7d7d7d;
  line-height: 1.45;
}

.error {
  font-size: 13px;
  color: #ff8a8a;
  line-height: 1.4;
}

.enter {
  margin-top: 4px;
  padding: 14px;
  border-radius: 10px;
  background: #f0f0f0;
  color: #111;
  font-family: var(--display);
  font-weight: 700;
  font-size: 15px;
  letter-spacing: 2px;
  text-transform: uppercase;
  text-align: center;
  cursor: pointer;
  border: none;
  transition: transform .2s ease, box-shadow .2s ease, background .2s ease;
}
.enter:hover:not(:disabled) { transform: translateY(-2px); box-shadow: 0 12px 30px rgba(0, 0, 0, .5); }
.enter:disabled { background: #8f8f8f; cursor: progress; }

.skip {
  font-size: 14px;
  text-align: center;
  border-bottom: 1px solid rgba(255, 255, 255, .15);
  padding-bottom: 6px;
  align-self: center;
}

/* Две половины по 420px+ не влезают в узкий экран: складываем в столбец и
   отпускаем фиксированную ширину формы. */
@media (max-width: 820px) {
  .login-page { padding: 0; }
  .panel { flex-direction: column; border-radius: 0; border: none; min-height: 100vh; }
  .brand-side { padding: 40px 28px 28px; border-right: none; gap: 24px; }
  .brand-name { font-size: 34px; letter-spacing: 3px; }
  .form-side { width: 100%; padding: 28px; }
}

/* `.bg-wash`/`.sweep`/`.bg-video` — в AmbientBackdrop, `.brand-mark path`/
   `.brand-mark circle` — в BrandMark, оба уже гасят себя под reduce. Здесь —
   ровно три правила, принадлежащие этой странице. */
@media (prefers-reduced-motion: reduce) {
  .live-dot { animation: none; }
  .form-side { animation: none; }
  .enter:hover:not(:disabled) { transform: none; }
}
</style>
