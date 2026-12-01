<script setup lang="ts">
defineProps<{ label: string; rows: number }>()
</script>

<template>
  <div role="status" class="loading-rows loading-hint">
    <span class="sr-only">{{ label }}</span>
    <div v-for="n in rows" :key="n" aria-hidden="true">
      <i class="skeleton-bar"></i><i class="skeleton-bar"></i>
    </div>
  </div>
</template>

<style scoped>
.loading-rows > div { display: grid; gap: 9px; padding-block: 14px; }
.loading-rows > div + div { border-top: 1px solid var(--line); }
.skeleton-bar { width: 42%; height: 12px; }
.skeleton-bar + i { width: 73%; height: 9px; }
</style>
