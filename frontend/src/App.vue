<script setup lang="ts">
import DashboardSkeleton from './components/DashboardSkeleton.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, ApiError, categoryLabels, firstShift, overviewUrl, sameShift, type Category, type Reason, type RunDiagnostic, type RunEvent, type RunSnapshot, type ShiftChoice, type ShiftSummary, type StopDetail, type Suggestion } from './api'
import { date, minutes, number, range } from './format'
import DowntimeReasonRow from './components/DowntimeReasonRow.vue'
import { getOverviewStopReview } from './overviewStopReview'
import DisclosurePanel from './components/DisclosurePanel.vue'
import LiveView from './components/LiveView.vue'
import ShiftPicker from './components/ShiftPicker.vue'
import ShiftReport from './components/ShiftReport.vue'
import ShiftOverview from './components/ShiftOverview.vue'
import ShiftTimeline from './components/ShiftTimeline.vue'
import StopDecisionActions from './components/StopDecisionActions.vue'
import type { StopJournalRow } from './components/StopJournal.vue'
import StopReviewSection from './components/StopReviewSection.vue'
import UiIcon from './components/UiIcon.vue'
import ReportDownload from './components/ReportDownload.vue'
import NotificationCenter from './components/NotificationCenter.vue'
import ThemeToggle from './components/ThemeToggle.vue'
import type { Notice } from './api'
import { buildShiftReport } from './pdf/shift'

type View = 'shift' | 'live' | 'report'
const emit = defineEmits<{ openShift: [url: string] }>()
function currentView(query: URLSearchParams): View {
  const name = query.get('view')
  return name === 'report' || name === 'live' ? name : 'shift'
}
const initialQuery = new URLSearchParams(window.location.search)
const originReport = initialQuery.get('returnTo')
const reportReturnUrl = originReport?.startsWith('/?') && currentView(new URLSearchParams(originReport.slice(2))) === 'report'
  ? originReport : null
const overviewShift = { machine_id: initialQuery.get('machine') || firstShift.machine_id, shift_id: initialQuery.get('shift') || firstShift.shift_id }
const view = ref<View>(currentView(initialQuery))
const lastReportUrl = ref(reportReturnUrl ?? '/?view=report')
const previousPage = document.referrer ? new URL(document.referrer) : null
const navigation = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined
const animateScreen = ref(navigation?.type !== 'reload' && previousPage?.origin === location.origin
  && currentView(previousPage.searchParams) !== view.value)
const selected = ref<string | null>(initialQuery.get('stop'))
const shift = ref<ShiftSummary | null>(null)
const detail = ref<StopDetail | null>(null)
const stopReview = computed(() => {
  if (!detail.value) return null
  const review = getOverviewStopReview(detail.value)
  if (!detail.value.suggestion && !detail.value.decision && suggestingIds.value.has(detail.value.record_id)) {
    review.summary = { state: 'pending', heading: 'Идёт разбор причины', description: 'Сопоставляем сообщение станка и заметку мастера.' }
  }
  return review
})
const loading = ref(true)
const stopLoading = ref(false)
const shiftError = ref<string | null>(null)
const stopError = ref<string | null>(null)
const saving = ref(false)
const suggestingIds = ref(new Set<string>())
const currentSuggesting = computed(() => !!selected.value && suggestingIds.value.has(selected.value))
const received = new Map<string, Suggestion>()
const analysisFailures = ref(new Set<string>())
const overviewActivity = computed(() => {
  const [activeId] = suggestingIds.value
  if (activeId) return {
    title: 'Идёт анализ остановки ' + activeId,
    description: 'Сопоставляем сообщение станка и заметку мастера.',
  }
  if (loading.value && !shiftError.value) return shift.value
    ? { title: 'Собираем журнал остановок', description: 'Загружаем сообщения станка и заметки мастера.' }
    : { title: 'Собираем сводку смены', description: 'Получаем выпуск, время работы и показатели OEE.' }
  return null
})
const attempted = new Set<string>()
const saved = ref(false)
const run = ref<RunSnapshot | null>(null)
const latestGlobalRun = ref<RunSnapshot | null>(null)
const liveShift = ref<ShiftSummary | null>(null)
const catalog = ref<ShiftChoice[]>([])
const catalogError = ref(false)
let fetchingCatalog = false
const choices = ref<ShiftChoice[]>([])
const requestedLiveShift = ref(initialQuery.has('shift') ? overviewShift : null)
const liveChoice = computed(() => {
  const requested = requestedLiveShift.value
  if (requested && (!choices.value.length || choices.value.some(item => sameShift(item, requested)))) return requested
  return latestGlobalRun.value ?? firstShift
})
const showingRun = computed(() => sameShift(run.value, liveChoice.value) ? run.value : null)
const pageShift = computed(() => view.value === 'shift' ? shift.value :
  [liveShift.value, shift.value].find(item => sameShift(item, liveChoice.value)))
