<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { categoryLabels, overviewUrl, stateLabels, type MachineState, type RunDiagnostic, type RunEvent, type RunSnapshot, type ShiftChoice, type ShiftSummary } from '../api'
import { displayExplanation, minutes, number, percent, time } from '../format'
import { readFastMotion } from '../motion'
import { getRunProgress } from '../runProgress'
import JournalPanel from './JournalPanel.vue'
import ShiftOverview from './ShiftOverview.vue'
import ShiftTimeline from './ShiftTimeline.vue'
import type { StopSummary } from './StopDetailPanel.vue'
import type { StopJournalRow } from './StopJournal.vue'
import StopReviewSection from './StopReviewSection.vue'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
  run: RunSnapshot | null
  events: RunEvent[]
  diagnostics: RunDiagnostic[]
  error: boolean
  shift: ShiftSummary | null
  choice: ShiftChoice
  starting: boolean
  startError: string
}>()
const emit = defineEmits<{ start: [] }>()
const replayActive = computed(() => Boolean(props.run?.web_managed && !props.run.finished))
const startLabel = computed(() => {
  if (props.starting) return 'Запускаем…'
  if (replayActive.value) return 'Эмулятор работает'
  if (!props.run && props.choice.shift_id !== 'S01') return 'Запустить ' + props.choice.shift_id
  return props.run?.finished ? 'Запустить ещё раз' : 'Запустить эмулятор'
})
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
const chosenStop = ref<string | null>(null)
watch(() => props.run?.run_id, () => { chosenStop.value = null })

interface SeenStop { id: string; start: string; end?: string }

// Only observed state transitions can open or close a stop in this run.
const stops = computed(() => {
  const result: SeenStop[] = []
  for (const event of props.events) {
    if (event.type !== 'state_changed' && event.type !== 'shift_finished') continue
    const previous = result[result.length - 1]
    if (previous && !previous.end) previous.end = event.occurred_at
    if (event.state === 'STOP' && event.record_id) result.push({ id: event.record_id, start: event.occurred_at })
  }
  return result
})
const hasDiagnostics = computed(() => Boolean(props.run?.as_of || props.diagnostics.length))

async function selectStop(id: string) {
  chosenStop.value = id
  await nextTick()
  const heading = document.getElementById('incident-heading')
  heading?.focus({ preventScroll: true })
  heading?.scrollIntoView({ block: 'nearest' })
}

function diagnosticTitle(entry: RunDiagnostic) {
  if (entry.type === 'machine_message') return 'Сообщение станка'
  if (entry.type === 'master_note') return 'Заметка мастера'
  if (entry.type === 'analysis_started') return 'Записи переданы на разбор'
  const suggestion = entry.suggestion
  if (!suggestion || suggestion.status === 'error') return 'Анализ недоступен'
  if (suggestion.needs_clarification) return 'Нужно уточнение'
  return suggestion.category ? 'Вероятная причина — ' + categoryLabels[suggestion.category].toLowerCase() : 'Причина не определена'
}

function analysisSource(entry: RunDiagnostic) {
  const provider = entry.suggestion?.provider
  if (provider === 'local') return 'Локальный классификатор'
  return provider === 'openai' || provider === 'ollama' ? 'Анализ ИИ' : 'Разбор причины'
}

