<script setup lang="ts">
import DashboardSkeleton from './DashboardSkeleton.vue'
import { computed, nextTick, ref, watch } from 'vue'
import { api, categoryLabels, overviewUrl, sameShift, stateLabels, type RunDiagnostic, type RunEvent, type RunSnapshot, type ShiftChoice, type ShiftSummary } from '../api'
import { displayExplanation, duration, minutes, number, percent, time } from '../format'
import { getRunProgress } from '../runProgress'
import { liveReport } from '../pdf/live'
import ReportDownload from './ReportDownload.vue'
import RunEventFeed, { type FeedRow } from './RunEventFeed.vue'
import ShiftOverview from './ShiftOverview.vue'
import ShiftTimeline from './ShiftTimeline.vue'
import type { StopSummary } from './StopDetailPanel.vue'
import type { StopJournalRow } from './StopJournal.vue'
import StopReviewSection from './StopReviewSection.vue'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
  loading: boolean
  run: RunSnapshot | null
  events: RunEvent[]
  diagnostics: RunDiagnostic[]
  error: boolean
  shift: ShiftSummary | null
  choice: ShiftChoice
  starting: boolean
  startError: string
}>()
const emit = defineEmits<{ start: []; speedChanged: [] }>()
const replayActive = computed(() => Boolean(props.run?.web_managed && !props.run.finished))
const updatingSpeed = ref(false)
const speedError = ref('')
const speed = computed(() => props.run?.speed_multiplier)
watch(() => [props.run?.run_id, props.choice.shift_id], () => { speedError.value = '' })

async function toggleSpeed() {
  if (!replayActive.value || !props.run) return
  const multiplier = speed.value === 2 ? 1 : 2
  const id = props.run.run_id
  updatingSpeed.value = true
  speedError.value = ''
  try {
    await api.setRunSpeed(id, multiplier)
    emit('speedChanged')
  } catch {
    if (props.run?.run_id === id && replayActive.value) speedError.value = 'Не удалось изменить скорость. Попробуйте ещё раз.'
  } finally {
    updatingSpeed.value = false
  }
}
const startLabel = computed(() => {
  if (props.loading) return 'Загружаем прогон…'
  if (props.starting) return 'Запускаем…'
  if (replayActive.value) return 'Эмулятор работает'
  if (!props.run && props.choice.shift_id !== 'S01') return 'Запустить ' + props.choice.shift_id
  return props.run?.finished ? 'Запустить ещё раз' : 'Запустить эмулятор'
})
const chosenStop = ref<string | null>(null)
watch(() => props.run?.run_id, () => { chosenStop.value = null })

interface SeenStop { id: string; start: string; end?: string }

// Журнал строится по уже полученным событиям replay_events, чтобы будущие остановки не появлялись раньше времени.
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

const diagnosticOrder = { machine_message: 1, master_note: 2, analysis_started: 3, analysis_result: 4 }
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
const runShift = computed(() => {
  const { run, shift } = props
  const context = run ?? props.choice
  return sameShift(shift, context) ? shift : null
})
const progress = computed(() => getRunProgress(props.run, props.events, runShift.value))
const hasProtocol = computed(() => props.events.length > 0 && progress.value !== null)
function buildProtocol() {
  if (!props.run || !runShift.value || !progress.value || !hasProtocol.value) {
    throw new Error('Первое событие ещё не поступило.')
  }
  return liveReport({
    run: props.run, shift: runShift.value, progress: progress.value, stops: journalRows.value,
    diagnostics: diagnosticRows.value, disconnected: props.error,
  })
}

const liveReadings = computed(() => !props.run?.finished ? {
  produced: props.run?.produced ?? 0, availability: progress.value?.availability ?? null,
  performance: progress.value?.performance ?? null,
} : undefined)
const timeline = computed(() => runShift.value && ({
  start: runShift.value.start, end: runShift.value.end,
  intervals: props.run?.finished ? runShift.value.intervals : progress.value?.intervals ?? [],
}))

</script>

