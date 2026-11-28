<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { api, ApiError, categoryLabels, type Category, type Reason, type RunEvent, type RunSnapshot, type ShiftSummary, type StopDetail } from './api'
import { date, minutes, number, percent, range } from './format'
import LiveView from './components/LiveView.vue'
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
const stopLoading = ref(false)
const shiftError = ref<string | null>(null)
const stopError = ref<string | null>(null)
const operation = ref<'suggest' | 'save' | null>(null)
const saved = ref(false)
const run = ref<RunSnapshot | null>(null)
const events = ref<RunEvent[]>([])
const runError = ref(false)
const reasons = Object.keys(categoryLabels) as Reason[]

let stopRequest = 0
let replayCursor = 0
let replayTimer: ReturnType<typeof setTimeout> | undefined
let mounted = false

const scoreRows = computed(() => {
  const data = shift.value
  if (!data) return []
  return [
    { key: 'availability', label: 'Доступность', value: data.availability, detail: `${minutes(data.run_seconds)} из ${minutes(data.planned_seconds)} мин работы` },
    { key: 'performance', label: 'Производительность', value: data.performance, detail: `${number(data.ideal_cycle_s / data.active_cavities * data.produced)} из ${number(data.run_seconds)} с` },
    { key: 'quality', label: 'Качество', value: data.quality, detail: `${number(data.good)} из ${number(data.produced)} шт.` },
  ]
})

function updateUrl() {
  const url = new URL(window.location.href)
  if (view.value === 'live') url.searchParams.set('view', 'live')
  else url.searchParams.delete('view')
  if (selected.value) url.searchParams.set('stop', selected.value)
  else url.searchParams.delete('stop')
  window.history.replaceState(null, '', url)
}

