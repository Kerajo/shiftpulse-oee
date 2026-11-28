<script setup lang="ts">
import { computed } from 'vue'
import { ArrowDown, ArrowUp, ArrowUpDown, Check, ChevronRight, RadioTower } from '@lucide/vue'
import { reportOverviewUrl } from '../api'
import { date, minutes, percent } from '../format'
import type { ReportShift } from '../reportApi'

export type ReportSort = 'shift_id' | 'start' | 'oee' | 'plan_ratio' | 'downtime_seconds'
export type SortDirection = 'asc' | 'desc'

const props = defineProps<{ shifts: ReportShift[]; sort: ReportSort; direction: SortDirection }>()
const emit = defineEmits<{ sort: [key: ReportSort] }>()
const sortHeaders = { shift_id: 'Смена', start: 'Дата', oee: 'OEE', plan_ratio: 'Выполнение плана', downtime_seconds: 'Простой' } as const
const nameOrder = new Intl.Collator('ru', { numeric: true })
const valueHeaders = ['oee', 'plan_ratio', 'downtime_seconds'] as const
const shiftKey = (shift: ReportShift) => shift.machine_id + '/' + shift.shift_id
const ratio = (value: number | null) => value === null ? '—' : percent(value)
const ordered = computed(() => [...props.shifts].sort((a, b) => {
  const key = props.sort
  if (key === 'shift_id') return nameOrder.compare(a.shift_id, b.shift_id) * (props.direction === 'asc' ? 1 : -1) || a.machine_id.localeCompare(b.machine_id)
  const x = key === 'start' ? Date.parse(a.start) : a[key]
  const y = key === 'start' ? Date.parse(b.start) : b[key]
  if (x === null && y !== null) return 1
  if (y === null && x !== null) return -1
  const delta = x !== null && y !== null ? x - y : 0
  return delta * (props.direction === 'desc' ? -1 : 1) || a.shift_id.localeCompare(b.shift_id) || a.machine_id.localeCompare(b.machine_id)
}))
function ariaSort(key: ReportSort) {
  return props.sort === key ? props.direction === 'desc' ? 'descending' : 'ascending' : undefined
}
function sortIcon(key: ReportSort) {
  return props.sort === key ? props.direction === 'desc' ? ArrowDown : ArrowUp : ArrowUpDown
}
</script>

<template>
  <section class="surface report-table" aria-labelledby="report-shifts">
    <div class="table-title"><h2 id="report-shifts">Смены</h2><span>{{ shifts.length }}</span></div>
    <slot />
    <div class="mobile-sort">
      <label>Сортировать по
        <select aria-label="Сортировать по" :value="sort" @change="emit('sort', ($event.target as HTMLSelectElement).value as ReportSort)">
          <option v-for="(label, key) in sortHeaders" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <button type="button" :aria-label="direction === 'desc' ? 'По возрастанию' : 'По убыванию'" @click="emit('sort', sort)">
        <component :is="sortIcon(sort)" aria-hidden="true" />
      </button>
    </div>
    <table>
      <thead><tr>
        <th scope="col" :aria-sort="ariaSort('shift_id')"><button @click="emit('sort', 'shift_id')">Смена <component :is="sortIcon('shift_id')" /></button></th>
        <th scope="col" :aria-sort="ariaSort('start')"><button @click="emit('sort', 'start')">Дата <component :is="sortIcon('start')" /></button></th>
        <th scope="col">Станок</th>
        <th v-for="key in valueHeaders" :key="key" scope="col" :aria-sort="ariaSort(key)">
          <button @click="emit('sort', key)">{{ sortHeaders[key] }} <component :is="sortIcon(key)" /></button>
        </th>
      </tr></thead>
      <tbody>
        <tr v-for="shift in ordered" :key="shiftKey(shift)">
          <td class="identity">
            <a class="shift-link" :href="reportOverviewUrl(shift)" :aria-label="'Открыть смену ' + shift.shift_id">{{ shift.shift_id }}<ChevronRight aria-hidden="true" /></a>
            <span v-if="shift.missing_seconds" class="gap-label"><RadioTower aria-hidden="true" />Без связи · {{ minutes(shift.missing_seconds) }} мин</span>
          </td>
          <td class="shift-date"><time :datetime="shift.start">{{ date(shift.start) }}</time></td>
          <td class="machine">{{ shift.machine_id }}<span class="product">{{ shift.product }}</span></td>
          <td class="metric"><small>OEE</small><strong>{{ ratio(shift.oee) }}</strong></td>
          <td class="metric"><small>План</small>
            <div class="plan" :class="{ met: shift.plan_ratio !== null && shift.plan_ratio >= 1 }">
              <span v-if="shift.plan_ratio !== null" class="track" aria-hidden="true"><i :style="{ width: Math.min(100, Math.max(0, shift.plan_ratio * 100)) + '%' }" /></span>
              <span>{{ ratio(shift.plan_ratio) }}</span><Check v-if="shift.plan_ratio !== null && shift.plan_ratio >= 1" aria-hidden="true" />
            </div>
          </td>
          <td class="metric"><small>Простой</small>{{ minutes(shift.downtime_seconds) }} мин</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<style scoped>
