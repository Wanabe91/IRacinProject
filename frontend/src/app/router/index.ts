import { createRouter, createWebHistory, type Router, type RouteRecordRaw } from 'vue-router'
import LoginPage from '@/pages/login/LoginPage.vue'
import MainPage from '@/pages/main/MainPage.vue'
import AnalysisPage from '@/pages/analysis/AnalysisPage.vue'
import LivePage from '@/pages/live/LivePage.vue'
import ProfilePage from '@/pages/profile/ProfilePage.vue'
import SettingsPage from '@/pages/settings/SettingsPage.vue'

export const routes: RouteRecordRaw[] = [
  { path: '/', name: 'login', component: LoginPage },
  { path: '/main', name: 'main', component: MainPage },
  { path: '/analysis', name: 'analysis', component: AnalysisPage },
  { path: '/live', name: 'live', component: LivePage },
  { path: '/profile', name: 'profile', component: ProfilePage },
  { path: '/settings', name: 'settings', component: SettingsPage },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})

/** Кто решает, есть ли учётка. Отдельным интерфейсом — чтобы guard
 *  тестировался без сети и без Pinia. */
export interface AuthProbe {
  isAuthenticated: () => Promise<boolean>
}

/** Клиентский слой гейта профиля. Серверный редирект в api.py ловит только
 *  набранный руками путь: переход внутри SPA до сервера не доходит, и без
 *  этого guard'а профиль открывался бы без учётки. Проверяем ровно этот
 *  маршрут — остальные страницы открыты всем, локальный анализ учётки не
 *  требует. */
export function attachAuthGuard(router: Router, probe: AuthProbe): void {
  router.beforeEach(async (to) => {
    if (to.name !== 'profile') return true
    if (await probe.isAuthenticated()) return true
    return { path: '/', query: { next: to.path } }
  })
}
