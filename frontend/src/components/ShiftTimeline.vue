<script setup lang="ts">
import { computed } from 'vue'
import { stateLabels, type ShiftSummary } from '../api'
import { minutes, range, time } from '../format'

const props = defineProps<{ shift: Pick<ShiftSummary, 'start' | 'end' | 'intervals'>; selected: string | null; replay?: boolean }>()
const emit = defineEmits<{ select: [id: string] }>()
const start = computed(() => Date.parse(props.shift.start))
const span = computed(() => Date.parse(props.shift.end) - start.value)
const hours = computed(() => Array.from({ length: 9 }, (_, i) => time(start.value + span.value * (i / 8))))
const totals = computed(() => {
  const seconds = { RUN: 0, STOP: 0, BREAK: 0, NO_SIGNAL: 0 }
  for (const item of props.shift.intervals) seconds[item.state] += item.seconds
  return seconds
})
const remaining = computed(() => Math.max(0, span.value / 1000 - Object.values(totals.value).reduce((sum, seconds) => sum + seconds, 0)))
</script>

<template>
  <section class="surface timeline-panel" aria-labelledby="timeline-heading">
    <header class="section-heading timeline-heading">
      <h2 id="timeline-heading" tabindex="-1">Хронология смены</h2>
      <ul class="legend" aria-label="Состояния станка">
        <li v-for="(label, state) in stateLabels" v-show="state !== 'NO_SIGNAL' || totals[state]" :key="state"><i class="state-dot" :class="state" />{{ label }} <b>{{ minutes(totals[state]) }} мин</b></li>
      </ul>
    </header>
    <div class="timeline" aria-label="Состояния станка по времени">
      <template v-for="interval in shift.intervals" :key="interval.record_id">
        <button v-if="interval.state === 'STOP'" type="button" class="timeline-segment STOP"
          :style="{ flexGrow: interval.seconds }" :aria-pressed="selected === interval.record_id"
          :aria-label="`Простой ${range(interval.start, interval.end)}, ${minutes(interval.seconds)} мин`"
          :title="`${range(interval.start, interval.end)} · ${minutes(interval.seconds)} мин`"
          @click="emit('select', interval.record_id)">
          <span class="stop-minutes">{{ minutes(interval.seconds) }}<span class="segment-unit"> мин</span></span>
        </button>
        <span v-else class="timeline-segment" :class="interval.state" :style="{ flexGrow: interval.seconds }"
          :title="`${stateLabels[interval.state]} ${range(interval.start, interval.end)}`">
          <span class="sr-only">{{ stateLabels[interval.state] }} {{ range(interval.start, interval.end) }}</span>
        </span>
      </template>
      <span v-if="replay && remaining" class="timeline-segment future" :style="{ flexGrow: remaining }" aria-hidden="true"></span>
    </div>
    <div class="timeline-axis" aria-hidden="true">
      <time v-for="(hour, i) in hours" :key="i" :style="{ left: `${i * 12.5}%` }">{{ hour }}</time>
    </div>
  </section>
</template>

<style scoped>
.NO_SIGNAL { background: #aa94cf; }
.future { background: var(--line); }
@media (prefers-reduced-motion: no-preference) {
  .timeline-segment { transition: flex-grow var(--motion-panel) var(--motion-ease); }
}
</style>
