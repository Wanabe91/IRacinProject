<template>
  <div class="topbar">
    <div class="topbar-left">
      <router-link class="back" :to="to">← Back</router-link>
      <span class="crumb">{{ crumb }}</span>
    </div>
    <slot name="right" />
  </div>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ crumb: string; to?: string }>(), { to: '/main' })
</script>