const pickerChoice = computed(() => view.value === 'live' ? liveChoice.value : overviewShift)
const pickerChoices = computed(() => view.value === 'shift' ? catalog.value : choices.value.length ? choices.value : [firstShift])
let optionsForRun = ''
let historyCheckedFor: string | undefined
const events = ref<RunEvent[]>([])
const diagnostics = ref<RunDiagnostic[]>([])
const runModelResults = computed(() => diagnostics.value.filter(entry =>
  entry.type === 'analysis_result' && entry.suggestion?.model))
const noticeRevision = ref(0)
watch([shift, () => showingRun.value?.finished, () => diagnostics.value.filter(e => e.type === 'analysis_result').length],
  () => { noticeRevision.value++ })

function followNotice(notice: Notice, event: MouseEvent) {
  if (notice.stop_id && view.value === 'shift' && sameShift(overviewShift, notice)) {
    event.preventDefault()
    void openStop(notice.stop_id)
    return
  }
  const target = new URL((event.currentTarget as HTMLAnchorElement).href)
  if (target.searchParams.get('machine') !== initialQuery.get('machine')
      || target.searchParams.get('shift') !== initialQuery.get('shift')) {
    event.preventDefault()
    emit('openShift', target.pathname + target.search + target.hash)
  }
}
const runError = ref(false)
const runLoading = ref(true)
const startingRun = ref(false)
const startError = ref('')
const reasonKeys = Object.keys(categoryLabels) as Reason[]
const reasons = computed(() => {
  const data = shift.value
  if (!data) return []
  return reasonKeys.map(key => {
    const value = data.minutes_by_category[key] ?? 0
    return { key, value }
  }).sort((a, b) => b.value - a.value)
})
const confirmedReasons = computed(() => reasons.value.filter(reason => reason.key !== 'unclassified' && reason.value > 0))
const zeroReasons = computed(() => reasons.value.filter(reason => reason.key !== 'unclassified' && reason.value === 0))
const journalRows = computed<StopJournalRow[]>(() => (shift.value?.stops ?? []).map(stop => {
  const row = { id: stop.record_id, start: stop.start, end: stop.end, durationSeconds: stop.duration_seconds }
  if (stop.decision) return { ...row, category: stop.decision, state: 'confirmed', status: 'Подтверждено' }
  if (suggestingIds.value.has(stop.record_id)) return { ...row, state: 'pending', status: 'Идёт анализ' }
  if (analysisFailures.value.has(stop.record_id)) return { ...row, state: 'error', status: 'Анализ недоступен' }
  if (stop.needs_clarification) return { ...row, state: 'clarify', status: 'Нужно уточнение' }
  if (stop.suggested_category) return { ...row, category: stop.suggested_category, state: 'proposed', status: 'Вероятная причина' }
  return { ...row, state: 'pending', status: 'В очереди на анализ' }
}))
// В «На разборе» входят интервалы STOP без решения мастера в stop_reviews.decision. Версия ИИ счётчик не меняет.
const pendingStops = computed(() => shift.value?.stops.filter(stop => !stop.decision) ?? [])
const stopPlural = new Intl.PluralRules('ru')
const pendingLabel = computed(() => {
  const count = pendingStops.value.length
  const plural = stopPlural.select(count)
  const noun = plural === 'one' ? 'остановка' : plural === 'few' ? 'остановки' : 'остановок'
  const seconds = pendingStops.value.reduce((total, stop) => total + stop.duration_seconds, 0)
  return `${count} ${noun} · ${minutes(seconds)} мин`
})

