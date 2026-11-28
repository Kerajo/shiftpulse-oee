<script setup lang="ts">
import { computed } from 'vue'
import { percent } from '../format'

const props = defineProps<{ availability: number | null; performance: number | null; finished: boolean }>()
const availabilityText = computed(() => props.availability === null ? null : percent(props.availability))
const performanceText = computed(() => props.performance === null ? null : percent(props.performance))
</script>

<template>
  <div class="efficiency-strip">
    <dl aria-label="Эффективность за прошедшую часть смены">
      <div><dt>Доступность</dt><dd>{{ availabilityText ?? '—' }}</dd></div>
      <div><dt>Производительность</dt><dd>{{ performanceText ?? '—' }}</dd></div>
    </dl>
    <p v-if="!finished">OEE появится в конце смены, когда ОТК сообщит количество брака.</p>
  </div>
</template>

<style scoped>
.efficiency-strip { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 22px; margin-top: 16px; }
.efficiency-strip dl, .efficiency-strip dl > div { display: flex; align-items: baseline; flex-wrap: wrap; }
.efficiency-strip dl { gap: 4px 18px; }
.efficiency-strip dl > div { gap: 6px; }
.efficiency-strip dt { font-size: var(--text-body); color: var(--muted); }
.efficiency-strip p { font-size: var(--text-label); color: var(--muted); }
.efficiency-strip dd { min-inline-size: 7ch; font-size: var(--text-body); font-weight: 600; font-variant-numeric: tabular-nums; }
</style>
