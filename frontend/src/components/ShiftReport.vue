<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ChevronDown, ChevronRight, RadioTower } from '@lucide/vue'
import { reportOverviewUrl } from '../api'
import { date, minutes, percent, range } from '../format'
import { getShiftReport, type ShiftReportData } from '../reportApi'
import PeriodCalculations from './PeriodCalculations.vue'
import DisclosurePanel from './DisclosurePanel.vue'
import ChoicePicker from './ChoicePicker.vue'
import ShiftOverview, { type PeriodSummary } from './ShiftOverview.vue'
import ReasonLabel from './ReasonLabel.vue'
import ReportPeriodChart from './ReportPeriodChart.vue'
import ReportShiftTable, { type ReportSort, type SortDirection } from './ReportShiftTable.vue'

const query = new URLSearchParams(location.search)
const from = ref(query.get('from') || '')
const to = ref(query.get('to') || '')
const machine = ref(query.get('machine_id') || '')
const keys: ReportSort[] = ['shift_id', 'start', 'oee', 'plan_ratio', 'downtime_seconds']
const initialSort = query.get('sort') as ReportSort
const sort = ref<ReportSort>(keys.includes(initialSort) ? initialSort : 'start')
const direction = ref<SortDirection>(query.get('dir') === 'asc' ? 'asc' : 'desc')
const report = ref<ShiftReportData | null>(null)
const available = ref<ShiftReportData['available']>({ machine_ids: [], date_from: null, date_to: null })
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
const machineReasons = computed(() => {
  const data = report.value
  if (!data) return []
  const categories = [...data.reasons].sort((a, b) => b.duration_seconds - a.duration_seconds)
  return data.machines.map(machine => {
    const rows = categories.map(({ category, stops }) => {
      const records = stops.filter(stop => stop.machine_id === machine.machine_id)
      return { category, key: machine.machine_id + '-' + category, stops: records,
        seconds: records.reduce((sum, stop) => sum + stop.duration_seconds, 0) }
    })
    return { machine, reasons: rows }
  })
})
const reasonScale = computed(() => Math.max(1, ...machineReasons.value.map(group => group.machine.downtime_seconds)))
const compareOpen = ref(false)
const selectedReason = ref<string | null>(null)
const period = computed(() => {
  const start = new Date((from.value || available.value.date_from) + 'T12:00:00Z')
  const end = new Date((to.value || available.value.date_to) + 'T12:00:00Z')
  const formatter = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeZone: 'UTC' })
  if (from.value && !to.value && Number.isFinite(+start)) return 'С ' + formatter.format(start)
  if (!from.value && to.value && Number.isFinite(+end)) return 'По ' + formatter.format(end)
  if (!Number.isFinite(+start) || !Number.isFinite(+end) || start > end) return ''
  return formatter.formatRange(start, end)
})
const ratio = (value: number | null) => value === null ? '—' : percent(value)
const comparisonRates = [
  { key: 'oee', label: 'OEE' },
  { key: 'plan_ratio', label: 'Выполнение плана' },
] as const
function duration(seconds: number) {
  const hours = Math.floor(seconds / 3600)
  const rest = seconds % 3600
  return hours ? hours + ' ч' + (rest ? ' ' + minutes(rest) + ' мин' : '') : minutes(rest) + ' мин'
}

function syncUrl() {
  const url = new URL(location.href)
  const values = { from: from.value, to: to.value, machine_id: machine.value,
    sort: sort.value === 'start' ? '' : sort.value, dir: direction.value === 'asc' ? 'asc' : '' }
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
  from.value = ''; to.value = ''; machine.value = ''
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
        <p v-if="!invalidRange && period" class="muted">{{ period }}
          <span v-if="report && !loading"> · Смен: {{ report.totals.shift_count }} · Станков: {{ report.machines.length }}</span>
        </p>
      </div>
      <div class="filters" role="group" aria-label="Фильтры отчёта">
        <label>Дата начала<input v-model="from" type="date" :aria-invalid="invalidRange" /></label>
        <label>Дата окончания<input v-model="to" type="date" :aria-invalid="invalidRange" /></label>
        <div class="machine-filter"><span>Станок</span>
          <ChoicePicker :choices="machineOptions" :value="machine" :display="machine || 'Все станки'"
            :label="'Станок: ' + (machine || 'Все станки')" group-label="Станки" @select="machine = $event" />
        </div>
        <button v-if="filtersActive && (!report || loading || report.totals.shift_count)" class="text-button" @click="reset">Сбросить фильтры</button>
      </div>
    </header>

    <p v-if="invalidRange" class="error-banner" role="alert">Дата окончания должна быть не раньше даты начала.</p>
    <div v-else-if="failed" class="error-banner" role="alert">
      Не удалось загрузить отчёт. <button class="text-button" @click="attempt++">Повторить</button>
    </div>
    <div v-else-if="loading" class="surface loading-story" role="status" aria-busy="true" aria-label="Загружаем отчёт">
      <span class="skeleton" aria-hidden="true"></span><span class="skeleton" aria-hidden="true"></span>
    </div>
    <section v-else-if="!totals?.shift_count" class="surface empty">
      <h2>За этот период смен нет</h2><button v-if="filtersActive" class="button secondary" @click="reset">Сбросить фильтры</button>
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
        <article v-for="group in machineReasons" :key="group.machine.machine_id" class="machine-reasons" :aria-label="group.machine.machine_id">
          <header>
            <div><h3>{{ group.machine.machine_id }}</h3><span class="reason-products">{{ group.machine.products.join(', ') }}</span></div>
            <p class="reason-total">{{ minutes(group.machine.downtime_seconds) }} <small>мин</small></p>
          </header>
          <div v-for="reason in group.reasons" :key="reason.key" class="reason-group">
            <component :is="reason.stops.length ? 'button' : 'div'" class="reason-toggle" :class="{ 'awaiting-review': reason.category === 'unclassified' && reason.seconds > 0 }"
              v-bind="reason.stops.length ? { type: 'button', 'aria-expanded': selectedReason === reason.key,
                'aria-controls': 'report-' + reason.key, onClick: () => { selectedReason = selectedReason === reason.key ? null : reason.key } } : {}">
              <ReasonLabel :category="reason.category" />
              <span class="reason-track" aria-hidden="true"><i :style="{ width: 100 * reason.seconds / reasonScale + '%' }" /></span>
              <strong>{{ minutes(reason.seconds) }} <small>мин</small></strong>
              <ChevronDown v-if="reason.stops.length" class="reason-chevron" aria-hidden="true" />
            </component>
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
        </article>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.shift-report { display: grid; gap: var(--panel-gap); min-width: 0; container: report / inline-size; }
