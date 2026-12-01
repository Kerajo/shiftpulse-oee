<script lang="ts">
// При возврате показываем последний отчёт для тех же фильтров, пока сервер обновляет показатели.
let lastReport: { filters: string; data: ShiftReportData } | undefined
</script>

<script setup lang="ts">
import DashboardSkeleton from './DashboardSkeleton.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ChevronRight, RadioTower } from '@lucide/vue'
import { reportOverviewUrl } from '../api'
import { date, duration, minutes, percent, range } from '../format'
import { getShiftReport, type ShiftReportData } from '../reportApi'
import { reasonsByMachine, type ReportSort, type SortDirection } from '../reportPresentation'
import { buildPeriodReport } from '../pdf/period'
import ReportDownload from './ReportDownload.vue'
import PeriodCalculations from './PeriodCalculations.vue'
import DisclosurePanel from './DisclosurePanel.vue'
import ChoicePicker from './ChoicePicker.vue'
import ShiftOverview, { type PeriodSummary } from './ShiftOverview.vue'
import MachineDowntime from './MachineDowntime.vue'
import DowntimeReasonRow from './DowntimeReasonRow.vue'
import ReportPeriodChart from './ReportPeriodChart.vue'
import ReportPeriodPicker, { type ReportPeriod } from './ReportPeriodPicker.vue'
import ReportShiftTable from './ReportShiftTable.vue'

const query = new URLSearchParams(location.search)
const from = ref(query.get('from') || '')
const to = ref(query.get('to') || '')
const requestedPeriod = query.get('period')
const selectedPeriod = ref<ReportPeriod | null>(
  from.value || to.value
    ? (requestedPeriod === 'day' || requestedPeriod === 'week' || requestedPeriod === 'month' ? requestedPeriod : 'custom')
    : null,
)
const machine = ref(query.get('machine_id') || '')
const keys: ReportSort[] = ['shift_id', 'start', 'oee', 'plan_ratio', 'downtime_seconds']
const initialSort = query.get('sort') as ReportSort
const sort = ref<ReportSort>(keys.includes(initialSort) ? initialSort : 'shift_id')
const initialDirection = query.get('dir')
const direction = ref<SortDirection>(initialDirection === 'asc' || initialDirection === 'desc'
  ? initialDirection : keys.includes(initialSort) ? 'desc' : 'asc')
const filterKey = computed(() => JSON.stringify([from.value, to.value, machine.value]))
const report = ref<ShiftReportData | null>(lastReport?.filters === filterKey.value ? lastReport.data : null)
const available = ref<ShiftReportData['available']>(report.value?.available ?? { machine_ids: [], date_from: null, date_to: null })
const machineOptions = computed(() => [
  { value: '', label: 'Все станки' },
  ...[...new Set([...available.value.machine_ids, machine.value])].filter(Boolean).map(id => ({ value: id, label: id })),
])
const loading = ref(true)
const failed = ref(false)
const attempt = ref(0)
const invalidRange = computed(() => Boolean(from.value && to.value && from.value > to.value))
const filtersActive = computed(() => Boolean(from.value || to.value || machine.value))
const totals = computed(() => report.value?.totals)
// /api/reports/shifts суммирует время и выпуск из shifts.source по выбранным сменам.
// Качество здесь — доля нормативного времени, которая приходится на годные изделия.
const periodMetrics = computed<PeriodSummary | null>(() => {
  const t = totals.value
  if (!t) return null
  return {
    produced: t.produced, good: t.good, rejected: t.rejected, target_good: t.target_good,
    shortfall: t.target_good - t.good, oee: t.oee,
    availability: t.observed_planned_seconds ? t.run_seconds / t.observed_planned_seconds : null,
    performance: t.run_seconds ? t.ideal_produced_seconds / t.run_seconds : null,
    quality: t.ideal_produced_seconds ? t.ideal_good_seconds / t.ideal_produced_seconds : null,
  }
})
const partial = computed(() => report.value?.shifts.filter(shift => shift.missing_seconds > 0) ?? [])
const machineReasons = computed(() => report.value ? reasonsByMachine(report.value) : [])
// У всех станков одна шкала: одинаковая длина полосы означает одинаковое число минут простоя.
const reasonScale = computed(() => Math.max(1, ...machineReasons.value.map(group => group.machine.downtime_seconds)))
const compareOpen = ref(false)
const selectedReason = ref<string | null>(null)
const ratio = (value: number | null) => value === null ? '—' : percent(value)
const comparisonRates = [
  { key: 'oee', label: 'OEE' },
  { key: 'plan_ratio', label: 'Выполнение плана' },
] as const

