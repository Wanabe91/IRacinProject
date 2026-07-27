<template>
  <div class="wrap">
    <TopBar crumb="Live" to="/main" />

    <div class="banner" v-if="liveStore.error">{{ liveStore.error }}</div>

    <div class="live">
      <LiveHudGauges />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import TopBar from '@/shared/ui/TopBar.vue'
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
.live {
  max-width: 1100px;
  width: 100%;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
</style>
