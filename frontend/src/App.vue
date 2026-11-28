<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, ApiError, categoryLabels, type Category, type Reason, type RunEvent, type RunSnapshot, type ShiftSummary, type StopDetail } from './api'
import { date, minutes, number, range } from './format'
import LiveView from './components/LiveView.vue'
import ShiftOverview from './components/ShiftOverview.vue'
import ShiftTimeline from './components/ShiftTimeline.vue'
import StopCard from './components/StopCard.vue'
import UiIcon from './components/UiIcon.vue'

type View = 'shift' | 'live'
const initialQuery = new URLSearchParams(window.location.search)
const view = ref<View>(initialQuery.get('view') === 'live' ? 'live' : 'shift')
const selected = ref<string | null>(initialQuery.get('stop'))
const shift = ref<ShiftSummary | null>(null)
const detail = ref<StopDetail | null>(null)
const loading = ref(true)
const importing = ref(false)
const importNotice = ref('')
const stopLoading = ref(false)
const shiftError = ref<string | null>(null)
const failedImport = ref(false)
const stopError = ref<string | null>(null)
const operation = ref<'suggest' | 'save' | null>(null)
const saved = ref(false)
const run = ref<RunSnapshot | null>(null)
const events = ref<RunEvent[]>([])
const runError = ref(false)
const runLoading = ref(true)
const reasonKeys = Object.keys(categoryLabels) as Reason[]
const reasons = computed(() => {
  const data = shift.value
  if (!data) return []
  const totalMinutes = data.downtime_seconds / 60
  return reasonKeys.map(key => {
    const value = data.minutes_by_category[key] ?? 0
    return { key, label: categoryLabels[key], value, share: totalMinutes ? value / totalMinutes : 0 }
  }).sort((a, b) => b.value - a.value)
})

let stopRequest = 0
let replayCursor = 0
let replayTimer: ReturnType<typeof setTimeout> | undefined
let mounted = false
let pollGeneration = 0

function viewUrl(target: View) {
  const url = new URL(window.location.href)
  if (target === 'live') url.searchParams.set('view', 'live')
  else url.searchParams.delete('view')
  if (target === 'shift' && selected.value) url.searchParams.set('stop', selected.value)
  else url.searchParams.delete('stop')
  return url.pathname + url.search + url.hash
}

function updateUrl() {
  window.history.replaceState(null, '', viewUrl(view.value))
}

function navigate(event: MouseEvent, next: View) {
  if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || event.button !== 0) return
  event.preventDefault()
  if (view.value === next) return
  window.history.pushState(null, '', viewUrl(next))
  view.value = next
}

function restoreLocation() {
  const query = new URLSearchParams(window.location.search)
  view.value = query.get('view') === 'live' ? 'live' : 'shift'
  const id = query.get('stop')
  if (view.value === 'shift' && id && shift.value?.stops.some(stop => stop.record_id === id)) void selectStop(id)
}

function feedback(error: unknown, fallback: string) {
  return error instanceof ApiError && error.message && !error.message.startsWith('HTTP ') ? error.message : fallback
}

async function selectStop(id: string) {
  if (selected.value === id && detail.value && !stopError.value) return
  const request = ++stopRequest
  selected.value = id
  updateUrl()
  detail.value = null
  stopError.value = null
  stopLoading.value = true
  saved.value = false

  try {
    const result = await api.stop(id)
    if (request === stopRequest) detail.value = result
  } catch (error) {
    if (request === stopRequest) stopError.value = feedback(error, 'Не удалось открыть остановку. Повторите запрос.')
  } finally {
    if (request === stopRequest) stopLoading.value = false
  }
}

async function openStop(id: string) {
  await selectStop(id)
  await nextTick()
  if (selected.value === id && detail.value) {
    const heading = document.getElementById('stop-heading')
    heading?.focus({ preventScroll: true })
    heading?.scrollIntoView({ block: 'nearest' })
  }
}

async function setShift(data: ShiftSummary, reloadStop = false) {
  shift.value = data
  const match = data.stops.find((stop) => stop.record_id === selected.value) ?? data.stops[0]
  if (match) {
    if (reloadStop) detail.value = null
    await selectStop(match.record_id)
  } else {
    selected.value = null
    detail.value = null
    updateUrl()
  }
}

async function loadShift() {
  loading.value = true
  shiftError.value = null
  failedImport.value = false
  try {
    await setShift(await api.shift())
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 404)) {
      shiftError.value = feedback(error, 'Не удалось загрузить данные смены. Проверьте подключение и повторите запрос.')
    }
  } finally {
    loading.value = false
  }
}

