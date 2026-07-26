<template>
  <div class="live-page">
    <HeaderNav />

    <div class="wrap">
      <div v-if="liveStore.error" class="banner">
        {{ liveStore.error }}
      </div>

      <LiveHudGauges />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import HeaderNav from '@/widgets/header-nav/HeaderNav.vue'
import LiveHudGauges from '@/widgets/live-hud/LiveHudGauges.vue'
import { useLiveTelemetryStore } from '@/entities/telemetry/model/liveTelemetryStore'

const liveStore = useLiveTelemetryStore()

onMounted(() => {
  liveStore.startStream()
})

onUnmounted(() => {
  liveStore.stopStream()
})
</script>

<style scoped>
.live-page {
  min-height: 100vh;
  background: var(--bg);
}

.wrap {
  max-width: 1100px;
  margin: 0 auto;
  padding: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.banner {
  padding: 11px 14px;
  border-radius: 9px;
  background: rgba(255, 45, 45, 0.08);
  border: 1px solid rgba(255, 45, 45, 0.28);
  color: #e8a0a0;
  font-size: 13px;
}
</style>
