<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { stateLabels, type MachineState, type RunEvent, type RunSnapshot, type ShiftSummary } from '../api'
import { minutes, number, percent, time } from '../format'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
  run: RunSnapshot | null
  events: RunEvent[]
  error: boolean
  shift: ShiftSummary | null
  loading?: boolean
  starting: boolean
  startError: string
}>()
const emit = defineEmits<{ start: [] }>()
const replayActive = computed(() => Boolean(props.run?.web_managed && !props.run.finished))
const startLabel = computed(() => {
  if (props.starting) return 'Запускаем…'
  if (replayActive.value) return 'Эмулятор работает'
  return props.run?.finished ? 'Запустить ещё раз' : 'Запустить эмулятор'
})
const filters = { all: 'Все', states: 'Состояния', output: 'Выпуск' } as const
const activeFilter = ref<keyof typeof filters>('all')
const pageSize = 8
// Anchor older pages to an event so a new cycle does not move the row being read.
const lastVisibleSeq = ref<number | null>(null)

watch(() => props.run?.run_id, () => {
  lastVisibleSeq.value = null
})
watch(activeFilter, () => { lastVisibleSeq.value = null })

const matchingEvents = computed(() => {
  if (activeFilter.value === 'all') return props.events
  return props.events.filter(event => (event.type === 'cycle_completed') === (activeFilter.value === 'output'))
})
const pageEnd = computed(() => {
  const anchor = lastVisibleSeq.value
  if (anchor === null) return matchingEvents.value.length
  const nextIndex = matchingEvents.value.findIndex(event => event.seq > anchor)
  return nextIndex < 0 ? matchingEvents.value.length : nextIndex
})
const pageStart = computed(() => Math.max(0, pageEnd.value - pageSize))
const rows = computed(() => matchingEvents.value.slice(pageStart.value, pageEnd.value).reverse())

function turnPage(direction: -1 | 1) {
  const end = direction === -1 ? pageStart.value : Math.min(pageEnd.value + pageSize, matchingEvents.value.length)
  lastVisibleSeq.value = end === matchingEvents.value.length ? null : matchingEvents.value[end - 1]?.seq ?? null
}

const runShift = computed(() => {
  const { run, shift } = props
  return run && shift && shift.machine_id === run.machine_id && shift.shift_id === run.shift_id ? shift : null
})
const progress = computed(() => {
  if (!runShift.value || !props.run?.occurred_at) return null
  const start = Date.parse(runShift.value.start)
  const end = Date.parse(runShift.value.end)
  const received = Date.parse(props.run.occurred_at)
  if (!(end > start) || !Number.isFinite(received)) return null
  const through = Math.max(start, Math.min(end, received))
  const states = props.events.filter(event => event.type === 'state_changed' && event.state)
  const segments = states.map((event, index) => {
    const from = Math.max(start, Date.parse(event.occurred_at))
    const until = index + 1 < states.length ? Math.min(through, Date.parse(states[index + 1].occurred_at)) : through
    return { key: event.seq, state: event.state as MachineState, width: 100 * Math.max(0, until - from) / (end - start) }
  })
  return { value: (through - start) / (end - start), segments }
})

function eventTitle(event: RunEvent) {
  if (event.type === 'state_changed') return event.state ? stateLabels[event.state] : 'Смена состояния'
  if (event.type === 'shift_finished') return 'Смена завершена'
  return event.cycle_no === undefined ? 'Цикл завершён' : 'Цикл ' + number(event.cycle_no)
}
</script>