async function importShift() {
  importing.value = true
  shiftError.value = null
  importNotice.value = ''
  try {
    await setShift(await api.importShift(), true)
    importNotice.value = 'Данные S01 обновлены'
  } catch (error) {
    failedImport.value = true
    shiftError.value = feedback(error, 'Не удалось импортировать смену. Проверьте набор CSV и повторите запрос.')
  } finally {
    importing.value = false
  }
}

async function refreshSummary() {
  try {
    shift.value = await api.shift()
    shiftError.value = null
  } catch (error) {
    failedImport.value = false
    shiftError.value = feedback(error, 'Не удалось обновить сводку. Повторите запрос.')
  }
}

async function suggest() {
  if (!detail.value || operation.value) return
  const id = detail.value.record_id
  operation.value = 'suggest'
  stopError.value = null
  try {
    const result = await api.suggest(id)
    if (detail.value?.record_id === id) detail.value = { ...detail.value, suggestion: result }
    await refreshSummary()
  } catch (error) {
    if (selected.value === id) stopError.value = feedback(error, 'Не удалось вызвать модель. Выберите причину вручную или повторите запрос.')
  } finally {
    operation.value = null
  }
}

async function decide(category: Category) {
  if (!detail.value || operation.value) return
  const id = detail.value.record_id
  operation.value = 'save'
  saved.value = false
  stopError.value = null
  try {
    await api.decide(id, category)
    if (detail.value?.record_id === id) {
      detail.value = { ...detail.value, decision: category }
      saved.value = true
    }
    await refreshSummary()
  } catch (error) {
    if (selected.value === id) stopError.value = feedback(error, 'Не удалось сохранить решение. Повторите запрос.')
  } finally {
    operation.value = null
  }
}

async function pollRun(generation: number) {
  try {
    const latest = await api.latestRun()
    if (generation !== pollGeneration) return
    if (latest?.run_id !== run.value?.run_id) {
      run.value = latest
      replayCursor = 0
      events.value = []
    }
    if (latest && (!run.value?.finished || !events.value.length)) {
      const response = await api.run(latest.run_id, replayCursor)
      if (generation !== pollGeneration) return
      run.value = response.snapshot
      replayCursor = response.next_after
      if (response.events.length) events.value = [...events.value, ...response.events]
    }
    runError.value = false
  } catch {
    if (generation === pollGeneration) runError.value = true
  } finally {
    if (generation === pollGeneration) {
      runLoading.value = false
      replayTimer = setTimeout(() => pollRun(generation), 700)
    }
  }
}

function syncPolling() {
  pollGeneration++
  clearTimeout(replayTimer)
  if (mounted && view.value === 'live' && !document.hidden) {
    runLoading.value = !run.value
    void pollRun(pollGeneration)
  }
}

watch(view, current => {
  document.title = (current === 'shift' ? 'Обзор смены S01' : 'Эмулятор смены S01') + ' · ShiftPulse OEE'
  syncPolling()
}, { immediate: true })

onMounted(() => {
  mounted = true
  void loadShift()
  syncPolling()
  window.addEventListener('popstate', restoreLocation)
  document.addEventListener('visibilitychange', syncPolling)
})
onBeforeUnmount(() => {
  mounted = false
  syncPolling()
  window.removeEventListener('popstate', restoreLocation)
  document.removeEventListener('visibilitychange', syncPolling)
})
</script>

