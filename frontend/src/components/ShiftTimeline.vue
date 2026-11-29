<script setup lang="ts">
import { computed, ref } from 'vue'
import { stateLabels, type ShiftSummary } from '../api'
import { minutes, range, time } from '../format'

const props = defineProps<{ shift: Pick<ShiftSummary, 'start' | 'end' | 'intervals'>; selected: string | null; replay?: boolean }>()
const emit = defineEmits<{ select: [id: string] }>()
const start = computed(() => Date.parse(props.shift.start))
const span = computed(() => Date.parse(props.shift.end) - start.value)
const hours = computed(() => Array.from({ length: 9 }, (_, i) => time(start.value + span.value * (i / 8))))
// В обзоре суммы по состояниям берём из интервалов shifts.source.intervals за всю смену.
// В демонстрации длительность открытого интервала ограничена текущим временем прогона.
const totals = computed(() => {
  const seconds = { RUN: 0, STOP: 0, BREAK: 0, NO_SIGNAL: 0 }
  for (const item of props.shift.intervals) seconds[item.state] += item.seconds
  return seconds
})
const remaining = computed(() => Math.max(0, span.value / 1000 - Object.values(totals.value).reduce((sum, seconds) => sum + seconds, 0)))
const segments = computed(() => {
  const intervals = props.shift.intervals.map(item => ({
    ...item, label: stateLabels[item.state],
  }))
  if (!props.replay || !remaining.value) return intervals
  return [...intervals, {
    record_id: 'future', state: 'future', label: 'Осталось до конца смены',
    start: new Date(Date.parse(props.shift.end) - remaining.value * 1000).toISOString(),
    end: props.shift.end, seconds: remaining.value,
  }]
})
const hovered = ref<string | null>(null)
const focused = ref<string | null>(null)
const active = computed(() => segments.value.find(item => item.record_id === (hovered.value ?? focused.value)))
const tooltipAnchor = computed(() => {
  if (!active.value || !span.value) return '0cqi'
  const midpoint = (Date.parse(active.value.start) + Date.parse(active.value.end)) / 2
  return (midpoint - start.value) / span.value * 100 + 'cqi'
})
function dismissTooltip() {
  hovered.value = null
  focused.value = null
}
</script>

<template>
  <section class="surface timeline-panel" aria-labelledby="timeline-heading">
    <header class="section-heading timeline-heading">
      <h2 id="timeline-heading" tabindex="-1">Хронология смены</h2>
      <ul class="legend" aria-label="Состояния станка">
        <li v-for="(label, state) in stateLabels" v-show="state !== 'NO_SIGNAL' || totals[state]" :key="state"><i class="state-dot" :class="state" />{{ label }} <b>{{ minutes(totals[state]) }} мин</b></li>
      </ul>
    </header>
    <div class="timeline-wrap">
      <div class="timeline" role="group" aria-label="Состояния станка по времени">
      <component v-for="interval in segments" :key="interval.record_id" :is="interval.state === 'STOP' ? 'button' : 'span'"
        class="timeline-segment" :class="interval.state" :style="{ flexGrow: interval.seconds }"
        :type="interval.state === 'STOP' ? 'button' : undefined" :role="interval.state === 'STOP' ? undefined : 'img'"
        tabindex="0" :aria-pressed="interval.state === 'STOP' ? selected === interval.record_id : undefined"
        :aria-label="`${interval.label} ${range(interval.start, interval.end)}, ${minutes(interval.seconds)} мин`"
        @pointerenter="hovered = interval.record_id" @pointerleave="hovered = null"
        @focus="focused = interval.record_id" @blur="focused = null" @keydown.esc="dismissTooltip"
        @click="interval.state === 'STOP' && emit('select', interval.record_id)">
        <span v-if="interval.state === 'STOP'" class="stop-minutes">{{ minutes(interval.seconds) }}<span class="segment-unit"> мин</span></span>
      </component>
      </div>
      <span v-if="active" class="tooltip-layer" aria-hidden="true">
        <span class="interval-tooltip" :style="{ '--anchor': tooltipAnchor }">{{ range(active.start, active.end) }} · {{ minutes(active.seconds) }} мин</span>
      </span>
    </div>
    <div class="timeline-axis" aria-hidden="true">
      <time v-for="(hour, i) in hours" :key="i" :style="{ left: `${i * 12.5}%` }">{{ hour }}</time>
    </div>
  </section>
</template>

<style scoped>
.NO_SIGNAL { background: #aa94cf; }
.future { background: var(--line); }
.legend li { padding: 3px 7px; gap: 5px; background: var(--canvas); border-radius: 6px; }
.legend b { font-size: var(--text-body); }
.timeline-wrap { position: relative; }
.tooltip-layer { position: absolute; z-index: 2; inset-inline: 0; bottom: calc(100% + 5px); container-type: inline-size; pointer-events: none; }
.interval-tooltip {
  display: block; width: max-content; max-width: 100%; padding: 4px 8px; border-radius: 6px;
  background: var(--ink); color: white; font-size: var(--text-label); font-weight: 500;
  transform: translateX(clamp(0px, calc(var(--anchor) - 50%), calc(100cqi - 100%)));
}
@media (prefers-reduced-motion: no-preference) {
  .timeline-segment { transition: flex-grow var(--motion-panel) var(--motion-ease); }
}
</style>
