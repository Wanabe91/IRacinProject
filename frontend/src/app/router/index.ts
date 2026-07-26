import { createRouter, createWebHistory } from 'vue-router'
import LoginPage from '@/pages/login/LoginPage.vue'
import MainPage from '@/pages/main/MainPage.vue'
import AnalysisPage from '@/pages/analysis/AnalysisPage.vue'
import LivePage from '@/pages/live/LivePage.vue'
import ProfilePage from '@/pages/profile/ProfilePage.vue'
import SettingsPage from '@/pages/settings/SettingsPage.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'login', component: LoginPage },
    { path: '/main', name: 'main', component: MainPage },
    { path: '/analysis', name: 'analysis', component: AnalysisPage },
    { path: '/live', name: 'live', component: LivePage },
    { path: '/profile', name: 'profile', component: ProfilePage },
    { path: '/settings', name: 'settings', component: SettingsPage },
  ],
})