let stopRequest = 0
let replayCursor = 0
let diagnosticsPending = false
let replayTimer: ReturnType<typeof setTimeout> | undefined
let mounted = false
let pollGeneration = 0
function viewUrl(target: View) {
  if (target === 'report') return lastReportUrl.value
  if (target === 'shift' && view.value === 'live' && !sameShift(liveChoice.value, overviewShift)) {
    return overviewUrl(liveChoice.value)
  }
  const url = new URL(window.location.href)
  if (view.value === 'report') {
    url.search = ''
    for (const key of ['machine', 'shift', 'returnTo']) {
      const value = initialQuery.get(key)
      if (value) url.searchParams.set(key, value)
    }
  }
  if (target === 'live') url.searchParams.set('view', 'live')
  else url.searchParams.delete('view')
  if (selected.value) url.searchParams.set('stop', selected.value)
  else url.searchParams.delete('stop')
  return url.pathname + url.search
}

function updateUrl() {
  if (view.value === 'report') return
  window.history.replaceState(null, '', viewUrl(view.value) + window.location.hash)
}

function navigate(event: MouseEvent, next: View) {
  if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.button !== 0) return
  event.preventDefault()
  if (next === 'shift' && view.value === 'live' && !sameShift(liveChoice.value, overviewShift)) {
    emit('openShift', overviewUrl(liveChoice.value))
    return
  }
  showView(next)
}

function showView(next: View) {
  if (view.value === next) {
    if (window.location.hash) window.history.replaceState(null, '', viewUrl(next))
    window.scrollTo({ top: 0 })
    return
  }
  if (next === 'live') requestedLiveShift.value = initialQuery.has('shift') ? overviewShift : null
  if (view.value === 'report') lastReportUrl.value = location.pathname + location.search
  window.history.pushState(null, '', viewUrl(next))
  view.value = next
  window.scrollTo({ top: 0 })
}

function chooseShift(choice: ShiftChoice) {
  if (sameShift(choice, pickerChoice.value)) return
  if (view.value === 'shift') {
    emit('openShift', overviewUrl(choice))
    return
  }
  const query = new URLSearchParams({ view: 'live', machine: choice.machine_id, shift: choice.shift_id })
  emit('openShift', '/?' + query)
}

async function scrollToSection() {
  await nextTick()
  if (!mounted) return
  const id = window.location.hash.slice(1)
  if (view.value === 'shift' && ['timeline-heading', 'stop-log-heading', 'stop-heading'].includes(id)) {
    const heading = document.getElementById(id)
    if (id === 'stop-heading') heading?.focus({ preventScroll: true })
    heading?.scrollIntoView({ block: 'start' })
  }
}

function restoreLocation() {
  const query = new URLSearchParams(window.location.search)
  if (currentView(query) !== 'report' && (query.get('machine') !== initialQuery.get('machine') || query.get('shift') !== initialQuery.get('shift'))) return
  view.value = currentView(query)
  const id = query.get('stop')
  if (id && shift.value?.stops.some(stop => stop.record_id === id)) {
    if (view.value === 'shift' && !window.location.hash && document.activeElement?.closest('dialog[open]')) {
      void openStop(id)
    } else {
      void selectStop(id)
    }
  }
  void scrollToSection()
}

