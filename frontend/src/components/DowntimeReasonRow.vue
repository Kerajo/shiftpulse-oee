<script setup lang="ts">
import { ChevronDown } from '@lucide/vue'
import type { Reason } from '../api'
import { minutes } from '../format'
import ReasonLabel from './ReasonLabel.vue'

withDefaults(defineProps<{ category: Reason; seconds: number; scaleSeconds: number; expanded?: boolean | null }>(), { expanded: null })
</script>

<template>
  <component :is="expanded != null ? 'button' : 'div'" class="reason-toggle"
    :type="expanded != null ? 'button' : undefined" :aria-expanded="expanded ?? undefined"
    :data-category="category" :class="{ zero: seconds === 0 }">
    <ReasonLabel :category="category" />
    <span class="reason-track" aria-hidden="true"><i :style="{ width: (scaleSeconds > 0 ? Math.min(100, seconds / scaleSeconds * 100) : 0) + '%' }" /></span>
    <strong>{{ minutes(seconds) }} <small>мин</small></strong>
    <ChevronDown v-if="expanded != null" class="reason-chevron" aria-hidden="true" />
  </component>
</template>

<style scoped>
.reason-toggle { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(16px, 1fr) minmax(7ch, max-content) 14px; align-items: center; width: 100%; min-height: 39px; padding: 5px 7px; gap: 8px; border: 0; border-radius: 7px; background: transparent; color: inherit; font: inherit; text-align: start; }
strong { text-align: end; font-weight: 600; white-space: nowrap; }
small { color: var(--muted); font-size: var(--text-label); font-weight: 500; }
.zero { color: var(--muted); }
[data-category="breakdown"] { --reason-color: var(--accent); }
[data-category="material"] { --reason-color: light-dark(#3274ad, #a7cefa); }
[data-category="changeover"] { --reason-color: light-dark(#7955a4, #d9b8f9); }
[data-category="other"] { --reason-color: light-dark(#39786b, #9ed8bb); }
[data-category="unclassified"] { --reason-color: light-dark(#9b641e, #edc58a); }
.reason-toggle :deep(.reason-label .icon) { color: var(--reason-color); }
.reason-chevron { width: 14px; height: 14px; color: var(--muted); }
[aria-expanded=true] .reason-chevron { transform: rotate(180deg); }
@media (prefers-reduced-motion: no-preference) { .reason-chevron { transition: transform var(--motion-fast) var(--motion-ease); } }
button:is(:hover, :focus-visible, [aria-expanded=true]) { background: var(--canvas); }
.reason-track { display: block; height: 4px; overflow: hidden; background: light-dark(#f0efed, #303638); border-radius: 3px; }
.reason-track i { display: block; height: 100%; background: var(--reason-color); border-radius: inherit; }
.chart-row { grid-template-columns: minmax(0, 1fr) auto; gap: 6px 12px; padding: 7px 0 10px; }
.chart-row strong { grid-column: 2; grid-row: 1; }
.chart-row .reason-track { grid-column: 1 / -1; grid-row: 2; height: 7px; border-radius: 5px; }
@container machine-causes (max-width: 370px) {
  .reason-toggle { grid-template-columns: minmax(0, 1fr) auto 14px; gap: 5px; }
  .reason-track { display: none; }
}
</style>
