<template>
  <header class="header-nav">
    <div class="brand">
      <router-link to="/main" class="brand-link">
        <span class="logo-accent">iR</span>acing Coach
      </router-link>
    </div>

    <nav class="nav-links">
      <router-link to="/analysis" class="nav-item">Analysis</router-link>
      <router-link to="/live" class="nav-item">Live Telemetry</router-link>
      <router-link to="/profile" class="nav-item">Profile</router-link>
      <router-link to="/settings" class="nav-item">Settings</router-link>
    </nav>

    <div class="header-actions">
      <slot name="actions"></slot>
    </div>
  </header>
</template>

<style scoped>
.header-nav {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 24px;
  background: rgba(10, 10, 10, 0.85);
  backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--edge);
  position: sticky;
  top: 0;
  z-index: 100;
}

.brand-link {
  font-family: var(--display);
  font-size: 22px;
  font-weight: 700;
  letter-spacing: 1px;
  color: var(--ink);
  text-transform: uppercase;
}

.logo-accent {
  color: var(--accent);
}

.nav-links {
  display: flex;
  align-items: center;
  gap: 20px;
}

.nav-item {
  font-family: var(--body);
  font-size: 14px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
  color: var(--ink-dim);
  transition: color 0.15s ease;
  padding: 4px 8px;
  border-radius: 4px;
}

.nav-item:hover,
.nav-item.router-link-active {
  color: var(--ink);
}

.nav-item.router-link-active {
  background: rgba(255, 255, 255, 0.05);
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}
</style>
