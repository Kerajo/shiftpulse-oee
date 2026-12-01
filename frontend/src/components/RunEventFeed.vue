<script lang="ts">
import type { MachineState, RunDiagnostic, RunEvent } from '../api'

export interface FeedRow {
  key: string
  type: RunEvent['type'] | RunDiagnostic['type']
  at: string
  timestamp: number
  rank: number
  seq: number
  title: string
  stopId?: string
  state?: MachineState
  produced?: number
  context?: string
  text?: string
}
</script>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { stateLabels } from '../api'
import { number, time } from '../format'
import { readFastMotion } from '../motion'
import JournalPanel from './JournalPanel.vue'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
  runId?: string
  events: RunEvent[]
  diagnosticRows: FeedRow[]
  hasDiagnostics: boolean
}>()
const emit = defineEmits<{ select: [stopId: string] }>()

const filters = { all: 'Все', incidents: 'Разбор остановок', states: 'Состояния', output: 'Выпуск' } as const
const activeFilter = ref<keyof typeof filters>('all')
const filterGroup = ref<HTMLElement | null>(null)
const indicatorStyle = ref<{ transform: string; width: string; height: string; transition?: string }>()

function positionIndicator(animate: boolean) {
  const group = filterGroup.value
  const selected = group?.querySelector<HTMLButtonElement>('button[aria-pressed="true"]')
  if (!group || !selected) return
  const track = group.getBoundingClientRect()
  const button = selected.getBoundingClientRect()
  const transform = `translate(${button.left - track.left}px, ${button.top - track.top}px)`
  const width = button.width + 'px'
  const height = button.height + 'px'
  const current = indicatorStyle.value
  if (current?.transform === transform && current.width === width && current.height === height) return
  indicatorStyle.value = { transform, width, height, transition: animate && current ? undefined : 'none' }
}

watch(filterGroup, (group, _, onCleanup) => {
  indicatorStyle.value = undefined
  if (!group) return
  positionIndicator(false)
  const observer = new ResizeObserver(() => positionIndicator(false))
  observer.observe(group)
  group.querySelectorAll('button').forEach(button => observer.observe(button))
  onCleanup(() => observer.disconnect())
}, { flush: 'post' })
const feedScroll = ref<HTMLDivElement | null>(null)
const feedResults = ref<HTMLDivElement | null>(null)

function eventTitle(event: RunEvent) {
  if (event.type === 'state_changed') return event.state ? stateLabels[event.state] : 'Смена состояния'
  if (event.type === 'shift_finished') return 'Смена завершена'
  return event.cycle_no === undefined ? 'Цикл завершён' : 'Цикл ' + number(event.cycle_no)
}

const feedIcons = {
  machine_message: 'mark', master_note: 'note', analysis_started: 'spark', analysis_result: 'spark',
  state_changed: 'live', shift_finished: 'check',
} as const
const machineRows = computed<FeedRow[]>(() => props.events.map(event => ({
  key: 'machine-' + event.seq, type: event.type, at: event.occurred_at, timestamp: Date.parse(event.occurred_at),
  rank: 0, seq: event.seq, state: event.state, title: eventTitle(event), produced: event.produced,
  stopId: event.state === 'STOP' ? event.record_id : undefined,
})))

// События станка из replay_events и записи разбора из replay_diagnostics идут по часам прогона.
// При совпадении времени сначала показываем результат разбора, затем записи, на которых он основан.
const rows = computed(() => {
  if (activeFilter.value === 'output') return machineRows.value.filter(row => row.type === 'cycle_completed').reverse()
  if (activeFilter.value === 'states') return machineRows.value.filter(row => row.type !== 'cycle_completed').reverse()
  const machine = activeFilter.value === 'incidents' ? machineRows.value.filter(row => row.state === 'STOP') : machineRows.value
  return [...machine, ...props.diagnosticRows].sort((a, b) => b.timestamp - a.timestamp || b.rank - a.rank || b.seq - a.seq)
})