<template>
  <div class="telemetry">
    <div v-if="error" class="connection-warning" role="status">
      <UiIcon name="info" /> <span>Связь со стендом прервана. {{ run ? 'Показываем последние полученные данные.' : 'Ожидаем подключения.' }}</span>
    </div>

    <section class="surface run-board" :class="{ 'demo-loading': loading }" :aria-busy="loading" aria-labelledby="run-heading">
      <header class="board-header">
        <div class="board-title">
          <h2 id="run-heading">Ход смены {{ choice.shift_id }}</h2>
          <span v-if="loading" class="live-status loading-hint" role="status">Загрузка…</span>
          <span v-else class="live-status" :class="run?.finished ? 'finished' : run?.state">
            <UiIcon v-if="run?.finished" name="check" /><i v-else aria-hidden="true"></i>
            {{ !run ? (starting ? 'Запуск' : 'До запуска') : run.finished ? 'Прогон завершён' : run.state ? stateLabels[run.state] : 'До первого события' }}
          </span>
        </div>
        <!-- При повторном входе данные уже загружены, и шапка с кнопкой создаются за одно обновление Vue. -->
        <Teleport defer to="#live-report-action">
          <ReportDownload v-if="hasProtocol" :build="buildProtocol" />
        </Teleport>
        <div class="run-controls">
          <button v-if="replayActive" type="button" class="button secondary speed-toggle" aria-label="Двойная скорость"
            :title="speed === 2 ? 'Вернуть обычную скорость' : 'Ускорить демонстрацию вдвое'"
            :aria-pressed="speed === 2" :disabled="loading || error || starting || updatingSpeed" @click="toggleSpeed">X2</button>
          <button type="button" class="button run-action" :class="replayActive ? 'secondary' : 'primary'"
            :disabled="loading || error || starting || replayActive" @click="emit('start')">
            <UiIcon v-if="replayActive" name="live" />
            <UiIcon v-else name="play" />
            {{ startLabel }}
          </button>
        </div>
      </header>
      <p v-if="startError" class="start-error text-error" role="alert">{{ startError }}</p>
      <p v-if="speedError && replayActive" class="start-error text-error" role="alert">{{ speedError }}</p>

      <dl class="run-metrics" :aria-busy="loading">
        <div><dt><UiIcon name="clock" />Последнее событие</dt><dd class="event-clock">{{ run?.occurred_at ? time(run.occurred_at, true) : '—' }}</dd></div>
        <div><dt><UiIcon name="live" />Циклы</dt><dd>{{ number(run?.cycles ?? 0) }}</dd></div>
        <div class="run-elapsed"><dt>Прошло смены<span v-if="runShift">из {{ duration((Date.parse(runShift.end) - Date.parse(runShift.start)) / 1000) }}</span></dt><dd role="progressbar" aria-label="Прошло времени смены"
          aria-valuemin="0" aria-valuemax="100" :aria-valuenow="progress ? Math.round(progress.value * 100) : run ? undefined : 0">{{ progress ? percent(progress.value) : run ? '—' : percent(0) }}
          <span class="elapsed-track" aria-hidden="true"><i v-if="progress" :style="{ inlineSize: progress.value * 100 + '%' }" /></span>
        </dd></div>
      </dl>
    </section>

    <DashboardSkeleton v-if="loading" page="live" />
    <template v-else>
    <ShiftOverview v-if="runShift" :shift="runShift" :live="liveReadings" replay />
    <ShiftTimeline v-if="timeline" :shift="timeline" :selected="activeReview?.row.id ?? null"
      replay @select="selectStop" />

    <StopReviewSection class="stop-grid--run" journal-heading-id="live-journal-heading" detail-heading-id="incident-heading"
      :rows="journalRows" :selected="activeReview?.row.id" :review="activeReview" empty-journal="Остановок пока нет."
      :empty-messages="hasDiagnostics ? 'Сообщение ещё не поступило.' : 'В этом прогоне нет записи.'"
      :empty-notes="hasDiagnostics ? 'Заметка ещё не поступила.' : 'В этом прогоне нет записи.'" @select="selectStop">
      <template v-if="run && activeReview?.hasResult" #actions>
        <a class="button secondary" :href="overviewUrl(run, activeReview.row.id)">Открыть в обзоре смены</a>
      </template>
    </StopReviewSection>

    <RunEventFeed :events="events" :diagnostic-rows="diagnosticRows" :run-id="run?.run_id"
      :has-diagnostics="hasDiagnostics" @select="selectStop" />
    </template>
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
.demo-loading .run-metrics dd { position: relative; color: transparent; }
.demo-loading .run-metrics dd::after { content: ''; position: absolute; top: .3em; left: 0; width: 3ch; height: .85em; border-radius: 4px; background: var(--line); }
.demo-loading .run-metrics .elapsed-track { visibility: hidden; }
@media (prefers-reduced-motion: no-preference) {
  .demo-loading dd::after { animation: loading-pulse 1.3s ease-in-out infinite alternate; }
  @keyframes loading-pulse { to { opacity: .45; } }
}
.run-board { padding: var(--panel-pad-y) var(--panel-pad-x); }
.board-header, .connection-warning {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
}
.board-header { display: grid; grid-template-columns: minmax(0, 1fr) auto; }
.run-controls { display: flex; align-items: center; gap: 8px; }
.speed-toggle[aria-pressed=true] { background: var(--accent-tint); border-color: var(--accent); color: var(--accent); }
.run-action { inline-size: min(100%, 13rem); }
.board-title { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 14px; }
.live-status.NO_SIGNAL i { background: #aa94cf; }
.start-error { margin-top: 10px; line-height: 1.5; }
.live-status {
  display: inline-flex; align-items: center; gap: 7px; padding: 5px 10px;
  color: var(--ink); background: light-dark(#f3f3ef, #303638); border-radius: 20px;
  font-size: var(--text-label); font-weight: 600; line-height: 1.4;
}
.live-status i { display: inline-block; flex: none; width: 12px; height: 12px; border-radius: 3px; }
.live-status i { background: #b7b9b6; }
.live-status.RUN { color: light-dark(#27658b, #a7cefa); background: var(--run); }
.live-status.RUN i { background: currentColor; border-radius: 50%; width: 7px; height: 7px; }
.live-status.finished { color: var(--positive); background: light-dark(#e9f2eb, #243c32); }
.live-status.NO_SIGNAL { color: light-dark(#664389, #d9b8f9); background: light-dark(#f3edf9, #392f46); }
.live-status.STOP i { background: var(--stop); }
.live-status.BREAK i {
  background: var(--break-pattern); box-shadow: inset 0 0 0 1px var(--break-edge);
}
.live-status.STOP { color: var(--accent); background: var(--accent-tint); }
.live-status .icon { width: .9rem; height: .9rem; }

.run-metrics { display: grid; grid-template-columns: minmax(9rem, .8fr) minmax(6rem, .55fr) minmax(12rem, 2fr); gap: 8px; margin-top: 12px; }
.run-metrics > div { min-width: 0; padding: 8px 14px; background: var(--inset); border-radius: 9px; }
.run-metrics dt { display: flex; align-items: center; gap: 6px; font-size: var(--text-label); }
.run-metrics dt .icon { width: 13px; height: 13px; }
.run-metrics dt { color: var(--muted); }
.run-metrics dd { font-size: 1.2rem; font-weight: 600; font-variant-numeric: tabular-nums; line-height: 1.4; }
.run-metrics .run-elapsed { position: relative; display: flex; justify-content: space-between; align-items: baseline; gap: 8px; padding-bottom: 22px; }
.elapsed-track { position: absolute; inset-inline: 14px; inset-block-end: 11px; height: 6px; overflow: hidden; border-radius: 5px; background: light-dark(#dddfdb, #394145); }
.elapsed-track i { display: block; height: 100%; border-radius: inherit; background: #567d90; }
.telemetry :deep(.timeline-panel) { margin-bottom: 0; }
.telemetry :deep(.legend) { font-size: var(--text-body); }

.connection-warning { grid-column: 1 / -1; justify-content: flex-start; padding: 12px 16px; color: light-dark(#863126, #ffaca4); background: light-dark(#fff3ed, #493033); border: 1px solid light-dark(#eaccc0, #493033); border-radius: 12px; font-size: var(--text-body); }

@container telemetry (max-width: 650px) {
  .board-header { grid-template-columns: minmax(0, 1fr); }
}
@container telemetry (max-width: 380px) {
  .board-title { flex-direction: column; align-items: start; }
}

@container telemetry (max-width: 590px) {
  .run-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .run-metrics > div { padding-inline: 10px; }
  .run-elapsed { grid-column: 1 / -1; }
}
@container telemetry (max-width: 475px) {
  .run-board { padding: 15px; }
}
@media (forced-colors: active) {
  .live-status { border: 1px solid CanvasText; }
}

</style>