.report-heading { display: flex; flex-wrap: wrap; align-items: end; justify-content: space-between; gap: 12px 24px; }
.report-heading p { margin-block-start: 4px; }
.filters { display: flex; flex-wrap: wrap; align-items: end; gap: 8px; }
.filters label, .machine-filter { display: grid; gap: 3px; font-size: var(--text-label); color: var(--muted); }
.machine-filter { width: 150px; max-width: 100%; min-width: 0; }
.machine-filter :deep(.shift-picker) { width: 100%; min-width: 0; }
.machine-filter :deep(.picker-panel) { width: 100%; }
.machine-filter :deep(.shift-trigger) { min-height: 36px; }
.filters input, .filters select { min-width: 0; max-width: 100%; padding: 7px 9px; min-height: 36px; color: var(--ink); background: white; border: 1px solid var(--line); border-radius: 8px; font: inherit; font-size: var(--text-body); }
.section, .empty { padding: var(--panel-pad-y) var(--panel-pad-x); }
.loading-story { display: grid; grid-template-columns: 1fr 2fr; gap: 28px; min-height: 278px; align-items: center; padding: 24px var(--panel-pad-x); }
.skeleton { display: block; height: 80px; border-radius: 8px; background: var(--canvas); }
.coverage { display: flex; align-items: baseline; gap: 10px; margin-block-end: 16px; padding: 10px 14px; color: #704b18; background: #fcf5e8; border-radius: 9px; }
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
.machine-link { display: inline-flex; align-items: center; gap: 5px; padding: 3px 7px; background: white; color: var(--ink); border: 1px solid var(--line); border-radius: 7px; font-size: var(--text-body); font-weight: 650; white-space: nowrap; }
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
.signal-gap { display: inline-flex; align-items: center; gap: 5px; padding: 2px 7px; border-radius: 6px; color: #78501b; background: #fcf5e8; }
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
.machine-reasons { min-width: 0; border: 1px solid var(--line); border-radius: 13px; padding: 0 8px 6px; container: machine-causes / inline-size; }
.machine-reasons header { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin: 0 -8px 5px; padding: 12px 15px; border-radius: 12px 12px 0 0; background: var(--canvas); }
.machine-reasons h3 { font-size: 1rem; }
.reason-products, .reason-total small, .reason-toggle small { color: var(--muted); font-size: var(--text-label); font-weight: 500; letter-spacing: normal; }
.reason-total { font-size: 1.5rem; font-weight: 600; letter-spacing: -.04em; white-space: nowrap; }
.reason-toggle { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(16px, 1fr) minmax(7ch, max-content) 14px; align-items: center; width: 100%; min-height: 39px; padding: 5px 7px; gap: 8px; border: 0; border-radius: 7px; background: transparent; color: inherit; font: inherit; text-align: start; }
.reason-toggle strong { text-align: end; font-weight: 600; white-space: nowrap; }
div.reason-toggle { color: var(--muted); }
.reason-chevron { width: 14px; height: 14px; color: var(--muted); }
.reason-toggle[aria-expanded=true] .reason-chevron { transform: rotate(180deg); }
@media (prefers-reduced-motion: no-preference) { .reason-chevron { transition: transform var(--motion-fast) var(--motion-ease); } }
button.reason-toggle:is(:hover, :focus-visible, [aria-expanded=true]) { background: var(--canvas); }
.awaiting-review .reason-track i { background: var(--accent); }
.stop-items { list-style: none; margin: 4px 6px 8px; padding: 0 10px; border-inline-start: 2px solid var(--line); }
.stop-items li { display: grid; grid-template-columns: auto 1fr auto; align-items: baseline; gap: 4px 10px; padding-block: 7px; }
.stop-items li + li { border-top: 1px solid var(--line); }
.stop-items b { white-space: nowrap; font-weight: 560; }
.stop-items a { color: var(--accent); font-weight: 600; text-underline-offset: 3px; }
.stop-items span { color: var(--muted); }
@container machine-causes (max-width: 370px) {
  .reason-toggle { grid-template-columns: minmax(0, 1fr) auto 14px; gap: 5px; }
  .reason-toggle .reason-track { display: none; }
  .stop-items li { grid-template-columns: 1fr auto; }
  .stop-items li span { grid-row: 2; grid-column: 1 / -1; font-size: var(--text-label); }
}
@container report (max-width: 480px) {
  .filters { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); width: 100%; }
  .loading-story { min-height: 420px; grid-template-columns: 1fr; }
}
</style>