// Анимируем только смену фильтра: новые события часто приходят во время чтения ленты.
watch(activeFilter, () => {
  positionIndicator(true)
  const results = feedResults.value
  if (!results || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
  for (const animation of results.getAnimations()) animation.cancel()
  results.animate({ opacity: [.65, 1] }, readFastMotion())
}, { flush: 'post' })

watch([activeFilter, () => props.runId, () => rows.value.length], async (
  [filter, runId], [previousFilter, previousRunId],
) => {
  const viewport = feedScroll.value
  if (!viewport) return
  if (filter !== previousFilter || runId !== previousRunId) {
    viewport.scrollTop = 0
    return
  }
  if (viewport.scrollTop <= 0) return

  // Разбор может прийти с задержкой и вставиться выше видимой строки. Сохраняем её положение на экране.
  const headerBottom = viewport.querySelector('th')?.getBoundingClientRect().bottom ?? 0
  const anchor = Array.from(viewport.querySelectorAll('tbody tr')).find(row => row.getBoundingClientRect().bottom > headerBottom)
  if (!anchor) return
  const offset = () => anchor.getBoundingClientRect().top - viewport.getBoundingClientRect().top
  const previousOffset = offset()
  await nextTick()
  if (anchor.isConnected) viewport.scrollTop += offset() - previousOffset
})
</script>

<template>
  <JournalPanel class="feed-panel" heading-id="event-heading" title="Лента событий"
    :count="rows.length" count-label="Количество событий в ленте">
    <template #controls>
      <div ref="filterGroup" class="feed-filters" role="group" aria-label="Тип событий">
        <span v-show="indicatorStyle" class="filter-indicator" :style="indicatorStyle" aria-hidden="true"></span>
        <button v-for="(label, key) in filters" :key="key" type="button" :aria-pressed="activeFilter === key"
          @click="activeFilter = key">{{ label }}</button>
      </div>
    </template>
    <div ref="feedResults" class="feed-results">
      <p v-if="runId && activeFilter === 'incidents' && !hasDiagnostics" class="archive-notice">
        Запустите новый прогон, чтобы увидеть сообщения станка, заметки мастера и разбор причин по мере их поступления.
      </p>
      <div ref="feedScroll" class="feed-scroll" tabindex="0" role="region" aria-label="Прокрутка ленты событий">
        <table class="journal-table feed-table" aria-labelledby="event-heading">
          <colgroup><col class="feed-time-column" /><col /><col v-if="activeFilter !== 'incidents'" class="feed-output-column" /></colgroup>
          <thead><tr><th scope="col">Время</th><th scope="col">Событие</th><th v-if="activeFilter !== 'incidents'" scope="col" class="output-cell">Выпуск, шт.</th></tr></thead>
          <tbody><tr v-for="row in rows" :key="row.key" :data-kind="row.type" :data-state="row.state" :data-stop-id="row.stopId">
            <td><time :datetime="row.at">{{ time(row.at, true) }}</time></td>
            <td><div class="feed-entry">
              <span class="event-mark" aria-hidden="true">
                <UiIcon v-if="row.type !== 'cycle_completed'" :name="feedIcons[row.type]" />
              </span>
              <div class="event-copy">
                <div class="event-heading">
                  <span class="event-name">{{ row.title }}</span>
                  <button v-if="row.stopId" type="button" class="event-stop" :aria-label="'Открыть остановку ' + row.stopId"
                    @click="emit('select', row.stopId)">{{ row.stopId }}<UiIcon name="arrow" /></button>
                </div>
                <p v-if="row.text" class="event-text">{{ row.text }}</p>
                <span v-if="row.context" class="event-context">{{ row.context }}</span>
              </div>
            </div>
            </td>
            <td v-if="activeFilter !== 'incidents'" class="output-cell"><span :class="{ 'output-empty': row.produced === undefined }">{{ row.produced !== undefined ? '+' + number(row.produced) : '—' }}</span></td>
          </tr></tbody>
        </table>
        <p v-if="!rows.length" class="feed-empty">{{ events.length ? 'Событий этого типа пока нет.' : 'Первое событие ещё не поступило.' }}</p>
      </div>
    </div>
  </JournalPanel>
</template>

<style scoped>
.archive-notice { color: var(--muted); margin-bottom: var(--panel-pad-y); }
.feed-filters { position: relative; isolation: isolate; display: inline-flex; flex-wrap: wrap; max-width: 100%; align-items: center; padding: 3px; border-radius: 10px; background: light-dark(#f2f1ee, #303638); gap: 2px; }
.filter-indicator {
  position: absolute; top: 0; left: 0; pointer-events: none;
  border: 1px solid light-dark(#e1dbd7, #394145); border-radius: 7px; background: var(--surface);
}
.feed-filters button {
  position: relative;
  min-height: 36px; padding: 6px 12px; border-radius: 7px; border: 1px solid transparent;
  font: inherit; font-size: var(--text-body); font-weight: 600; line-height: 1.3;
}
.feed-filters button { background: transparent; color: var(--muted, light-dark(#686660, #b9c2c2)); }
.feed-filters button:hover,
.feed-filters button[aria-pressed='true'] { color: var(--ink); }
.feed-scroll { height: min(46vh, 27rem); overflow: auto; overflow-anchor: none; scrollbar-gutter: stable; }
.feed-scroll:focus-visible { outline-offset: -3px; }
.feed-table { table-layout: fixed; }
.feed-time-column { width: 7.5rem; }
.feed-output-column { width: 7rem; }
.feed-table :is(th, td) { padding: 8px 12px; }
.feed-table td { vertical-align: top; border-bottom: 1px solid var(--line); line-height: 24px; }
.feed-table th { position: sticky; top: 0; z-index: 1; background: var(--canvas, light-dark(#f6f6f4, #303638)); font-weight: 600; }
.feed-table th:first-child { border-start-start-radius: 8px; }
.feed-table th:last-child { border-start-end-radius: 8px; }
.feed-table :is(th, td):first-child { white-space: nowrap; }
.feed-table .output-cell { text-align: end; font-variant-numeric: tabular-nums; }
.feed-table td.output-cell { font-weight: 600; }
.output-empty { color: var(--muted); font-weight: 400; }
.feed-table time { color: var(--muted); font-variant-numeric: tabular-nums; }
.feed-entry { display: grid; grid-template-columns: 24px minmax(0, 1fr); gap: 9px; }
.event-mark { display: grid; place-items: center; width: 24px; height: 24px; border-radius: 7px; background: light-dark(#f1f1ee, #303638); color: light-dark(#5a605d, #b9c2c2); }
.event-mark .icon { width: 15px; height: 15px; }
[data-kind='cycle_completed'] .event-mark { background: transparent; }
[data-kind='cycle_completed'] .event-mark::before { content: ''; width: 6px; height: 6px; border-radius: 50%; background: #a0a5a2; }
[data-kind='state_changed'][data-state='RUN'] .event-mark { color: light-dark(#27658b, #a7cefa); background: var(--run); }
[data-kind='state_changed'][data-state='STOP'] .event-mark { color: var(--accent); background: var(--accent-tint); }
[data-kind='analysis_result'] .event-mark, [data-kind='analysis_started'] .event-mark { color: light-dark(#475f97, #a7cefa); background: light-dark(#edf2fa, #263d50); }
.event-heading { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 10px; }
.event-name { font-weight: 600; overflow-wrap: anywhere; }
[data-kind='cycle_completed'] .event-name { font-weight: 400; }
.event-stop { display: inline-flex; align-items: center; gap: 2px; padding: 0 5px; border: 0; border-radius: 4px; background: light-dark(#f4f3f1, #303638); color: var(--ink); font: inherit; font-size: var(--text-label); line-height: 22px; }
.event-stop:hover, .event-stop:focus-visible { background: var(--accent-tint); color: var(--accent); }
.event-stop .icon { width: 12px; height: 12px; }
.event-context { display: block; color: var(--muted); font-size: var(--text-label); line-height: 1.6; }
.event-text { margin: 3px 0; max-width: 78ch; line-height: 1.5; overflow-wrap: anywhere; }
.feed-empty { margin: 8px 6px; color: var(--muted); }
@container telemetry (max-width: 590px) {
  .feed-time-column { width: 5.3rem; }
  .feed-output-column { width: 4.7rem; }
  .feed-table :is(th, td) { padding-inline: 5px; }
  .feed-entry { gap: 5px; }
}
@container telemetry (max-width: 475px) {
  .feed-panel { padding-inline: 14px; }
  .feed-filters { display: grid; width: 100%; grid-template-columns: auto auto; }
  .feed-filters button { padding-inline: 8px; }
  .feed-table :is(th, td) { padding-inline: 4px; }
}
@media (forced-colors: active) {
  .feed-filters button[aria-pressed='true'] { outline: 2px solid Highlight; }
}
@media (prefers-reduced-motion: no-preference) {
  .filter-indicator {
    transition-property: transform, width, height;
    transition-duration: var(--motion-panel);
    transition-timing-function: var(--motion-ease);
  }
  .feed-filters button {
    transition-property: color;
    transition-duration: var(--motion-fast);
    transition-timing-function: var(--motion-ease);
  }
}
</style>