const reviews = computed(() => stops.value.map(stop => {
  const entries = props.diagnostics.filter(entry => entry.stop_id === stop.id)
  const sources = (type: 'machine_message' | 'master_note') => entries.filter(entry => entry.type === type)
    .map(entry => ({ id: entry.id, text: entry.text, at: entry.occurred_at }))
  const messages = sources('machine_message')
  const notes = sources('master_note')
  const result = entries.find(entry => entry.type === 'analysis_result')
  let summary: StopSummary
  if (result) {
    const suggestion = result.suggestion
    if (!suggestion || suggestion.status === 'error') {
      summary = { state: 'error', heading: diagnosticTitle(result), explanation: 'Причину можно выбрать вручную в карточке остановки.' }
    } else {
      const explanation = displayExplanation(suggestion.explanation || result.text, messages.map(item => item.text), notes.map(item => item.text))
      summary = {
        state: suggestion.needs_clarification ? 'clarify' : 'proposed',
        heading: !suggestion.needs_clarification && suggestion.category ? 'Вероятная причина' : diagnosticTitle(result),
        category: suggestion.needs_clarification ? undefined : suggestion.category ?? undefined,
        explanation,
        meta: analysisSource(result) + ' · ' + time(result.occurred_at, true),
      }
      if (suggestion.needs_clarification && !explanation.includes('?')) {
        summary.question = 'Что удерживало станок в простое' + (stop.end ? ' до ' + time(stop.end) : '') + '?'
      }
    }
  } else {
    let heading = 'Остановка зарегистрирована'
    if (entries.some(entry => entry.type === 'analysis_started')) heading = 'Идёт разбор причины'
    else if (!hasDiagnostics.value) heading = 'Разбор для этого прогона не сохранён'
    else if (messages.length && !notes.length) heading = 'Ожидаем заметку мастера'
    else if (notes.length && !messages.length) heading = 'Ожидаем сообщение станка'
    else if (notes.length && messages.length) heading = 'Записи получены'
    summary = { state: 'pending', heading }
  }
  const asOf = stop.end ?? props.run?.as_of ?? props.run?.occurred_at
  const elapsed = asOf ? Math.max(0, (Date.parse(asOf) - Date.parse(stop.start)) / 1000) : undefined
  const row: StopJournalRow = {
    ...stop, durationSeconds: !stop.end && elapsed !== undefined ? Math.floor(elapsed / 60) * 60 : elapsed,
    category: summary.category, state: summary.state, status: summary.heading,
  }
  return { row, summary, messages, notes, hasResult: Boolean(result) }
}))
const journalRows = computed(() => reviews.value.map(review => review.row))
const activeReview = computed(() => reviews.value.find(review => review.row.id === chosenStop.value) ?? reviews.value.at(-1))