function feedback(error: unknown, fallback: string) {
  return error instanceof ApiError && error.message && !error.message.startsWith('HTTP ') ? error.message : fallback
}

async function selectStop(id: string) {
  if (selected.value === id && detail.value?.record_id === id && !stopLoading.value && !stopError.value) return
  const request = ++stopRequest
  selected.value = id
  updateUrl()
  stopError.value = null
  stopLoading.value = true
  saved.value = false

  try {
    const priorSuggestion = received.get(id)
    const result = await api.stop(overviewShift, id)
    if (request === stopRequest) {
      const latest = received.get(id)
      detail.value = latest && latest !== priorSuggestion ? { ...result, suggestion: latest } : result
    }
  } catch (error) {
    if (request === stopRequest) {
      detail.value = null
      stopError.value = feedback(error, 'Не удалось открыть остановку. Повторите запрос.')
    }
  } finally {
    if (request === stopRequest) stopLoading.value = false
  }
}

async function openStop(id: string) {
  await selectStop(id)
  await nextTick()
  if (view.value === 'shift' && selected.value === id && detail.value?.record_id === id && !stopLoading.value) {
    const heading = document.getElementById('stop-heading')
    heading?.focus({ preventScroll: true })
    heading?.scrollIntoView({ block: 'nearest' })
  }
}

async function setShift(data: ShiftSummary) {
  shift.value = data
  const match = data.stops.find(stop => stop.record_id === selected.value)
    ?? data.stops.find(stop => !stop.decision) ?? data.stops[0]
  if (match) {
    await selectStop(match.record_id)
  } else {
    ++stopRequest
    stopLoading.value = false
    stopError.value = null
    selected.value = null
    detail.value = null
    updateUrl()
  }
}

async function loadShift() {
  loading.value = true
  shiftError.value = null
  try {
    const summary = await api.shift(overviewShift)
    if (mounted) await setShift(summary)
  } catch (error) {
    shiftError.value = feedback(error, 'Не удалось загрузить данные смены. Проверьте подключение и повторите запрос.')
  } finally {
    loading.value = false
  }
}

async function loadCatalog() {
  if (catalog.value.length || fetchingCatalog) return
  fetchingCatalog = true
  catalogError.value = false
  try { catalog.value = await api.shifts() }
  catch { catalogError.value = true }
  finally { fetchingCatalog = false }
}

async function refreshSummary() {
  const request = ++summaryRequest
  try {
    const data = await api.shift(overviewShift)
    if (request !== summaryRequest) return
    shift.value = data
    shiftError.value = null
  } catch (error) {
    if (request === summaryRequest) shiftError.value = feedback(error, 'Не удалось обновить сводку. Повторите запрос.')
  }
}

let summaryRequest = 0
async function analyzeStop(id: string, reuse: boolean) {
  if (suggestingIds.value.has(id)) return
  attempted.add(id)
  suggestingIds.value.add(id)
  analysisFailures.value.delete(id)
  if (selected.value === id) stopError.value = null
  try {
    const result = await api.suggest(overviewShift, id, reuse)
    received.set(id, result)
    if (result.status === 'error') analysisFailures.value.add(id)
    if (selected.value === id && detail.value?.record_id === id) detail.value = { ...detail.value, suggestion: result }
    await refreshSummary()
  } catch (error) {
    analysisFailures.value.add(id)
    if (selected.value === id) stopError.value = feedback(error, 'Не удалось получить подсказку. Выберите причину вручную или повторите разбор.')
  } finally {
    suggestingIds.value.delete(id)
  }
}

function suggest() {
  if (detail.value && !stopLoading.value && !saving.value) void analyzeStop(detail.value.record_id, false)
}