function setView(next: View) {
  view.value = next
  updateUrl()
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
  try {
    await setShift(await api.importShift(), true)
  } catch (error) {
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

async function pollRun() {
  try {
    const latest = await api.latestRun()
    if (!mounted) return
    if (latest && latest.run_id !== run.value?.run_id) {
      run.value = latest
      replayCursor = 0
      events.value = []
    }
    if (latest && (!run.value?.finished || !events.value.length)) {
      const response = await api.run(latest.run_id, replayCursor)
      if (!mounted) return
      run.value = response.snapshot
      replayCursor = response.next_after
      events.value = [...events.value, ...response.events].slice(-40)
    }
    runError.value = false
  } catch {
    runError.value = true
  } finally {
    if (mounted) replayTimer = setTimeout(pollRun, 700)
  }
}

onMounted(() => {
  mounted = true
  void loadShift()
  void pollRun()
})
onBeforeUnmount(() => {
  mounted = false
  clearTimeout(replayTimer)
})
</script>

<template>
  <a href="#main-content" class="skip-link">К содержанию</a>
  <div class="app-shell">
    <aside class="sidebar" aria-label="Разделы приложения">
      <div class="brand"><span><UiIcon name="mark" /></span><strong>Raduga KDR</strong></div>
      <nav aria-label="Основная навигация">
        <button type="button" :aria-current="view === 'shift' ? 'page' : undefined" @click="setView('shift')">
          <UiIcon name="shift" /> Разбор смены
        </button>
        <button type="button" :aria-current="view === 'live' ? 'page' : undefined" @click="setView('live')">
          <UiIcon name="live" /> Эмулятор
        </button>
      </nav>
      <div class="sidebar-machine"><span>Термопластавтомат</span><strong>TPA-01</strong></div>
    </aside>

    <main id="main-content" class="workspace" tabindex="-1">
      <div class="workspace-inner">
        <header class="page-heading">
          <div>
            <h1>{{ view === 'shift' ? 'Разбор смены S01' : 'Эмулятор смены S01' }}</h1>
            <p v-if="view === 'shift' && shift" class="page-meta">
              <span>{{ date(shift.start) }}</span><span>{{ range(shift.start, shift.end) }} · UTC+05:00</span><span>{{ shift.product }}</span>
            </p>
            <p v-else class="page-meta">Термопластавтомат TPA-01</p>
          </div>
          <button v-if="view === 'shift'" type="button" class="button" :class="shift ? 'secondary' : 'primary'"
            :disabled="loading || importing || operation !== null" @click="importShift">
            <UiIcon name="import" />{{ importing ? 'Импортируем…' : 'Импортировать S01' }}
          </button>
        </header>

        <LiveView v-if="view === 'live'" :run="run" :events="events" :error="runError" :shift="shift" />
        <template v-else>
          <div v-if="shiftError" class="error-banner" role="alert">
            <p>{{ shiftError }}</p><button type="button" class="text-button" @click="loadShift">Повторить</button>
          </div>
          <div v-if="loading && !shift" class="surface loading-panel" role="status" aria-busy="true">Загружаем смену…</div>
          <section v-else-if="!shift" class="surface empty-panel" aria-labelledby="empty-shift">
            <UiIcon name="shift" /><h2 id="empty-shift">Смена ещё не загружена</h2>
            <p>Импортируйте S01, чтобы увидеть выпуск, эффективность и причины остановок.</p>
          </section>
          <template v-else>
            <section class="surface production" aria-labelledby="production-heading">
              <h2 id="production-heading">Выпуск за смену</h2>
              <dl class="production-metrics">
                <div><dt>План годных</dt><dd>{{ number(shift.target_good) }} <small>шт.</small></dd></div>
                <div><dt>Факт годных</dt><dd>{{ number(shift.good) }} <small>шт.</small></dd></div>
                <div><dt>Недовыпуск</dt><dd class="shortfall">{{ number(shift.shortfall) }} <small>шт.</small></dd></div>
                <div><dt>Брак</dt><dd>{{ number(shift.rejected) }} <small>шт.</small></dd></div>
                <div><dt>Всего изготовлено</dt><dd>{{ number(shift.produced) }} <small>шт.</small></dd></div>
              </dl>
            </section>

            <section class="surface efficiency" aria-labelledby="efficiency-heading">
              <div class="oee-total"><h2 id="efficiency-heading">Эффективность</h2><div class="oee-value">{{ percent(shift.oee) }}</div><p>OEE за смену</p></div>
              <div class="efficiency-details">
                <dl class="score-table">
                  <div v-for="score in scoreRows" :key="score.key" class="score-row">
                    <dt>{{ score.label }}</dt><dd>{{ percent(score.value) }}</dd>
                    <div class="score-meter" aria-hidden="true"><span :style="{ width: `${Math.max(0, Math.min(1, score.value)) * 100}%` }" /></div>
                    <div class="score-note">{{ score.detail }}</div>
                  </div>
                </dl>
                <details class="formulas">
                  <summary>Формулы и исходные данные</summary>
                  <dl>
                    <div><dt>Плановое время</dt><dd>{{ number(shift.planned_seconds) }} с · {{ minutes(shift.planned_seconds) }} мин</dd></div>
                    <div><dt>Время работы</dt><dd>{{ number(shift.run_seconds) }} с · {{ minutes(shift.run_seconds) }} мин</dd></div>
                    <div><dt>Общий простой</dt><dd>{{ number(shift.downtime_seconds) }} с · {{ minutes(shift.downtime_seconds) }} мин</dd></div>
                    <div><dt>Доступность</dt><dd>{{ minutes(shift.run_seconds) }} мин ÷ {{ minutes(shift.planned_seconds) }} мин = {{ percent(shift.availability) }}</dd></div>
                    <div><dt>Производительность</dt><dd>({{ number(shift.ideal_cycle_s) }} с ÷ {{ shift.active_cavities }} гнезда) × {{ number(shift.produced) }} шт. ÷ {{ number(shift.run_seconds) }} с = {{ percent(shift.performance) }}</dd></div>
                    <div><dt>Качество</dt><dd>{{ number(shift.good) }} шт. ÷ {{ number(shift.produced) }} шт. = {{ percent(shift.quality) }}</dd></div>
                    <div><dt>OEE</dt><dd>Доступность × Производительность × Качество = {{ percent(shift.oee) }}</dd></div>
                  </dl>
                </details>
              </div>
            </section>

            <ShiftTimeline :shift="shift" :selected="selected" @select="openStop" />
            <div class="stop-grid">
              <section class="surface stop-log" aria-labelledby="stop-log-heading">
                <header class="section-heading"><h2 id="stop-log-heading">Журнал остановок</h2><p class="muted">{{ minutes(shift.downtime_seconds) }} мин</p></header>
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
                <header class="section-heading"><h2 id="reasons-heading">Простой по причинам</h2><p class="muted">мин</p></header>
                <dl>
                  <div v-for="reason in reasons" :key="reason">
                    <dt>{{ categoryLabels[reason] }}</dt><dd>{{ number(shift.minutes_by_category[reason] ?? 0) }}</dd>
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