.report-table { min-width: 0; padding: var(--panel-pad-y) var(--panel-pad-x); container: shift-table / inline-size; }
.table-title { display: flex; align-items: center; gap: 8px; margin-block-end: 14px; }
.table-title > span { border-radius: 6px; padding: 2px 7px; background: var(--canvas); color: var(--muted); font-size: var(--text-label); }
table { width: 100%; border-spacing: 0; font-variant-numeric: tabular-nums; }
th, td { text-align: start; padding: 9px clamp(6px, 1cqi, 16px); }
th { background: var(--canvas); font-size: var(--text-label); color: var(--muted); font-weight: 550; }
th:first-child { border-start-start-radius: 8px; border-end-start-radius: 8px; }
th:last-child { border-start-end-radius: 8px; border-end-end-radius: 8px; }
th button { display: inline-flex; align-items: center; gap: 4px; border: 0; padding: 2px 0; color: inherit; font: inherit; background: none; border-radius: 2px; }
th button:hover, th[aria-sort] button { color: var(--ink); }
th[aria-sort] svg { color: var(--accent); }
svg { width: 14px; height: 14px; flex: none; }
tbody tr + tr td { border-block-start: 1px solid var(--line); }
@media (hover: hover) { tbody tr:hover td { background: #fbfbfa; } }
.shift-link { display: inline-flex; align-items: center; gap: 7px; padding: 4px 8px; border-radius: 7px; background: var(--canvas); color: var(--ink); font-weight: 650; text-decoration: none; }
.shift-link svg { color: var(--muted); width: 12px; }
.shift-link:is(:hover, :focus-visible), .shift-link:is(:hover, :focus-visible) svg { color: var(--accent); background: var(--accent-tint); }
.gap-label { display: flex; align-items: center; gap: 4px; width: fit-content; margin-block-start: 4px; color: #805718; font-size: var(--text-label); }
.machine { font-weight: 550; }
.product { display: block; font-size: var(--text-label); font-weight: 400; color: var(--muted); }
.metric { white-space: nowrap; }
.metric strong { font-weight: 620; }
.plan { display: flex; align-items: center; gap: 8px; }
.track { display: block; width: clamp(36px, 5cqi, 78px); height: 5px; border-radius: 4px; overflow: hidden; background: var(--line); }
.track i { display: block; height: 100%; background: #939993; border-radius: inherit; }
.plan.met { color: var(--positive); font-weight: 600; }
.met .track i { background: var(--positive); }
.mobile-sort, .metric small { display: none; }
@container shift-table (max-width: 700px) {
  .mobile-sort { display: flex; align-items: end; gap: 6px; margin-block-end: 12px; }
  .mobile-sort label { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: var(--text-label); color: var(--muted); }
  .mobile-sort select, .mobile-sort button { min-height: 34px; border: 1px solid var(--line); border-radius: 7px; padding: 4px 8px; background: #fff; color: var(--ink); }
  .mobile-sort button { display: grid; place-items: center; }
  table, tbody { display: block; }
  thead { display: none; }
  tbody tr { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); align-items: start; gap: 8px 5px; padding: 14px 0; border-block-start: 1px solid var(--line); }
  tbody tr:last-child { padding-block-end: 0; }
  td, tbody tr + tr td { padding: 0; border: 0; }
  .identity { grid-column: span 2; }
  .shift-date { justify-self: end; text-align: end; color: var(--muted); font-size: var(--text-label); }
  .machine { grid-column: 1 / -1; display: flex; align-items: baseline; flex-wrap: wrap; gap: 8px; }
  .metric small { display: block; color: var(--muted); font-size: var(--text-label); }
  .plan { gap: 3px; }
  .track { display: none; }
}
</style>