function exportPeriod() {
  if (!report.value || loading.value) throw new Error('Дождитесь загрузки отчёта.')
  return buildPeriodReport(report.value, {
    from: from.value, to: to.value, machine: machine.value, sort: sort.value, direction: direction.value,
  })
}

function syncUrl() {
  const url = new URL(location.href)
  const values = { from: from.value, to: to.value, period: selectedPeriod.value === 'custom' ? '' : selectedPeriod.value, machine_id: machine.value,
    sort: sort.value === 'shift_id' ? '' : sort.value, dir: direction.value }
  for (const [key, value] of Object.entries(values)) {
    if (value) url.searchParams.set(key, value)
    else url.searchParams.delete(key)
  }
  history.replaceState(history.state, '', url)
}
function changeSort(key: ReportSort) {
  direction.value = key === sort.value ? (direction.value === 'desc' ? 'asc' : 'desc') : (key === 'shift_id' ? 'asc' : 'desc')
  sort.value = key
  syncUrl()
}
function reset() {
  selectedPeriod.value = null
  from.value = ''; to.value = ''; machine.value = ''
}
function selectPeriod(preset: ReportPeriod | null, start: string, end: string) {
  selectedPeriod.value = preset
  from.value = start
  to.value = end
  syncUrl()
}

// A return link loads a fresh page; the browser Back button may reuse the old one.
const returnKey = 'shiftpulse:report-return'
function rememberLink(event: MouseEvent) {
  const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>('a[href]') : null
  if (!link ||
      event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return
  const context = { url: location.href, y: window.scrollY, compare: compareOpen.value,
    category: selectedReason.value, href: link.href, label: link.getAttribute('aria-label') }
  try { sessionStorage.setItem(returnKey, JSON.stringify(context)) } catch { /* Browser history still works. */ }
}
async function restorePosition() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(returnKey) || 'null')
    if (saved?.url !== location.href) return
    sessionStorage.removeItem(returnKey)
    compareOpen.value = Boolean(saved.compare)
    selectedReason.value = typeof saved.category === 'string' ? saved.category : null
    await nextTick()
    // Wait until any restored disclosure has unfolded before applying the offset.
    const panels = document.querySelectorAll('.shift-report .disclosure-body')
    await Promise.allSettled(Array.from(panels).flatMap(panel => panel.getAnimations().map(animation => animation.finished)))
    const links = document.querySelectorAll<HTMLAnchorElement>('.shift-report a[href]')
    Array.from(links).find(link => link.href === saved.href && link.getAttribute('aria-label') === saved.label)?.focus({ preventScroll: true })
    if (Number.isFinite(saved.y)) window.scrollTo(0, saved.y)
  } catch { /* A missing or stale return context should not block the report. */ }
}
watch([from, to, machine, attempt], async (_, __, onCleanup) => {
  syncUrl()
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  failed.value = false
  loading.value = !invalidRange.value
  if (invalidRange.value) { report.value = null; return }
  try {
    const result = await getShiftReport(from.value, to.value, machine.value, controller.signal)
    if (controller.signal.aborted) return
    lastReport = { filters: filterKey.value, data: result }
    report.value = result
    available.value = result.available
    loading.value = false
    await restorePosition()
  } catch {
    if (controller.signal.aborted) return
    report.value = null
    failed.value = true
    loading.value = false
  }
}, { immediate: true })
function restored(event: PageTransitionEvent) { if (event.persisted) attempt.value++ }
onMounted(() => window.addEventListener('pageshow', restored))
onBeforeUnmount(() => window.removeEventListener('pageshow', restored))
</script>