// Очередь разбирает весь журнал независимо от выбранной строки.
// attempted не даёт повторно отправлять один и тот же запрос после ошибки провайдера.
watch([view, shift, loading, saving, () => suggestingIds.value.size], () => {
  if (view.value !== 'shift' || loading.value || saving.value || suggestingIds.value.size) return
  const next = shift.value?.stops.find(stop =>
    !stop.decision && !stop.suggested_category && !stop.needs_clarification && !attempted.has(stop.record_id))
  if (next) void analyzeStop(next.record_id, true)
})

async function decide(category: Category) {
  if (!detail.value || stopLoading.value || saving.value || currentSuggesting.value) return
  const id = detail.value.record_id
  saving.value = true
  saved.value = false
  stopError.value = null
  try {
    await api.decide(overviewShift, id, category)
    if (selected.value === id && detail.value?.record_id === id) {
      detail.value = { ...detail.value, decision: category }
      saved.value = true
    }
    await refreshSummary()
  } catch (error) {
    if (selected.value === id) stopError.value = feedback(error, 'Не удалось сохранить решение. Повторите запрос.')
  } finally {
    saving.value = false
  }
}

function selectRun(next: RunSnapshot | null) {
  if (next?.run_id !== run.value?.run_id) {
    replayCursor = 0
    diagnosticsPending = false
    events.value = []
    diagnostics.value = []
  }
  run.value = next
}

async function startRun(choice: ShiftChoice) {
  if (startingRun.value || (showingRun.value?.web_managed && !showingRun.value.finished)) return
  startingRun.value = true
  startError.value = ''
  try {
    await api.startRun(choice)
    requestedLiveShift.value = choice
    await syncPolling()
  } catch (error) {
    startError.value = error instanceof ApiError && [404, 409, 503].includes(error.status)
      ? feedback(error, 'Эмулятор недоступен на этом стенде.')
      : 'Не удалось запустить эмулятор. Проверьте соединение и попробуйте ещё раз.'
  } finally {
    startingRun.value = false
  }
}

async function pollRun(generation: number) {
  try {
    const latest = await api.latestRun()
    if (generation !== pollGeneration) return
    const optionsKey = latest ? latest.run_id + '/' + latest.finished : 'initial'
    if (optionsForRun !== optionsKey) {
      const options = await api.runOptions()
      if (generation !== pollGeneration) return
      choices.value = options
      optionsForRun = optionsKey
    }
    latestGlobalRun.value = latest
    const choice = liveChoice.value
    let target = latest
    if (latest && !sameShift(latest, choice)) {
      // Если последней запускали другую смену, показываем историю выбранной смены по её собственному run_id.
      target = historyCheckedFor === latest.run_id && sameShift(liveShift.value, choice)
        ? run.value : await api.latestRun(choice)
      if (generation !== pollGeneration) return
    }
    const sameRun = target !== null && target.run_id === run.value?.run_id
    const needsUpdates = !sameRun || !run.value?.finished || !events.value.length || diagnosticsPending
    const [context, response] = await Promise.all([
      [liveShift.value, shift.value].find(item => sameShift(item, choice)) ?? api.shift(choice),
      target && needsUpdates ? api.run(target.run_id, sameRun ? replayCursor : 0) : null,
    ])
    if (generation !== pollGeneration) return
    if (!target) selectRun(null)
    else if (response) {
      selectRun(response.snapshot)
      replayCursor = response.next_after
      // Сервер возвращает события станка с номером больше переданного в запросе, поэтому дополняем ленту.
      // Разборы приходят целиком на текущий момент прогона, поэтому заменяем их список при каждом ответе.
      if (response.events.length) events.value = [...events.value, ...response.events]
      diagnostics.value = response.diagnostics ?? []
      diagnosticsPending = response.diagnostics_pending ?? false
    }
    liveShift.value = context
    historyCheckedFor = latest?.run_id
    runError.value = false
    if (run.value?.web_managed && !run.value.finished) startError.value = ''
  } catch {
    if (generation === pollGeneration) runError.value = true
  } finally {
    if (generation === pollGeneration) {
      runLoading.value = false
      if (view.value === 'live') replayTimer = setTimeout(() => pollRun(generation), 700)
    }
  }
}