interface FeedRow {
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
const diagnosticOrder = { machine_message: 1, master_note: 2, analysis_started: 3, analysis_result: 4 }
const feedIcons = {
  machine_message: 'mark', master_note: 'note', analysis_started: 'spark', analysis_result: 'spark',
  state_changed: 'live', shift_finished: 'check',
} as const
const machineRows = computed<FeedRow[]>(() => props.events.map(event => ({
  key: 'machine-' + event.seq, type: event.type, at: event.occurred_at, timestamp: Date.parse(event.occurred_at),
  rank: 0, seq: event.seq, state: event.state, title: eventTitle(event), produced: event.produced,
  stopId: event.state === 'STOP' ? event.record_id : undefined,
})))
const diagnosticRows = computed<FeedRow[]>(() => props.diagnostics.map((entry, index) => {
  const review = reviews.value.find(item => item.row.id === entry.stop_id)
  const context = review ? 'Остановка в ' + time(review.row.start) : ''
  return {
    key: 'diagnostic-' + entry.id, type: entry.type, at: entry.occurred_at, timestamp: Date.parse(entry.occurred_at),
    rank: diagnosticOrder[entry.type], seq: index, stopId: entry.stop_id, title: diagnosticTitle(entry),
    context: entry.type === 'analysis_result' ? [analysisSource(entry), context].filter(Boolean).join(' · ') : context,
    text: entry.type === 'analysis_result' ? [review?.summary.explanation, review?.summary.question].filter(Boolean).join(' ')
      : entry.type === 'analysis_started' ? undefined : entry.text,
  }
}))
const rows = computed(() => {
  if (activeFilter.value === 'output') return machineRows.value.filter(row => row.type === 'cycle_completed').reverse()
  if (activeFilter.value === 'states') return machineRows.value.filter(row => row.type !== 'cycle_completed').reverse()
  const machine = activeFilter.value === 'incidents' ? machineRows.value.filter(row => row.state === 'STOP') : machineRows.value
  return [...machine, ...diagnosticRows.value].sort((a, b) => b.timestamp - a.timestamp || b.rank - a.rank || b.seq - a.seq)
})

// Fade the result once per filter choice. Incoming telemetry keeps the same scroll container and rows.
watch(activeFilter, () => {
  positionIndicator(true)
  const results = feedResults.value
  if (!results || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
  for (const animation of results.getAnimations()) animation.cancel()
  results.animate({ opacity: [.65, 1] }, readFastMotion())
}, { flush: 'post' })

watch([activeFilter, () => props.run?.run_id, () => rows.value.length], async (
  [filter, runId], [previousFilter, previousRunId],
) => {
  const viewport = feedScroll.value
  if (!viewport) return
  if (filter !== previousFilter || runId !== previousRunId) {
    viewport.scrollTop = 0
    return
  }
  if (viewport.scrollTop <= 0) return

  // Diagnostics can arrive between existing rows. Keep the first visible row fixed.
  const headerBottom = viewport.querySelector('th')?.getBoundingClientRect().bottom ?? 0
  const anchor = Array.from(viewport.querySelectorAll('tbody tr')).find(row => row.getBoundingClientRect().bottom > headerBottom)
  if (!anchor) return
  const offset = () => anchor.getBoundingClientRect().top - viewport.getBoundingClientRect().top
  const previousOffset = offset()
  await nextTick()
  if (anchor.isConnected) viewport.scrollTop += offset() - previousOffset
})

const runShift = computed(() => {
  const { run, shift } = props
  return run && shift && shift.machine_id === run.machine_id && shift.shift_id === run.shift_id ? shift : null
})
const progress = computed(() => getRunProgress(props.run, props.events, runShift.value))

const liveReadings = computed(() => props.run && !props.run.finished ? {
  produced: props.run.produced, availability: progress.value?.availability ?? null,
  performance: progress.value?.performance ?? null,
} : undefined)
const timeline = computed(() => runShift.value && ({
  start: runShift.value.start, end: runShift.value.end,
  intervals: props.run?.finished ? runShift.value.intervals : progress.value?.intervals ?? [],
}))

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

    <section class="surface" :class="run ? 'run-board' : 'waiting-board'" aria-labelledby="run-heading">
      <header class="board-header">
        <div class="board-title">
          <h2 id="run-heading">{{ run ? 'Ход смены ' + run.shift_id : 'Эмулятор станка' }}</h2>
          <span v-if="run" class="live-status"
            :class="run.finished ? 'finished' : run.state">
            <UiIcon v-if="run.finished" name="check" /><i v-else aria-hidden="true"></i>
            {{ run.finished ? 'Прогон завершён' : run.state ? stateLabels[run.state] : 'До первого события' }}
          </span>
        </div>
          <button type="button" class="button" :class="replayActive ? 'secondary' : 'primary'"
            :disabled="error || starting || replayActive" @click="emit('start')">
            <UiIcon v-if="replayActive" name="live" />
            <UiIcon v-else name="play" />
            {{ startLabel }}
          </button>
      </header>
      <p v-if="startError" class="start-error text-error" role="alert">{{ startError }}</p>

      <dl v-if="run" class="run-metrics">
        <div><dt>Последнее событие</dt><dd class="event-clock">{{ run.occurred_at ? time(run.occurred_at, true) : '—' }}</dd></div>
        <div><dt>Циклы</dt><dd>{{ number(run.cycles) }}</dd></div>
        <div><dt>Прошло смены</dt><dd role="progressbar" aria-label="Прошло времени смены"
          aria-valuemin="0" aria-valuemax="100" :aria-valuenow="Math.round((progress?.value ?? 0) * 100)">{{ percent(progress?.value ?? 0) }}</dd></div>
      </dl>
      <p v-if="!run" class="waiting-message" role="status">
        {{ error ? 'Лента откроется при восстановлении связи.' : 'Эмулятор воспроизводит смену ' + choice.shift_id + ' в ускоренном времени. В ленте будут видны выпуск, остановки и перерыв.' }}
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

    <ShiftOverview v-if="runShift" :shift="runShift" :live="liveReadings" replay />
    <ShiftTimeline v-if="timeline" :shift="timeline" :selected="activeReview?.row.id ?? null"
      replay @select="selectStop" />

    <StopReviewSection v-if="run" class="stop-grid--run" journal-heading-id="live-journal-heading" detail-heading-id="incident-heading"
      :rows="journalRows" :selected="activeReview?.row.id" :review="activeReview" empty-journal="Остановок пока нет."
      :empty-messages="hasDiagnostics ? 'Сообщение ещё не поступило.' : 'В этом прогоне нет записи.'"
      :empty-notes="hasDiagnostics ? 'Заметка ещё не поступила.' : 'В этом прогоне нет записи.'" @select="selectStop">
      <template v-if="activeReview?.hasResult" #actions>
        <a class="button secondary" :href="overviewUrl(run, activeReview.row.id)">Открыть в обзоре смены</a>
      </template>
    </StopReviewSection>

    <JournalPanel v-if="run" class="feed-panel" heading-id="event-heading" title="Лента событий"
      :count="rows.length" count-label="Количество событий в ленте">
      <template #controls>
        <div ref="filterGroup" class="feed-filters" role="group" aria-label="Тип событий">
          <span v-show="indicatorStyle" class="filter-indicator" :style="indicatorStyle" aria-hidden="true"></span>
          <button v-for="(label, key) in filters" :key="key" type="button" :aria-pressed="activeFilter === key"
            @click="activeFilter = key">{{ label }}</button>
        </div>
      </template>
      <div ref="feedResults" class="feed-results">
        <p v-if="activeFilter === 'incidents' && !hasDiagnostics" class="archive-notice">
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
                      @click="selectStop(row.stopId)">{{ row.stopId }}<UiIcon name="arrow" /></button>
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
  </div>
</template>

<style scoped>
.telemetry {
  display: grid;
  gap: var(--panel-gap);
  min-width: 0;
  container: telemetry / inline-size;
}

.stop-card a.button { text-decoration: none; }
.run-board, .waiting-board { padding: var(--panel-pad-y) var(--panel-pad-x); }
.board-header, .connection-warning {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
}
.board-header { flex-wrap: wrap; }
.board-title { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 14px; }
.live-status.NO_SIGNAL i { background: #aa94cf; }
.start-error { margin-top: 10px; line-height: 1.5; }
.live-status {
  display: inline-flex; align-items: center; gap: 7px; padding: 5px 10px;
  color: var(--ink); background: #f3f3ef; border-radius: 20px;
  font-size: var(--text-label); font-weight: 600; line-height: 1.4;
}
.live-status i { display: inline-block; flex: none; width: 12px; height: 12px; border-radius: 3px; }
.live-status i { background: #b7b9b6; }
.live-status.RUN i { background: var(--run); }
.live-status.STOP i { background: var(--stop); }
.live-status.BREAK i {
  background: var(--break-pattern); box-shadow: inset 0 0 0 1px var(--break-edge);
}
.live-status.STOP { color: var(--accent); background: var(--accent-tint); }
.live-status .icon { width: .9rem; height: .9rem; }

.run-metrics { display: flex; align-items: baseline; flex-wrap: wrap; gap: 6px 24px; margin-top: 12px; font-size: var(--text-body); }
.run-metrics > div { display: flex; align-items: baseline; gap: 6px; }
.run-metrics dt, .waiting-period > span { color: var(--muted); }
.run-metrics dd { font-weight: 600; font-variant-numeric: tabular-nums; }
.telemetry :deep(.timeline-panel) { margin-bottom: 0; }
.telemetry :deep(.legend) { font-size: var(--text-body); }

.waiting-message { max-width: 68ch; margin-top: 8px; color: var(--muted); font-size: var(--text-body); line-height: 1.5; }
.waiting-period { margin-top: 14px; padding-top: 10px; border-top: 1px solid var(--line); }
.period-bounds { display: flex; align-items: center; gap: 13px; margin-top: 6px; }
.period-bounds time { font-size: 1.5rem; line-height: 1.25; letter-spacing: -.025em; }
.period-ruler { height: 8px; flex: 1; border-bottom: 1px solid #c7c7c0; background: repeating-linear-gradient(to right, #c7c7c0 0 1px, transparent 1px 12.5%); }

.archive-notice { color: var(--muted); margin-bottom: var(--panel-pad-y); }
.feed-filters { position: relative; isolation: isolate; display: inline-flex; flex-wrap: wrap; max-width: 100%; align-items: center; padding: 3px; border-radius: 10px; background: #f2f1ee; gap: 2px; }
.filter-indicator {
  position: absolute; top: 0; left: 0; pointer-events: none;
  border: 1px solid #e1dbd7; border-radius: 7px; background: #fff;
}
.feed-filters button {
  position: relative;
  min-height: 36px; padding: 6px 12px; border-radius: 7px; border: 1px solid transparent;
  font: inherit; font-size: var(--text-body); font-weight: 600; line-height: 1.3;
}
.feed-filters button { background: transparent; color: var(--muted, #686660); }
.feed-filters button:hover,
.feed-filters button[aria-pressed='true'] { color: var(--ink); }
.feed-scroll { height: min(46vh, 27rem); overflow: auto; overflow-anchor: none; scrollbar-gutter: stable; }
.feed-scroll:focus-visible { outline-offset: -3px; }
.feed-table { table-layout: fixed; }
.feed-time-column { width: 7.5rem; }
.feed-output-column { width: 7rem; }
.feed-table :is(th, td) { padding: 8px 12px; }
.feed-table td { vertical-align: top; border-bottom: 1px solid var(--line); line-height: 24px; }
.feed-table th { position: sticky; top: 0; z-index: 1; background: var(--canvas, #f6f6f4); font-weight: 600; }
.feed-table th:first-child { border-start-start-radius: 8px; }
.feed-table th:last-child { border-start-end-radius: 8px; }
.feed-table :is(th, td):first-child { white-space: nowrap; }
.feed-table .output-cell { text-align: end; font-variant-numeric: tabular-nums; }
.feed-table td.output-cell { font-weight: 600; }
.output-empty { color: var(--muted); font-weight: 400; }
.feed-table time { color: var(--muted); font-variant-numeric: tabular-nums; }
.feed-entry { display: grid; grid-template-columns: 24px minmax(0, 1fr); gap: 9px; }
.event-mark { display: grid; place-items: center; width: 24px; height: 24px; border-radius: 7px; background: #f1f1ee; color: #5a605d; }
.event-mark .icon { width: 15px; height: 15px; }
[data-kind='cycle_completed'] .event-mark { background: transparent; }
[data-kind='cycle_completed'] .event-mark::before { content: ''; width: 6px; height: 6px; border-radius: 50%; background: #a0a5a2; }
[data-kind='state_changed'][data-state='RUN'] .event-mark { color: #27658b; background: var(--run); }
[data-kind='state_changed'][data-state='STOP'] .event-mark { color: var(--accent); background: var(--accent-tint); }
[data-kind='analysis_result'] .event-mark, [data-kind='analysis_started'] .event-mark { color: #475f97; background: #edf2fa; }
.event-heading { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 10px; }
.event-name { font-weight: 600; overflow-wrap: anywhere; }
[data-kind='cycle_completed'] .event-name { font-weight: 400; }
.event-stop { display: inline-flex; align-items: center; gap: 2px; padding: 0 5px; border: 0; border-radius: 4px; background: #f4f3f1; color: var(--ink); font: inherit; font-size: var(--text-label); line-height: 22px; }
.event-stop:hover, .event-stop:focus-visible { background: var(--accent-tint); color: var(--accent); }
.event-stop .icon { width: 12px; height: 12px; }
.event-context { display: block; color: var(--muted); font-size: var(--text-label); line-height: 1.6; }
.event-text { margin: 3px 0; max-width: 78ch; line-height: 1.5; overflow-wrap: anywhere; }
.feed-empty { margin: 8px 6px; color: var(--muted); }

.connection-warning { grid-column: 1 / -1; justify-content: flex-start; padding: 12px 16px; color: #863126; background: #fff3ed; border: 1px solid #eaccc0; border-radius: 12px; font-size: var(--text-body); }

@media (min-width: 1100px) and (min-height: 830px) {
  .waiting-period { margin-block-start: 20px; padding-block-start: 16px; }
}

@container telemetry (max-width: 590px) {
  .feed-time-column { width: 5.3rem; }
  .feed-output-column { width: 4.7rem; }
  .feed-table :is(th, td) { padding-inline: 5px; }
  .feed-entry { gap: 5px; }
}
@container telemetry (max-width: 475px) {
  .run-board, .waiting-board { padding: 15px; }
  .feed-panel { padding-inline: 14px; }
  .feed-filters { display: grid; width: 100%; grid-template-columns: auto auto; }
  .feed-filters button { padding-inline: 8px; }
  .feed-table :is(th, td) { padding-inline: 4px; }
}
@media (forced-colors: active) {
  .live-status, .period-ruler { border: 1px solid CanvasText; }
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