<template>
  <div class="telemetry">
    <div v-if="error" class="connection-warning" role="status">
      <UiIcon name="info" /> <span>Связь со стендом прервана. {{ run ? 'Показываем последние полученные данные.' : 'Ожидаем подключения.' }}</span>
    </div>

    <section :class="run ? 'run-board' : 'waiting-board'" aria-labelledby="run-heading">
      <header class="board-header">
        <div class="board-title">
          <h2 id="run-heading">{{ run ? 'Ход смены ' + run.shift_id : 'Эмулятор станка' }}</h2>
          <span v-if="run" class="live-status" :class="run.finished ? 'finished' : run.state">
            <UiIcon v-if="run.finished" name="check" /><i v-else aria-hidden="true"></i>
            {{ run.finished ? 'Прогон завершён' : run.state ? stateLabels[run.state] : 'До первого события' }}
          </span>
        </div>
        <button type="button" class="button" :class="replayActive ? 'secondary' : 'primary'"
          :disabled="loading || error || starting || replayActive" @click="emit('start')">
          <UiIcon v-if="replayActive" name="live" />
          <svg v-else class="icon" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 4.8a.8.8 0 0 1 1.2-.69l11.4 7.2a.8.8 0 0 1 0 1.38l-11.4 7.2A.8.8 0 0 1 8 19.2z"/></svg>
          {{ startLabel }}
        </button>
      </header>
      <p v-if="startError" class="start-error text-error" role="alert">{{ startError }}</p>

      <dl v-if="run" class="run-metrics">
        <div><dt>Последнее событие</dt><dd class="event-clock">{{ run.occurred_at ? time(run.occurred_at, true) : '—' }}</dd></div>
        <div><dt>Циклы</dt><dd>{{ number(run.cycles) }}</dd></div>
        <div><dt>Изготовлено</dt><dd>{{ number(run.produced) }} <small>шт.</small></dd></div>
        <div><dt>Учтённый простой</dt><dd>{{ minutes(run.downtime_seconds) }} <small>мин</small></dd></div>
      </dl>

      <div v-if="run && runShift && (progress || run.finished)" class="board-bottom">
        <div v-if="progress" class="shift-progress">
          <div class="progress-meta">
            <span>Прошло {{ percent(progress.value) }} смены</span>
            <ul v-if="progress.segments.length" class="track-key" aria-label="Обозначения на шкале">
              <li v-for="(label, state) in stateLabels" :key="state"><i :class="state" aria-hidden="true"></i>{{ label }}</li>
            </ul>
          </div>
          <div class="progress-track" role="progressbar" aria-label="Прошло времени смены" aria-valuemin="0"
            aria-valuemax="100" :aria-valuenow="Math.round(100 * progress.value)" :aria-valuetext="percent(progress.value)">
            <span v-if="!progress.segments.length" class="pending-states" :style="{ width: (100 * progress.value) + '%' }"></span>
            <span v-for="segment in progress.segments" :key="segment.key" :class="segment.state" :style="{ width: segment.width + '%' }"></span>
          </div>
          <div class="progress-caption"><time :datetime="runShift.start">{{ time(runShift.start) }}</time>
            <time :datetime="runShift.end">{{ time(runShift.end) }}</time>
          </div>
        </div>
        <div v-if="run.finished" class="final-counts">
          <span>По сводке ОТК</span>
          <ul><li>Годные <strong>{{ number(runShift.good) }} шт.</strong></li>
            <li>Брак <strong>{{ number(runShift.rejected) }} шт.</strong></li><li>OEE <strong>{{ percent(runShift.oee) }}</strong></li>
          </ul>
        </div>
      </div>
      <p v-if="!run" class="waiting-message" role="status">
        {{ loading && !error ? 'Получаем состояние станка…' : error ? 'Лента откроется при восстановлении связи.' : 'Эмулятор воспроизводит смену S01 в ускоренном времени. В ленте будут видны выпуск, остановки и перерыв.' }}
      </p>
      <div v-if="!run && shift" class="waiting-period">
        <span>Период смены</span>
        <div class="period-bounds">
          <time :datetime="shift.start">{{ time(shift.start) }}</time>
          <span class="period-ruler" aria-hidden="true"></span>
          <time :datetime="shift.end">{{ time(shift.end) }}</time>
        </div>
      </div>
    </section>

    <section v-if="run" class="feed-panel" aria-labelledby="event-heading">
      <header class="feed-header">
        <h2 id="event-heading">Лента событий</h2>
        <div class="feed-filters" role="group" aria-label="Тип событий">
          <button v-for="(label, key) in filters" :key="key" type="button" :aria-pressed="activeFilter === key"
            @click="activeFilter = key">{{ label }}</button>
        </div>
      </header>
      <table v-if="rows.length" class="feed-table">
        <thead><tr><th scope="col">Время</th><th scope="col">Событие</th><th scope="col">Выпуск, шт.</th></tr></thead>
        <tbody><tr v-for="event in rows" :key="event.seq">
          <td><time :datetime="event.occurred_at">{{ time(event.occurred_at, true) }}</time></td>
          <td><span :class="['event-name', event.state]"><i v-if="event.state" aria-hidden="true"></i>{{ eventTitle(event) }}</span></td>
          <td>{{ event.type === 'cycle_completed' && event.produced !== undefined ? '+' + number(event.produced) : '—' }}</td>
        </tr></tbody>
      </table>
      <p v-else class="feed-empty">{{ events.length ? 'Событий этого типа пока нет.' : 'Первое событие ещё не поступило.' }}</p>
      <footer v-if="rows.length" class="feed-footer">
        <span>{{ number(pageStart + 1) }}–{{ number(pageEnd) }} из {{ number(matchingEvents.length) }}</span>
        <div v-if="matchingEvents.length > pageSize" class="page-controls">
          <button type="button" :disabled="!pageStart" @click="turnPage(-1)">Раньше</button>
          <button type="button" :disabled="pageEnd === matchingEvents.length" @click="turnPage(1)">Позже</button>
        </div>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.telemetry {
  display: grid;
  gap: var(--panel-gap);
  min-width: 0;
  container: telemetry / inline-size;
}