<template>
  <div class="shift-report" @click.capture="rememberLink">
    <header class="report-heading">
      <div><h1>Отчёт по сменам</h1>
        <p class="muted">
          <span v-if="!invalidRange && report">Смен: {{ report.totals.shift_count }} · Станков: {{ report.machines.length }}</span>
          <span v-if="loading && report" class="loading-hint" role="status"> · Обновляем данные…</span>
        </p>
      </div>
      <div class="filters" role="group" aria-label="Фильтры отчёта">
        <button type="button" class="text-button reset-filters" :disabled="!filtersActive" @click="reset">Сбросить фильтры</button>
        <ReportPeriodPicker :selected="selectedPeriod" :from="from" :to="to" :first-day="available.date_from"
          :last-day="available.date_to" @select="selectPeriod" />
        <div class="machine-filter"><span class="sr-only">Станок</span>
          <ChoicePicker :choices="machineOptions" :value="machine" :display="machine || 'Все станки'"
            :label="'Станок: ' + (machine || 'Все станки')" group-label="Станки" @select="machine = $event" />
        </div>
        <ReportDownload class="period-download" :build="exportPeriod"
          :disabled="loading || !totals?.shift_count" />
      </div>
    </header>

    <p v-if="invalidRange" class="error-banner" role="alert">Дата окончания должна быть не раньше даты начала.</p>
    <div v-else-if="failed" class="error-banner" role="alert">
      Не удалось загрузить отчёт. <button class="text-button" @click="attempt++">Повторить</button>
    </div>
    <DashboardSkeleton v-else-if="loading && !report" page="report" />
    <section v-else-if="!totals?.shift_count" class="surface empty">
      <h2>За этот период смен нет</h2>
    </section>
    <template v-else-if="report && totals && periodMetrics">
      <ReportPeriodChart :totals="totals" :shifts="report.shifts" :downtime="duration(totals.downtime_seconds)" />
      <section aria-label="Производственные показатели">
        <ShiftOverview :shift="periodMetrics">
          <template #period-formulas><PeriodCalculations :totals="totals" :metrics="periodMetrics" /></template>
        </ShiftOverview>
      </section>
      <ReportShiftTable :shifts="report.shifts" :sort="sort" :direction="direction" @sort="changeSort">
        <aside v-if="partial.length" class="coverage" aria-label="Неполные данные">
          <RadioTower class="icon" aria-hidden="true" />
          <div><strong>Неполные данные</strong>
            <p><span v-for="(shift, i) in partial" :key="shift.machine_id + shift.shift_id">
              {{ i ? ' · ' : '' }}<a :href="reportOverviewUrl(shift)">{{ shift.shift_id }}</a> — {{ duration(shift.missing_seconds) }} без связи</span>.
              Выпуск и выполнение плана известны частично.</p>
          </div>
        </aside>
      </ReportShiftTable>
      <section v-if="report.machines.length > 1" class="surface section">
        <DisclosurePanel v-model:open="compareOpen" label="Сравнение станков" button-class="section-toggle">
          <div class="compare-scroll">
            <table class="comparison" :style="{ minWidth: (report.machines.length + 1) * 5 + 'rem' }" aria-label="Показатели станков за выбранный период">
              <thead><tr>
                <th scope="col">Показатель</th>
                <th v-for="item in report.machines" :key="item.machine_id" scope="col">
                  <button class="machine-link" :aria-label="'Показать отчёт по ' + item.machine_id" @click="machine = item.machine_id">
                    {{ item.machine_id }}<ChevronRight aria-hidden="true" />
                  </button>
                  <span class="compare-product">{{ item.products.join(', ') }}</span>
                </th>
              </tr></thead>
              <tbody>
                <tr v-for="rate in comparisonRates" :key="rate.key" :class="{ 'oee-row': rate.key === 'oee' }">
                  <th scope="row">{{ rate.label }}</th>
                  <td v-for="item in report.machines" :key="item.machine_id">
                    <div class="compare-rate"><strong>{{ ratio(item[rate.key]) }}</strong>
                      <span v-if="item[rate.key] !== null" class="compare-track" aria-hidden="true">
                        <i :style="{ width: Math.min(100, Math.max(0, (item[rate.key] ?? 0) * 100)) + '%' }" />
                      </span>
                    </div>
                  </td>
                </tr>
                <tr><th scope="row">Простой</th>
                  <td v-for="item in report.machines" :key="item.machine_id">{{ duration(item.downtime_seconds) }}</td>
                </tr>
                <tr><th scope="row">Без связи</th>
                  <td v-for="item in report.machines" :key="item.machine_id">
                    <span :class="{ 'signal-gap': item.missing_seconds > 0 }">
                      <RadioTower v-if="item.missing_seconds > 0" aria-hidden="true" />{{ duration(item.missing_seconds) }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </DisclosurePanel>
      </section>
      <section class="surface section" aria-labelledby="report-reasons-title">
        <h2 id="report-reasons-title">Простой по причинам</h2>
        <div class="reason-machines">
        <MachineDowntime v-for="group in machineReasons" :key="group.machine.machine_id" :machine="group.machine.machine_id"
          :product="group.machine.products.join(', ')" :total-seconds="group.machine.downtime_seconds">
          <div v-for="reason in group.reasons" :key="reason.key" class="reason-group">
            <DowntimeReasonRow :category="reason.category" :seconds="reason.seconds" :scale-seconds="reasonScale"
              :expanded="reason.stops.length ? selectedReason === reason.key : null"
              v-bind="reason.stops.length ? { 'aria-controls': 'report-' + reason.key,
                onClick: () => { selectedReason = selectedReason === reason.key ? null : reason.key } } : {}" />
            <div v-if="reason.stops.length" :id="'report-' + reason.key" class="disclosure-body"
              :data-open="selectedReason === reason.key" :inert="selectedReason !== reason.key" :aria-hidden="selectedReason !== reason.key">
            <div class="disclosure-clip"><ul class="stop-items">
              <li v-for="stop in reason.stops" :key="stop.machine_id + stop.shift_id + stop.record_id">
                <a :href="reportOverviewUrl(stop, stop.record_id)">{{ stop.record_id }}</a>
                <span>{{ date(stop.start) }} · {{ range(stop.start, stop.end) }}</span>
                <b>{{ minutes(stop.duration_seconds) }} мин</b>
              </li>
            </ul></div></div>
          </div>
        </MachineDowntime>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.shift-report { display: grid; gap: var(--panel-gap); min-width: 0; container: report / inline-size; }
