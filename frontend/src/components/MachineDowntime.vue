<script setup lang="ts">
import { minutes } from '../format'

defineProps<{ machine: string; product: string; totalSeconds: number }>()
</script>

<template>
  <article class="machine-reasons" :aria-label="machine">
    <header>
      <div><h3>{{ machine }}</h3><span class="reason-products">{{ product }}</span></div>
      <p class="reason-total">{{ minutes(totalSeconds) }} <small>мин</small></p>
    </header>
    <slot />
  </article>
</template>

<style scoped>
.machine-reasons { min-width: 0; border: 1px solid var(--line); border-radius: 13px; padding: 0 8px 6px; container: machine-causes / inline-size; }
header { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin: 0 -8px 5px; padding: 12px 15px; border-radius: 12px 12px 0 0; background: var(--canvas); }
h3 { font-size: 1rem; }
.reason-products, small { color: var(--muted); font-size: var(--text-label); font-weight: 500; letter-spacing: normal; }
.reason-total { font-size: 1.5rem; font-weight: 600; letter-spacing: -.04em; white-space: nowrap; }
</style>