let livePreview: Promise<void> | undefined
function prepareLivePreview() {
  if (view.value !== 'report' || !runLoading.value || livePreview || document.hidden) return
  const generation = pollGeneration
  livePreview = pollRun(generation).finally(() => {
    if (generation === pollGeneration) livePreview = undefined
  })
}

function syncPolling() {
  // Если пользователь открыл демонстрацию во время предзагрузки, этот же запрос запустит очередной опрос.
  if (mounted && !document.hidden && view.value === 'live' && livePreview) return livePreview
  livePreview = undefined
  pollGeneration++
  clearTimeout(replayTimer)
  if (mounted && !document.hidden && view.value === 'live') {
    return pollRun(pollGeneration)
  }
}

watch([view, pageShift], ([current, context]) => {
  const title = current === 'report' ? 'Отчёт по сменам'
    : (current === 'shift' ? 'Обзор смены ' : 'Демонстрация ') + (context?.shift_id ?? overviewShift.shift_id)
  document.title = title + ' · ShiftPulse OEE'
}, { immediate: true })
watch(view, (_, previous) => {
  if (previous !== undefined) animateScreen.value = true
  if (mounted && view.value !== 'report' && !shift.value && !shiftRequested) requestOverview()
  syncPolling()
}, { immediate: true })
let shiftRequested = false
function requestOverview() {
  shiftRequested = true
  void loadCatalog()
  void loadShift().then(scrollToSection)
}
onMounted(() => {
  mounted = true
  if (view.value !== 'report') requestOverview()
  syncPolling()
  window.addEventListener('popstate', restoreLocation)
  document.addEventListener('visibilitychange', syncPolling)
})
onBeforeUnmount(() => {
  mounted = false
  ++stopRequest
  syncPolling()
  window.removeEventListener('popstate', restoreLocation)
  document.removeEventListener('visibilitychange', syncPolling)
})
</script>

