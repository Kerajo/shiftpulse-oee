<script setup lang="ts">
import { Moon, Sun } from '@lucide/vue'
import { onMounted, onUnmounted, ref } from 'vue'

const root = document.documentElement
const dark = ref(root.dataset.theme === 'dark')
const observer = new MutationObserver(() => { dark.value = root.dataset.theme === 'dark' })
onMounted(() => observer.observe(root, { attributes: true, attributeFilter: ['data-theme'] }))
onUnmounted(() => observer.disconnect())

function toggle() {
  const theme = dark.value ? 'light' : 'dark'
  root.dataset.theme = theme
  dark.value = theme === 'dark'
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark.value ? '#101011' : '#f5f5f3')
  try { localStorage.setItem('shiftpulse.theme', theme) } catch {}
}
</script>

<template>
  <button class="theme-toggle" type="button" aria-label="Тёмная тема" :aria-pressed="dark"
    :title="dark ? 'Включить светлую тему' : 'Включить тёмную тему'" @click="toggle">
    <component :is="dark ? Sun : Moon" :size="17" :stroke-width="1.75" aria-hidden="true" />
    <span>{{ dark ? 'Светлая тема' : 'Тёмная тема' }}</span>
  </button>
</template>

<style scoped>
.theme-toggle { display: flex; align-items: center; gap: 12px; min-height: 40px; padding: 8px 16px; border: 0; border-radius: 7px; color: var(--muted); background: transparent; font-weight: 500; }
.theme-toggle:hover { color: var(--ink); background: var(--canvas); }
@media (max-width: 1050px) {
  .theme-toggle { justify-content: center; min-width: 36px; padding-inline: 6px; }
  .theme-toggle span { display: none; }
}
</style>
