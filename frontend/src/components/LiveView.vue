<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { stateLabels, type MachineState, type RunEvent, type RunSnapshot, type ShiftSummary } from '../api'
import { minutes, number, percent, time } from '../format'
import UiIcon from './UiIcon.vue'

const props = defineProps<{ run: RunSnapshot | null; events: RunEvent[]; error: boolean; shift: ShiftSummary | null; loading?: boolean }>()
const command = 'docker compose --profile demo run --rm replay'
const commandText = ref<HTMLElement | null>(null)
const copyFeedback = ref('')
const filters = { all: 'Все', states: 'Состояния', output: 'Выпуск' } as const
const activeFilter = ref<keyof typeof filters>('all')
const pageSize = 12
// Anchor older pages to an event so a new cycle does not move the row being read.
const lastVisibleSeq = ref<number | null>(null)

watch(() => props.run?.run_id, () => {
  lastVisibleSeq.value = null
  copyFeedback.value = ''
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

async function copyCommand() {
  try {
    await navigator.clipboard.writeText(command)
    copyFeedback.value = 'Команда скопирована.'
  } catch {
    const selection = window.getSelection()
    if (selection && commandText.value) {
      commandText.value.focus()
      selection.selectAllChildren(commandText.value)
      copyFeedback.value = 'Команда выделена. Скопируйте её через меню браузера.'
    } else {
      copyFeedback.value = 'Выделите и скопируйте команду вручную.'
    }
  }
}

function eventTitle(event: RunEvent) {
  if (event.type === 'state_changed') return event.state ? stateLabels[event.state] : 'Смена состояния'
  if (event.type === 'shift_finished') return 'Смена завершена'
  return event.cycle_no === undefined ? 'Цикл завершён' : 'Цикл ' + number(event.cycle_no)
}
</script>

<template>
  <div class="telemetry">
    <div v-if="error" class="connection-warning" role="status">
      <UiIcon name="info" /> <span>Связь с API прервана. {{ run ? 'Показываем последние полученные данные.' : 'Ожидаем подключения.' }}</span>
    </div>

    <section v-if="run" class="run-board" aria-labelledby="run-heading">
      <header class="board-header">
        <h2 id="run-heading">Ход смены {{ run.shift_id }}</h2>
        <span class="live-status" :class="run.finished ? 'finished' : run.state">
          <UiIcon v-if="run.finished" name="check" /><i v-else aria-hidden="true"></i>
          {{ run.finished ? 'Прогон завершён' : run.state ? stateLabels[run.state] : 'До начала' }}
        </span>
      </header>

      <dl class="run-metrics">
        <div><dt>Последнее событие</dt><dd class="event-clock">{{ run.occurred_at ? time(run.occurred_at, true) : '—' }}</dd></div>
        <div><dt>Циклы</dt><dd>{{ number(run.cycles) }}</dd></div>
        <div><dt>Изготовлено</dt><dd>{{ number(run.produced) }} <small>шт.</small></dd></div>
        <div><dt>Учтённый простой</dt><dd>{{ minutes(run.downtime_seconds) }} <small>мин</small></dd></div>
      </dl>

      <div v-if="progress && runShift" class="shift-progress">
        <div class="progress-track" role="progressbar" aria-label="Прошло времени смены" aria-valuemin="0"
          aria-valuemax="100" :aria-valuenow="Math.round(100 * progress.value)" :aria-valuetext="percent(progress.value)">
          <span v-if="!progress.segments.length" class="pending-states" :style="{ width: (100 * progress.value) + '%' }"></span>
          <span v-for="segment in progress.segments" :key="segment.key" :class="segment.state" :style="{ width: segment.width + '%' }"></span>
        </div>
        <div class="progress-caption"><time :datetime="runShift.start">{{ time(runShift.start) }}</time>
          <span>Прошло {{ percent(progress.value) }} смены</span><time :datetime="runShift.end">{{ time(runShift.end) }}</time>
        </div>
        <ul v-if="progress.segments.length" class="track-key" aria-label="Обозначения на шкале">
          <li v-for="(label, state) in stateLabels" :key="state"><i :class="state" aria-hidden="true"></i>{{ label }}</li>
        </ul>
      </div>
      <div v-if="run.finished && runShift" class="final-counts">
        <span>По сводке ОТК</span><span>Годные <strong>{{ number(runShift.good) }} шт.</strong></span>
        <span>Брак <strong>{{ number(runShift.rejected) }} шт.</strong></span><span>OEE <strong>{{ percent(runShift.oee) }}</strong></span>
      </div>
    </section>
    <section v-else-if="loading && !error" class="waiting-board" aria-busy="true" role="status">
      <UiIcon name="live" /><h2>Получаем состояние станка…</h2>
    </section>
    <section v-else class="waiting-board" aria-labelledby="waiting-heading">
      <UiIcon name="live" />
      <div><h2 id="waiting-heading">{{ error ? 'Подключаемся к стенду' : 'Ожидаем события эмулятора' }}</h2>
        <p>{{ error ? 'Лента откроется при восстановлении связи.' : 'После запуска здесь появятся состояние станка, выпуск и время первого события.' }}</p></div>
    </section>

    <div v-if="run || !loading || error" class="feed-layout" :class="{ 'without-run': !run }">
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
            <td><span v-if="event.state" class="event-symbol" :class="event.state" aria-hidden="true"></span>{{ eventTitle(event) }}</td>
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

      <section class="replay-command" aria-labelledby="command-heading">
        <h2 id="command-heading">Запуск эмулятора</h2>
        <p>Выполните команду в терминале из папки проекта.</p>
        <code ref="commandText" tabindex="-1">{{ command }}</code>
        <button class="copy-command" type="button" @click="copyCommand">Скопировать команду</button>
        <p v-if="copyFeedback" role="status" class="copy-feedback">{{ copyFeedback }}</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.telemetry { display: grid; min-width: 0; gap: 18px; --live-ink: #1a3938; --live-muted: #52635e; --live-line: #dce1dc; }
.telemetry h2 { margin: 0; font-size: 1.125rem; letter-spacing: -.02em; line-height: 1.3; }
.run-board, .waiting-board { background: #143c39; color: #f5faf5; padding: 24px; border-radius: 10px; }
.board-header, .feed-header, .feed-footer, .progress-caption, .connection-warning { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.live-status { display: inline-flex; align-items: center; gap: 7px; color: #b9ebe0; font-size: .82rem; font-weight: 650; }
.live-status i, .event-symbol { display: inline-block; width: 8px; height: 8px; border-radius: 2px; background: currentColor; }
.live-status.STOP { color: #ffc88d; }
.live-status.BREAK { color: #d1dcd8; }
.live-status .icon { color: inherit; width: 1rem; height: 1rem; }
.run-metrics { display: grid; grid-template-columns: 1.15fr .85fr 1fr 1fr; margin: 20px 0; }
.run-metrics > div { padding-inline: 18px; border-inline-start: 1px solid #3c5d55; }
.run-metrics > div:first-child { padding-inline-start: 0; border: 0; }
.run-metrics dt, .progress-caption { font-size: .8125rem; color: #c0d4cb; }
.run-metrics dd { margin: 5px 0 0; font-size: 2rem; font-weight: 650; letter-spacing: -.032em; line-height: 1.1; color: #f7fbf5; white-space: nowrap; }
.run-metrics small { font-size: .875rem; color: #c0d4cb; font-weight: 500; letter-spacing: 0; }
.run-metrics .event-clock { color: #ffe0af; }
.progress-track { display: flex; height: 9px; overflow: hidden; background: #365652; border-radius: 3px; }
.progress-track span { flex: none; }
.progress-track .RUN, .track-key .RUN { background: #70c9a8; }
.progress-track .STOP, .track-key .STOP { background: #f6ae61; }
.progress-track .BREAK, .track-key .BREAK, .progress-track .pending-states { background: #a6bbc0; }
.progress-caption { margin-top: 5px; }
.track-key { display: flex; flex-wrap: wrap; gap: 5px 16px; padding: 0; margin: 9px 0 0; list-style: none; color: #c0d4cb; font-size: .75rem; }
.track-key li { display: inline-flex; align-items: center; gap: 5px; }
.track-key i { width: 8px; height: 8px; border-radius: 2px; }
.final-counts { display: flex; flex-wrap: wrap; gap: 6px 20px; margin-top: 15px; padding-top: 12px; border-top: 1px solid #3c5d55; color: #c0d4cb; font-size: .8125rem; }
.final-counts strong { color: #f5faf5; }
.feed-layout { display: grid; grid-template-columns: minmax(0, 2.5fr) minmax(240px, 1fr); align-items: start; gap: 18px; }
.feed-layout.without-run { grid-template-columns: minmax(0, 1fr); }
.feed-panel, .replay-command { min-width: 0; background: #fff; border: 1px solid var(--live-line); border-radius: 10px; color: var(--live-ink); }
.feed-header { flex-wrap: wrap; padding: 18px 20px; }
.feed-filters, .page-controls { display: inline-flex; align-items: center; gap: 4px; }
.feed-filters { padding: 3px; background: #f1f3ef; border-radius: 7px; }
.feed-filters button, .page-controls button, .copy-command { min-height: 34px; border: 1px solid transparent; border-radius: 5px; font: inherit; font-size: .8125rem; font-weight: 600; }
.feed-filters button { padding: 4px 10px; color: #52605b; background: transparent; }
.feed-filters button:hover, .page-controls button:hover:not(:disabled), .copy-command:hover { background: #e3ebe6; }
.feed-filters button[aria-pressed='true'] { color: #fff; background: #205b50; }
.feed-table { width: 100%; border-collapse: collapse; table-layout: auto; font-size: .875rem; }
.feed-table th, .feed-table td { text-align: left; padding: 8px 12px; border-block-start: 1px solid var(--live-line); }
.feed-table th { background: #f6f7f3; color: var(--live-muted); font-size: .75rem; font-weight: 650; }
.feed-table td:first-child, .feed-table th:first-child { padding-inline-start: 20px; white-space: nowrap; }
.feed-table td:last-child, .feed-table th:last-child { padding-inline-end: 20px; text-align: right; }
.feed-table time { color: var(--live-muted); }
.event-symbol { margin-inline-end: 7px; background: #6c8580; }
.event-symbol.RUN { background: #267967; }
.event-symbol.STOP { background: #b36517; }
.feed-footer { flex-wrap: wrap; border-top: 1px solid var(--live-line); padding: 10px 20px; color: var(--live-muted); font-size: .8125rem; }
.page-controls button, .copy-command { padding: 4px 10px; color: #21584e; background: #fff; border-color: #b8c9bf; }
.page-controls button:disabled { opacity: .5; }
.feed-empty, .replay-command p { color: var(--live-muted); }
.feed-empty { padding: 14px 20px 20px; }
.replay-command { padding: 18px 20px; }
.replay-command h2 { font-size: 1rem; }
.replay-command p { margin-top: 6px; font-size: .875rem; }
.replay-command code { display: block; margin: 12px 0; padding: 12px; color: #22473d; background: #eef2eb; font: .8125rem/1.6 ui-monospace, Consolas, monospace; border-radius: 5px; overflow-wrap: anywhere; user-select: all; }
.copy-feedback { color: #285d51; }
.waiting-board { display: flex; align-items: center; gap: 16px; }
.waiting-board > .icon { flex: none; width: 2rem; height: 2rem; color: #93cfb6; }
.waiting-board p { margin-top: 4px; color: #d1e2da; }
.connection-warning { justify-content: flex-start; background: #fff1dc; border: 1px solid #e6cda9; border-radius: 8px; padding: 10px 14px; color: #684118; font-size: .875rem; }

@media (max-width: 980px) {
  .feed-layout { grid-template-columns: minmax(0, 1.8fr) minmax(210px, 1fr); gap: 12px; }
  .run-metrics > div { padding-inline: 12px; }
}
@media (max-width: 760px) {
  .feed-layout { grid-template-columns: minmax(0, 1fr); }
  .run-metrics dd { font-size: 1.6rem; }
  .run-board, .waiting-board { padding: 18px; }
}
@media (max-width: 540px) {
  .telemetry { gap: 12px; }
  .board-header { flex-wrap: wrap; }
  .run-metrics { grid-template-columns: 1fr 1fr; row-gap: 18px; }
  .run-metrics > div:nth-child(odd) { border: 0; padding-inline-start: 0; }
  .feed-header, .replay-command { padding: 14px; }
  .feed-table th, .feed-table td { padding: 8px 5px; }
  .feed-table td:first-child, .feed-table th:first-child, .feed-footer { padding-inline-start: 14px; }
  .feed-table td:last-child, .feed-table th:last-child, .feed-footer { padding-inline-end: 14px; }
}
</style>