.telemetry h2 { font-size: var(--text-section); font-weight: 620; line-height: 1.25; letter-spacing: -.02em; }
.run-board, .waiting-board, .feed-panel {
  min-width: 0; border: 1px solid var(--line); border-radius: 16px; background: #fff; color: var(--ink);
}
.run-board, .waiting-board { padding: var(--panel-pad-y) var(--panel-pad-x); }
.board-header, .feed-header, .feed-footer, .connection-warning, .progress-caption {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
}
.board-header { flex-wrap: wrap; }
.board-title { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 14px; }
.start-error { margin-top: 10px; line-height: 1.5; }
.live-status {
  display: inline-flex; align-items: center; gap: 7px; padding: 5px 10px;
  color: var(--ink); background: #f3f3ef; border-radius: 20px;
  font-size: var(--text-label); font-weight: 600; line-height: 1.4;
}
.live-status i, .track-key i, .event-name i { display: inline-block; flex: none; width: 12px; height: 12px; border-radius: 3px; }
.live-status i { background: #b7b9b6; }
.live-status.RUN i, .progress-track .RUN, .track-key .RUN, .event-name.RUN i { background: var(--run); }
.live-status.STOP i, .progress-track .STOP, .track-key .STOP, .event-name.STOP i { background: var(--stop); }
.live-status.BREAK i, .progress-track .BREAK, .track-key .BREAK, .event-name.BREAK i {
  background: var(--break-pattern); box-shadow: inset 0 0 0 1px var(--break-edge);
}
.live-status.STOP { color: var(--accent); background: var(--accent-tint); }
.live-status .icon { width: .9rem; height: .9rem; }

.run-metrics { display: grid; grid-template-columns: 1.26fr .85fr 1fr 1fr; margin: 16px 0 0; }
.run-metrics > div { min-width: 0; padding-inline: 18px; border-inline-start: 1px solid var(--line); }
.run-metrics > div:first-child { border-inline-start: 0; padding-inline-start: 0; }
.run-metrics > div:last-child { padding-inline-end: 0; }
.run-metrics dt, .waiting-period > span { color: var(--muted); font-size: var(--text-label); }
.run-metrics dd { margin-top: 6px; white-space: nowrap; font-size: clamp(1.875rem, 3.8cqi, 2.75rem); line-height: 1.1; font-weight: 550; letter-spacing: -.03em; }
.run-metrics small { color: var(--muted); font-size: var(--text-body); font-weight: 450; letter-spacing: 0; }

.board-bottom { display: flex; flex-wrap: wrap; align-items: center; gap: 12px 24px; margin-top: 16px; padding-top: 11px; border-top: 1px solid var(--line); }
.shift-progress { flex: 1 1 290px; min-width: 0; }
.progress-meta { display: flex; align-items: center; flex-wrap: wrap; justify-content: space-between; gap: 5px 12px; font-size: var(--text-body); }
.progress-track { display: flex; height: 8px; margin-top: 6px; overflow: hidden; border-radius: 3px; background: #eeefeb; }
.progress-track span { flex: none; }
.progress-track .pending-states { background: radial-gradient(circle, #929590 1px, transparent 1.5px) 0 0 / 5px 5px #f5f5f2; }
.progress-caption { margin-top: 5px; color: var(--muted); font-size: var(--text-label); }
.track-key { display: flex; flex-wrap: wrap; gap: 4px 12px; margin: 0; padding: 0; list-style: none; color: var(--muted); font-size: var(--text-label); }
.track-key li, .event-name { display: inline-flex; align-items: center; gap: 7px; }
.final-counts { color: var(--muted); font-size: var(--text-body); }
.final-counts > span { font-size: var(--text-label); }
.final-counts ul { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-top: 4px; padding: 0; list-style: none; }
.final-counts strong { color: var(--ink); font-weight: 620; }

.waiting-message { max-width: 68ch; margin-top: 8px; color: var(--muted); font-size: var(--text-body); line-height: 1.5; }
.waiting-period { margin-top: 14px; padding-top: 10px; border-top: 1px solid var(--line); }
.period-bounds { display: flex; align-items: center; gap: 13px; margin-top: 6px; }
.period-bounds time { font-size: 1.5rem; line-height: 1.25; letter-spacing: -.025em; }
.period-ruler { height: 8px; flex: 1; border-bottom: 1px solid #c7c7c0; background: repeating-linear-gradient(to right, #c7c7c0 0 1px, transparent 1px 12.5%); }

.feed-header { flex-wrap: wrap; padding: var(--panel-pad-y) var(--panel-pad-x); }
.feed-filters, .page-controls { display: inline-flex; align-items: center; }
.feed-filters { padding: 3px; border-radius: 10px; background: #f2f1ee; gap: 2px; }
.feed-filters button, .page-controls button {
  min-height: 36px; padding: 6px 12px; border-radius: 7px; border: 1px solid transparent;
  font: inherit; font-size: var(--text-body); font-weight: 600; line-height: 1.3;
}
.feed-filters button { background: transparent; color: var(--muted, #686660); }
.feed-filters button:hover { background: #e6e4df; color: var(--ink); }
.feed-filters button[aria-pressed='true'] { color: var(--accent); background: #fff; border-color: #e1dbd7; }
.feed-table { width: 100%; border-collapse: collapse; font-size: var(--text-body); }
.feed-table th, .feed-table td { padding: 6px 12px; text-align: left; }
.feed-table tr { border-block-start: 1px solid var(--line, #e5e3de); }
.feed-table th { color: var(--muted); background: #f7f6f3; font-size: var(--text-label); font-weight: 550; }
.feed-table :is(th, td):first-child { padding-inline-start: var(--panel-pad-x); white-space: nowrap; }
.feed-table :is(th, td):last-child { padding-inline-end: var(--panel-pad-x); text-align: right; }
.feed-table time { color: var(--muted); font-size: var(--text-label); }
.event-name.STOP { color: #ad281f; }
.feed-footer { flex-wrap: wrap; border-top: 1px solid var(--line); padding: 10px var(--panel-pad-x); color: var(--muted); font-size: var(--text-label); }
.page-controls { gap: 6px; }
.page-controls button { border-color: var(--line); background: white; color: var(--ink); }
.page-controls button:hover:not(:disabled) { background: #f2f1ee; }
.page-controls button:disabled { opacity: .5; }
.feed-empty { padding: 15px 22px 22px; color: var(--muted); }

.connection-warning { grid-column: 1 / -1; justify-content: flex-start; padding: 12px 16px; color: #863126; background: #fff3ed; border: 1px solid #eaccc0; border-radius: 12px; font-size: var(--text-body); }

@media (min-width: 1100px) and (min-height: 830px) {
  .run-metrics { margin-block-start: 24px; }
  .board-bottom, .waiting-period { margin-block-start: 20px; padding-block-start: 16px; }
  .feed-table th, .feed-table td { padding-block: 10px; }
}

@container telemetry (max-width: 760px) {
  .run-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 13px 0; }
  .run-metrics > div:nth-child(odd) { padding-inline-start: 0; border-inline-start: 0; }
}
@container telemetry (max-width: 475px) {
  .run-board, .waiting-board { padding: 15px; }
  .run-metrics { margin: 14px 0 0; }
  .run-metrics > div { padding-inline: 10px; }
  .run-metrics dt { line-height: 1.35; }
  .run-metrics dd { font-size: 1.6rem; }
  .feed-header, .feed-empty { padding: 16px 14px; }
  .feed-filters button { padding-inline: 8px; }
  .feed-table th, .feed-table td { padding: 8px 4px; }
  .feed-table :is(th, td):first-child { padding-inline-start: 12px; }
  .feed-table :is(th, td):last-child { padding-inline-end: 12px; }
  .feed-footer { padding-inline: 12px; }
}
@media (forced-colors: active) {
  .progress-track, .live-status, .period-ruler { border: 1px solid CanvasText; }
  .feed-filters button[aria-pressed='true'] { outline: 2px solid Highlight; }
}
</style>