.report-heading { display: flex; flex-wrap: wrap; align-items: end; justify-content: space-between; gap: 12px 24px; }
.report-heading p { margin-block-start: 4px; min-block-size: 1.5em; }
.filters { display: flex; flex-wrap: wrap; align-items: start; gap: 8px; max-width: 100%; }
.filters :deep(.shift-trigger), .filters .reset-filters { min-height: var(--button-height); }
.reset-filters { justify-self: start; text-align: start; }
.reset-filters:disabled { visibility: hidden; }
.machine-filter { width: 150px; max-width: 100%; min-width: 0; }
.machine-filter :deep(.shift-picker) { width: 100%; min-width: 0; }
.machine-filter :deep(.picker-panel) { width: 100%; }
.section, .empty { padding: var(--panel-pad-y) var(--panel-pad-x); }
.coverage { display: flex; align-items: baseline; gap: 10px; margin-block-end: 16px; padding: 10px 14px; color: light-dark(#704b18, #edc58a); background: light-dark(#fcf5e8, #352e27); border-radius: 9px; }
.coverage .icon { align-self: flex-start; margin-block-start: 2px; }
.coverage > div { display: flex; align-items: baseline; flex-wrap: wrap; gap: 2px 12px; }
.coverage strong { font-weight: 600; }
.coverage a { color: inherit; font-weight: 600; }
.empty { display: grid; justify-items: start; gap: 12px; }
.section :deep(.section-toggle) { justify-content: space-between; width: 100%; min-height: 36px; border-radius: 8px; font-size: var(--text-section); font-weight: 600; }
.section :deep(.section-toggle > .icon) { box-sizing: content-box; padding: 6px; border-radius: 50%; background: var(--canvas); }
.section :deep(.disclosure-content) { padding-top: 12px; }
.compare-scroll { overflow-x: auto; }
.comparison { width: 100%; table-layout: fixed; border-spacing: 0; font-variant-numeric: tabular-nums; }
.comparison :is(th, td) { text-align: start; padding: 10px clamp(8px, 1.5cqi, 20px); }
.comparison thead th { vertical-align: middle; background: var(--canvas); color: var(--muted); font-size: var(--text-label); font-weight: 500; }
.comparison thead th:first-child { width: 26%; border-radius: 10px 0 0 10px; }
.comparison thead th:last-child { border-radius: 0 10px 10px 0; }
.machine-link { display: inline-flex; align-items: center; gap: 5px; padding: 3px 7px; background: var(--surface); color: var(--ink); border: 1px solid var(--line); border-radius: 7px; font-size: var(--text-body); font-weight: 650; white-space: nowrap; }
.machine-link svg, .signal-gap svg { width: 14px; height: 14px; flex: none; }
.machine-link:is(:hover, :focus-visible) { color: var(--accent); border-color: var(--accent); }
.compare-product { margin-inline-start: 8px; overflow-wrap: anywhere; }
.comparison tbody th { font-size: var(--text-body); font-weight: 500; }
.comparison tbody td { font-weight: 560; }
.comparison tbody tr + tr > * { border-block-start: 1px solid var(--line); }
.compare-rate { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 14px; }
.compare-rate strong { min-width: 7ch; font-weight: 600; }
.oee-row strong { font-size: 1.25rem; letter-spacing: -.035em; }
.compare-track { width: clamp(60px, 10cqi, 150px); height: 5px; background: var(--line); border-radius: 4px; overflow: hidden; }
.compare-track i { display: block; height: 100%; background: #8b918b; border-radius: inherit; }
.oee-row .compare-track i { background: var(--accent); }
.signal-gap { display: inline-flex; align-items: center; gap: 5px; padding: 2px 7px; border-radius: 6px; color: light-dark(#78501b, #edc58a); background: light-dark(#fcf5e8, #443923); }
@container report (max-width: 580px) {
  .comparison :is(th, td) { padding: 9px 4px; }
  .comparison thead th:first-child { width: 32%; }
  .machine-link { gap: 2px; padding-inline: 4px; }
  .machine-link svg { width: 11px; }
  .compare-product { display: block; margin: 4px 0 0; }
  .compare-rate { flex-direction: column; align-items: start; }
  .compare-rate strong { min-width: 0; }
  .oee-row strong { font-size: 1rem; }
  .compare-track { width: min(100%, 64px); }
  .signal-gap { padding: 2px 4px; }
}
.reason-machines { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 340px), 1fr)); gap: 14px; margin-top: 16px; align-items: start; }
.stop-items { list-style: none; margin: 4px 6px 8px; padding: 0 10px; border-inline-start: 2px solid var(--line); }
.stop-items li { display: grid; grid-template-columns: auto 1fr auto; align-items: baseline; gap: 4px 10px; padding-block: 7px; }
.stop-items li + li { border-top: 1px solid var(--line); }
.stop-items b { white-space: nowrap; font-weight: 560; }
.stop-items a { color: var(--accent); font-weight: 600; text-underline-offset: 3px; }
.stop-items span { color: var(--muted); }
@container machine-causes (max-width: 370px) {
  .stop-items li { grid-template-columns: 1fr auto; }
  .stop-items li span { grid-row: 2; grid-column: 1 / -1; font-size: var(--text-label); }
}
@container report (max-width: 480px) {
  .filters { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); width: 100%; }
  .period-filter { grid-column: 1; grid-row: 1; }
  .machine-filter { justify-self: end; }
  .period-download { grid-column: 2; grid-row: 1; justify-self: end; }
}
</style>
