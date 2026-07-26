<template>
  <div class="login-page">
    <div class="stage">
      <div class="card">
        <div class="brand">
          <span class="brand-accent">iR</span>acing Coach
        </div>
        <p class="subtitle">Вход в аккаунт iRacing для синхронизации метаданных</p>

        <form @submit.prevent="handleLogin" class="form">
          <div class="field">
            <label>Email аккаунта iRacing</label>
            <input v-model="email" type="email" placeholder="driver@domain.com" required />
          </div>

          <div class="field">
            <label>Пароль</label>
            <input v-model="password" type="password" placeholder="••••••••" required />
          </div>

          <div class="field">
            <label>Client ID (OAuth)</label>
            <input v-model="clientId" type="text" placeholder="Client ID" required />
          </div>

          <div class="field">
            <label>Client Secret (OAuth)</label>
            <input v-model="clientSecret" type="password" placeholder="Client Secret" required />
          </div>

          <div v-if="error" class="error-msg">{{ error }}</div>

          <button type="submit" class="submit-btn" :disabled="loading">
            {{ loading ? 'Вход...' : 'Войти в iRacing' }}
          </button>

          <div class="divider">
            <span>или</span>
          </div>

          <router-link to="/main" class="guest-btn">
            Продолжить без входа (Локальный анализ)
          </router-link>
        </form>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/entities/auth/model/authStore'

const router = useRouter()
const authStore = useAuthStore()

const email = ref('')
const password = ref('')
const clientId = ref('')
const clientSecret = ref('')
const error = ref('')
const loading = ref(false)

async function handleLogin() {
  error.value = ''
  loading.value = true
  try {
    await authStore.login({
      email: email.value,
      password: password.value,
      client_id: clientId.value,
      client_secret: clientSecret.value,
    })
    router.push('/main')
  } catch (e: any) {
    error.value = e.message || 'Ошибка аутентификации'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--bg);
}

.card {
  width: 420px;
  max-width: 90vw;
  padding: 32px;
  border-radius: 16px;
  background: linear-gradient(135deg, rgba(255, 255, 255, 0.04), rgba(255, 255, 255, 0.015));
  border: 1px solid var(--edge);
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.6);
}

.brand {
  font-family: var(--display);
  font-size: 28px;
  font-weight: 700;
  letter-spacing: 1px;
  text-transform: uppercase;
  text-align: center;
}

.brand-accent {
  color: var(--accent);
}

.subtitle {
  text-align: center;
  font-size: 13px;
  color: var(--muted);
  margin-top: 6px;
  margin-bottom: 24px;
}

.form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

label {
  font-size: 12px;
  font-family: var(--display);
  font-weight: 600;
  letter-spacing: 1px;
  text-transform: uppercase;
  color: var(--ink-dim);
}

input {
  background: rgba(255, 255, 255, 0.04);
  border: 1px solid var(--edge);
  border-radius: 8px;
  padding: 10px 12px;
  color: var(--ink);
  font-family: var(--body);
  font-size: 14px;
}

input:focus {
  outline: none;
  border-color: var(--accent);
}

.submit-btn {
  padding: 12px;
  background: var(--accent);
  border: none;
  border-radius: 8px;
  color: #fff;
  font-family: var(--display);
  font-weight: 700;
  font-size: 14px;
  letter-spacing: 1px;
  text-transform: uppercase;
  margin-top: 8px;
  transition: opacity 0.15s ease;
}

.submit-btn:hover {
  opacity: 0.9;
}

.divider {
  text-align: center;
  border-bottom: 1px solid var(--edge);
  line-height: 0.1em;
  margin: 12px 0;
}

.divider span {
  background: #0e0e0e;
  padding: 0 10px;
  color: var(--muted);
  font-size: 12px;
}

.guest-btn {
  display: block;
  text-align: center;
  padding: 10px;
  border-radius: 8px;
  border: 1px solid var(--edge);
  background: rgba(255, 255, 255, 0.02);
  color: var(--ink-dim);
  font-family: var(--display);
  font-weight: 600;
  font-size: 13px;
  letter-spacing: 0.5px;
  text-transform: uppercase;

  &:hover {
    color: var(--ink);
    border-color: rgba(255, 255, 255, 0.2);
  }
}

.error-msg {
  padding: 10px;
  border-radius: 6px;
  background: rgba(255, 45, 45, 0.1);
  border: 1px solid rgba(255, 45, 45, 0.3);
  color: var(--bad);
  font-size: 13px;
}
</style>