<template>
  <a href="#main-content" class="skip-link">К содержанию</a>
  <div class="app-shell">
    <header class="topbar"><div class="topbar-inner">
      <a class="brand" :href="viewUrl('shift')" @click="navigate($event, 'shift')">
        <span class="brand-mark"><UiIcon name="live" /></span><strong>ShiftPulse</strong><span class="brand-edition">OEE</span>
      </a>
      <nav aria-label="Основная навигация">
        <a :href="viewUrl('shift')" :aria-current="view === 'shift' ? 'page' : undefined" @click="navigate($event, 'shift')">
          <UiIcon name="shift" /> Обзор смены
        </a>
        <a :href="viewUrl('live')" :aria-current="view === 'live' ? 'page' : undefined" @click="navigate($event, 'live')">
          <UiIcon name="live" /> Эмулятор
        </a>
      </nav>
      <div class="topbar-machine"><UiIcon name="mark" /><span>Термопластавтомат</span><strong>{{ shift?.machine_id ?? 'TPA-01' }}</strong></div>
    </div></header>

    <main id="main-content" class="workspace" tabindex="-1">
      <div class="workspace-inner">
        <header class="page-heading">
          <div>
            <h1>{{ view === 'shift' ? 'Обзор смены' : 'Эмулятор смены' }} <span>{{ shift?.shift_id ?? 'S01' }}</span></h1>
            <p v-if="shift" class="page-meta">
              <span><UiIcon name="calendar" />{{ date(shift.start) }}</span><span><UiIcon name="clock" />{{ range(shift.start, shift.end) }} · UTC+05:00</span><span>Изделие «{{ shift.product }}»</span>
            </p>
            <p v-else class="page-meta">Термопластавтомат TPA-01</p>
          </div>
          <div v-if="view === 'shift'" class="import-actions"><span class="import-notice" role="status">{{ importNotice }}</span>
          <button type="button" class="button" :class="shift ? 'secondary' : 'primary'"
            :disabled="loading || importing || operation !== null" @click="importShift">
            <UiIcon name="import" />{{ importing ? 'Импортируем…' : 'Импортировать S01' }}
          </button></div>
        </header>

        <LiveView v-if="view === 'live'" :run="run" :events="events" :error="runError" :loading="runLoading" :shift="shift" />
        <template v-else>
          <div v-if="shiftError" class="error-banner" role="alert">
            <p>{{ shiftError }}</p>
            <button type="button" class="text-button" :disabled="loading || importing" @click="failedImport ? importShift() : loadShift()">Повторить</button>
          </div>
          <div v-if="loading && !shift" class="surface loading-panel" role="status" aria-busy="true">Загружаем смену…</div>
          <section v-else-if="!shift" class="surface empty-panel" aria-labelledby="empty-shift">
            <UiIcon name="shift" /><h2 id="empty-shift">Смена ещё не загружена</h2>
            <p>Импортируйте S01, чтобы увидеть выпуск, эффективность и причины остановок.</p>
          </section>
          <template v-else>
            <ShiftOverview :shift="shift" />

            <ShiftTimeline :shift="shift" :selected="selected" @select="openStop" />
            <div class="stop-grid">
              <section class="surface stop-log" aria-labelledby="stop-log-heading">
                <header class="section-heading"><h2 id="stop-log-heading">Журнал остановок</h2><span class="count" aria-label="Количество остановок">{{ shift.stops.length }}</span></header>
                <table v-if="shift.stops.length" class="data-table">
                  <thead><tr><th scope="col">Время</th><th scope="col">Мин</th><th scope="col">Причина</th><th scope="col"><span class="sr-only">Открыть</span></th></tr></thead>
                  <tbody>
                    <tr v-for="stop in shift.stops" :key="stop.record_id" :class="{ 'selected-row': selected === stop.record_id }" @click="openStop(stop.record_id)">
                      <td><button class="table-link" type="button" :aria-pressed="selected === stop.record_id" @click.stop="openStop(stop.record_id)">{{ range(stop.start, stop.end) }}</button></td>
                      <td>{{ minutes(stop.duration_seconds) }}</td>
                      <td>{{ categoryLabels[stop.category ?? 'unclassified'] }}<small v-if="!stop.decision && stop.suggested_category">Предварительно</small></td>
                      <td><UiIcon name="arrow" /></td>
                    </tr>
                  </tbody>
                </table>
                <p v-else class="muted">За смену остановок не было.</p>
              </section>
              <StopCard v-if="detail" :detail="detail" :suggesting="operation === 'suggest'" :saving="operation === 'save'"
                :saved="saved" :error="stopError" @suggest="suggest" @decide="decide" />
              <section v-else class="surface detail-placeholder" aria-label="Карточка остановки">
                <p v-if="stopLoading" role="status">Загружаем остановку…</p>
                <template v-else-if="stopError"><p role="alert" class="text-error">{{ stopError }}</p><button v-if="selected" type="button" class="text-button" @click="selectStop(selected)">Повторить</button></template>
                <p v-else class="muted">Выберите остановку в журнале или на шкале.</p>
              </section>
              <section class="surface reasons" aria-labelledby="reasons-heading">
                <header class="section-heading"><h2 id="reasons-heading">Простой по причинам</h2><p class="muted">{{ minutes(shift.downtime_seconds) }} мин</p></header>
                <dl>
                  <div v-for="reason in reasons" :key="reason.key">
                    <dt>{{ reason.label }}</dt>
                    <dd>
                      <span class="reason-track" aria-hidden="true"><i :style="{ width: reason.share * 100 + '%' }" /></span>
                      <span>{{ number(reason.value) }} мин</span>
                    </dd>
                  </div>
                </dl>
              </section>
            </div>
          </template>
        </template>
      </div>
    </main>
  </div>
</template>
