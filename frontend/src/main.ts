import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { router, attachAuthGuard } from './app/router'
import { useAuthStore } from '@/entities/auth/model/authStore'

const app = createApp(App)
app.use(createPinia())
app.use(router)

attachAuthGuard(router, {
  isAuthenticated: () => useAuthStore().isAuthenticated(),
})

app.mount('#app')