<template>
  <a href="#main-content" class="skip-link">К содержанию</a>
  <div class="app-shell">
    <header class="sidebar">
      <a class="brand" :href="viewUrl('shift')" @click="navigate($event, 'shift')">
        <img src="/Logo_Raduga_KDR.svg" width="100" height="48" alt="Raduga KDR" />
        <span class="brand-product"><strong>ShiftPulse</strong><span>OEE</span></span>
      </a>
      <nav class="main-nav" aria-label="Основная навигация">
        <span class="nav-caption">Работа со сменой</span>
        <a :href="viewUrl('shift')" aria-label="Обзор смены" :aria-current="view === 'shift' ? 'page' : undefined" @click="navigate($event, 'shift')">
          <UiIcon name="shift" /><span>Обзор<span class="nav-extra"> смены</span></span>
        </a>
        <a :href="viewUrl('live')" aria-label="Демонстрация" :aria-current="view === 'live' ? 'page' : undefined"
          @pointerenter="prepareLivePreview" @focus="prepareLivePreview" @click="navigate($event, 'live')">
          <UiIcon name="live" /><span>Демо<span class="nav-extra">нстрация</span></span>
        </a>
        <span class="nav-caption nav-divider">Аналитика</span>
        <a :href="viewUrl('report')" aria-label="Отчёт по сменам" :aria-current="view === 'report' ? 'page' : undefined" @click="navigate($event, 'report')">
          <UiIcon name="report" /><span>Отчёт<span class="nav-extra"> по сменам</span></span>
        </a>
        <NotificationCenter :revision="noticeRevision" @follow="followNotice" />
        <ThemeToggle />
      </nav>
      <div v-if="view !== 'report'" class="sidebar-machine">
        <span class="machine-icon"><UiIcon name="mark" /></span>
          <div><span class="machine-label">Термопластавтомат</span>
            <p><strong>{{ pickerChoice.machine_id }}</strong><span class="machine-shift">Смена {{ pickerChoice.shift_id }}</span></p>
          </div>
      </div>
    </header>

    <main id="main-content" class="workspace" :class="{ 'screen-transition': animateScreen }" tabindex="-1">
      <div v-if="view === 'report'" class="workspace-inner"><ShiftReport /></div>
      <div v-else :key="view" class="workspace-inner" :class="{ 'workspace-live': view === 'live' }">
        <a v-if="reportReturnUrl && view === 'shift'" class="report-back" :href="reportReturnUrl"><UiIcon name="back" />К отчёту по сменам</a>
        <header class="page-heading">
          <div class="heading-copy">
            <div class="shift-title">
              <h1>{{ view === 'shift' ? 'Обзор смены' : 'Демонстрация' }} <span class="sr-only">{{ pickerChoice.shift_id }}</span></h1>
              <ShiftPicker :choices="pickerChoices" :current="pickerChoice"
                :disabled="view === 'shift' ? saving : runLoading || startingRun"
                :error="view === 'shift' && catalogError" @open="loadCatalog" @select="chooseShift" />
            </div>
            <p v-if="pageShift" class="page-meta">
              <span><UiIcon name="calendar" />{{ date(pageShift.start) }}</span><span><UiIcon name="clock" />{{ range(pageShift.start, pageShift.end) }} · UTC+05:00</span><span><UiIcon name="product" />Изделие «{{ pageShift.product }}»</span>
            </p>
            <p v-else-if="loading" class="page-meta page-meta-loading loading-hint" aria-hidden="true">
              <span></span><span></span><span></span>
            </p>
            <p v-else class="page-meta">Термопластавтомат {{ overviewShift.machine_id }}</p>
          </div>
          <div v-if="view === 'shift'" class="review-progress">
            <div role="status" aria-atomic="true" class="overview-activity">
              <template v-if="overviewActivity">
                <i class="activity-spinner" aria-hidden="true"></i>
                <div><strong>{{ overviewActivity.title }}</strong><p>{{ overviewActivity.description }}</p></div>
              </template>
            </div>
            <span v-if="!overviewActivity && pendingStops.length">На разборе <strong>{{ pendingLabel }}</strong></span>
            <span v-else-if="!overviewActivity && shift?.stops.length" class="review-complete"><UiIcon name="check" />Все остановки разобраны</span>
            <ReportDownload v-if="shift" :build="() => buildShiftReport(shift!)" :disabled="loading || saving" />
          </div>
          <div v-if="view === 'live'" id="live-report-action" class="review-progress"></div>
        </header>

        <div v-auto-animate>
          <div v-if="shiftError" class="error-banner" role="alert">
            <p>{{ shiftError }}</p>
            <button type="button" class="text-button" :disabled="loading" @click="loadShift()">Повторить</button>
          </div>
        </div>
        <template v-if="view === 'live'">
          <LiveView :loading="runLoading" :run="showingRun" :events="showingRun ? events : []" :diagnostics="showingRun ? diagnostics : []" :error="runError" :shift="pageShift ?? null"
            :choice="liveChoice" :starting="startingRun" :start-error="startError" @start="startRun(liveChoice)" @speed-changed="syncPolling" />
          <div v-if="!runLoading" class="demo-provenance">
            <DisclosurePanel label="Технические сведения">
              <p v-if="stopLoading && sameShift(pageShift, overviewShift)">Загружаем сведения об остановке…</p>
              <template v-else-if="detail && sameShift(pageShift, overviewShift)">
                <dl>
                  <div><dt>Остановка, выбранная в обзоре смены</dt><dd>{{ range(detail.start, detail.end) }} · {{ detail.record_id }}</dd></div>
                  <div v-if="detail.suggestion?.model"><dt>Модель</dt><dd>{{ detail.suggestion.model }}</dd></div>
                  <div v-if="detail.suggestion?.provider"><dt>Провайдер</dt><dd>{{ detail.suggestion.provider }}</dd></div>
                </dl>
                <p v-if="!detail.suggestion?.model">Для этой остановки нет сохранённого идентификатора модели.</p>
              </template>
              <p v-else-if="!runModelResults.length">Для этой смены пока нет сведений о разборе.</p>
              <dl v-show="showingRun && runModelResults.length" v-auto-animate aria-label="Модели, ответившие в этом прогоне">
                <div v-for="entry in runModelResults" :key="entry.id">
                  <dt>Автоматический разбор · {{ entry.stop_id }}</dt>
                  <dd>{{ entry.suggestion?.provider }} · {{ entry.suggestion?.model }}</dd>
                </div>
              </dl>
            </DisclosurePanel>
          </div>
        </template>
        <template v-else>
          <DashboardSkeleton v-if="loading && !shift" page="overview" />
          <template v-else-if="shift">
            <ShiftOverview :shift="shift" />

            <ShiftTimeline :shift="shift" :selected="selected" @select="openStop" />
            <StopReviewSection journal-heading-id="stop-log-heading" detail-heading-id="stop-heading"
              :rows="journalRows" :selected="selected" :review="stopReview" :loading="stopLoading"
              :busy="currentSuggesting" empty-journal="За смену остановок не было." @select="openStop">
              <template v-if="detail && stopReview" #actions>
                <StopDecisionActions :detail="detail" :explanation="stopReview.explanation"
                  :loading="stopLoading" :suggesting="currentSuggesting" :saving="saving" :saved="saved"
                  :error="stopError" @suggest="suggest" @decide="decide" />
              </template>
              <template #empty-detail>
                <template v-if="stopError"><p role="alert" class="text-error">{{ stopError }}</p><button v-if="selected" type="button" class="text-button" @click="openStop(selected)">Повторить</button></template>
                <p v-else class="muted">Выберите остановку в журнале или на шкале.</p>
              </template>
              <template #supplement>
                <section class="surface reasons" aria-labelledby="reasons-heading">
                  <header class="section-heading"><h2 id="reasons-heading">Простой по причинам</h2></header>
                  <div v-if="confirmedReasons.length" v-auto-animate>
                    <DowntimeReasonRow v-for="reason in confirmedReasons" :key="reason.key" class="chart-row" :category="reason.key"
                      :seconds="reason.value * 60" :scale-seconds="shift.downtime_seconds" />
                  </div>
                  <div v-if="shift.minutes_by_category.unclassified > 0" class="reasons-pending">
                    <div class="reasons-pending-heading">
                      <UiIcon name="clock" />
                      <strong>На разборе</strong>
                      <span class="reasons-pending-duration">{{ number(shift.minutes_by_category.unclassified) }} <small>мин</small></span>
                    </div>
                    <p>Подтвердите причины в <a href="#stop-log-heading">журнале остановок</a>, чтобы увидеть, сколько минут простоя пришлось на каждую.</p>
                  </div>
                  <p v-else-if="!confirmedReasons.length" class="muted reasons-empty">За смену простоя не было.</p>
                  <div v-if="(confirmedReasons.length || shift.minutes_by_category.unclassified > 0) && zeroReasons.length" class="zero-reasons">
                    <DisclosurePanel label="Категории без простоя">
                      <DowntimeReasonRow v-for="reason in zeroReasons" :key="reason.key" class="chart-row" :category="reason.key"
                        :seconds="0" :scale-seconds="shift.downtime_seconds" />
                    </DisclosurePanel>
                  </div>
                </section>
              </template>
            </StopReviewSection>
          </template>
        </template>
      </div>
    </main>
  </div>
</template>
