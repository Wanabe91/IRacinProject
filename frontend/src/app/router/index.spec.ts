import { describe, expect, it, vi } from 'vitest'
import { createRouter, createMemoryHistory } from 'vue-router'
import { routes, attachAuthGuard } from './index'

describe('гейт профиля', () => {
  it('уводит на вход с ?next, когда учётки нет', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes })
    attachAuthGuard(router, { isAuthenticated: async () => false })
    await router.push('/profile')
    expect(router.currentRoute.value.fullPath).toBe('/?next=/profile')
  })

  it('пускает на профиль, когда учётка есть', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes })
    attachAuthGuard(router, { isAuthenticated: async () => true })
    await router.push('/profile')
    expect(router.currentRoute.value.fullPath).toBe('/profile')
  })

  it('не гейтит остальные маршруты', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes })
    const probe = vi.fn(async () => false)
    attachAuthGuard(router, { isAuthenticated: probe })
    await router.push('/analysis')
    expect(router.currentRoute.value.fullPath).toBe('/analysis')
    expect(probe).not.toHaveBeenCalled()
  })
})
