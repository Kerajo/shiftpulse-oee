<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChevronRight, CirclePause } from '@lucide/vue'
import { reportOverviewUrl } from '../api'
import { minutes, number, percent } from '../format'
import type { ReportMetrics, ReportShift } from '../reportApi'
import { orderShifts, highestRejectShifts } from '../reportPresentation'

const props = defineProps<{ totals: ReportMetrics; shifts: ReportShift[]; downtime: string }>()
const rows = computed(() => orderShifts(props.shifts, 'start', 'asc'))
const longest = computed(() => rows.value.reduce((value, row) => Math.max(value, row.downtime_seconds), 0))
// Средняя линия — сумма секунд STOP из shifts.source.intervals, делённая на число смен, включая смены без остановок.
// У средней длительности внизу другой знаменатель — число остановок.
const averageSeconds = computed(() => rows.value.length ? props.totals.downtime_seconds / rows.value.length : 0)
const peakRows = computed(() => rows.value.filter(row => row.downtime_seconds === longest.value))
// Доля брака за период — сумма брака ОТК из shifts.source.quality, делённая на суммарный выпуск в штуках.
// В рейтинге та же доля рассчитана отдельно для каждой смены.
const highestRejects = computed(() => highestRejectShifts(rows.value))
// Шаг шкалы подбираем в минутах так, чтобы на двух делениях поместился максимальный простой.
const interval = computed(() => {
  const step = Math.max(1, longest.value / 120)
  const scale = 10 ** Math.floor(Math.log10(step))
  return ([1, 2, 2.5, 4, 5, 10].find(n => n * scale >= step) ?? 10) * scale
})
const hasPeak = computed(() => longest.value > 0 && rows.value.some(row => row.downtime_seconds < longest.value))
const fillRevision = ref(0)
watch([() => rows.value.length, interval], ([count, scale], [previousCount, previousScale]) => {
  // При сужении выборки с прежней шкалой высота оставшихся столбцов не меняется.
  // Повторяем их обычную анимацию роста. При смене шкалы уже работает плавный переход высоты.
  if (count < previousCount && scale === previousScale) fillRevision.value++
})
function isPeak(row: ReportShift) { return hasPeak.value && row.downtime_seconds === longest.value }
function chartLinkLabel(row: ReportShift) {
  const gap = row.missing_seconds > 0 ? ' · часть смены без связи' : ''
  return `Открыть смену ${row.shift_id}, ${row.machine_id}. Простой ${minutes(row.downtime_seconds)} мин${gap}`
}
</script>

<template>
  <section class="period-story" aria-label="Основные показатели за период">
    <figure class="surface comparison" aria-label="Простой по сменам, в минутах">
      <figcaption>
        <h2>Простой по сменам</h2>
        <strong class="reading">{{ downtime }}</strong>
        <div class="chart-key">
          <span><i class="average-key"></i>Среднее · {{ minutes(averageSeconds) }} мин</span>
          <span v-if="hasPeak"><i class="peak-key"></i>Максимум<span v-if="peakRows.length === 1"> · {{ peakRows[0].shift_id }}</span></span>
        </div>
      </figcaption>
      <div class="plot">
        <div class="ticks" aria-hidden="true"><span>{{ number(interval * 2) }}</span><span>{{ number(interval) }}</span><span>0</span></div>
        <div class="chart-scroll">
          <div class="columns" :style="{ '--count': rows.length }">
            <span v-if="averageSeconds > 0" class="average-guide" aria-hidden="true" :style="{ top: 'calc(var(--height) * ' + (1 - averageSeconds / (interval * 120)) + ')' }"></span>
            <a v-for="row in rows" :key="row.machine_id + '/' + row.shift_id" :href="reportOverviewUrl(row)"
              :class="{ peak: isPeak(row) }" :aria-label="chartLinkLabel(row)" :title="chartLinkLabel(row)">
              <span class="bar-slot" aria-hidden="true"><span class="bar" :style="{ height: row.downtime_seconds / (interval * 120) * 100 + '%' }">
                <i :key="fillRevision" class="column-fill"></i><span class="value">{{ minutes(row.downtime_seconds) }}</span>
              </span></span>
              <span class="code" aria-hidden="true">{{ row.shift_id }}</span>
            </a>
          </div>
        </div>
      </div>
      <div class="card-foot">
        <div class="foot-main"><CirclePause aria-hidden="true"/><div><span>Остановок</span><b>{{ number(totals.stop_count) }}</b></div></div>
        <p v-if="totals.stop_count"><span>Средняя длительность</span><strong>{{ minutes(totals.downtime_seconds / totals.stop_count) }} мин</strong></p>
      </div>
    </figure>
    <section class="surface rejects" aria-labelledby="report-rejects">
      <header>
        <h2 id="report-rejects">Доля брака</h2>
        <strong class="reading">{{ totals.reject_ratio === null ? '—' : percent(totals.reject_ratio) }}</strong>
        <p>{{ totals.produced ? 'Забраковано ' + number(totals.rejected) + ' из ' + number(totals.produced) + ' шт.' : 'Выпуск за период не зарегистрирован.' }}</p>
      </header>
      <div v-if="highestRejects.length" class="reject-ranking">
        <h3>Смены с наибольшей долей брака</h3>
        <ul>
          <li v-for="row in highestRejects" :key="row.machine_id + '/' + row.shift_id">
            <a :href="reportOverviewUrl(row)" :aria-label="`Открыть смену ${row.shift_id}, ${row.machine_id}. Доля брака ${percent(row.reject_ratio)}`">
              <b>{{ row.shift_id }}</b><span>{{ row.machine_id }}</span>
              <i class="rank-meter" aria-hidden="true"><i :style="{ width: ((row.reject_ratio ?? 0) / (highestRejects[0]?.reject_ratio || 1)) * 100 + '%' }" /></i>
              <strong>{{ percent(row.reject_ratio) }}</strong><ChevronRight aria-hidden="true" />
            </a>
          </li>
        </ul>
      </div>
    </section>
  </section>
</template>

<style scoped>
.period-story { display: grid; grid-template-columns: minmax(0, 1.85fr) minmax(0, 1fr); gap: var(--panel-gap); }
.comparison, .rejects { margin: 0; padding: 20px var(--panel-pad-x) 14px; display: flex; flex-direction: column; }
.period-story h2 { font-size: var(--text-section); font-weight: 560; }
.comparison figcaption { display: flex; align-items: baseline; flex-wrap: wrap; justify-content: space-between; gap: 6px 14px; margin-bottom: 6px; }
.comparison h2 { flex-basis: 100%; }
.reading { display: block; font-size: clamp(2rem,3.5cqi,2.75rem); font-weight: 590; letter-spacing: -.04em; line-height: 1.12; }
.chart-key { display: flex; flex-wrap: wrap; justify-content: end; gap: 4px 14px; color: var(--muted); font-size: var(--text-label); }
.chart-key span { display: inline-flex; align-items: center; gap: 6px; }
.peak-key { width: 8px; height: 8px; border-radius: 50%; background: var(--accent); }
.average-key { width: 14px; border-top: 1px dashed #75716d; }
.average-guide { position: absolute; inset-inline: 0; border-top: 1px dashed light-dark(#99958e, #a4afbd); pointer-events: none; }
.card-foot { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 14px; margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--line); }
.foot-main { display: flex; align-items: center; gap: 10px; }
.foot-main svg { width: 32px; height: 32px; padding: 7px; stroke-width: 1.6; color: light-dark(#675c56, #b9c2c2); background: light-dark(#f5f3f1, #303638); border-radius: 9px; }
.foot-main div, .card-foot p { display: grid; gap: 1px; }
.foot-main span { font-size: var(--text-body); }
.foot-main b { font-size: 1.55rem; font-weight: 580; line-height: 1.15; letter-spacing: -.03em; }
.card-foot p { text-align: end; }
.card-foot p span { color: var(--muted); font-size: var(--text-label); }
.card-foot p strong { font-size: var(--text-body); font-weight: 500; }
.rejects { gap: 20px; justify-content: space-between; }
.rejects .reading { margin-block: 6px; }
.rejects header p, .reject-ranking a span { font-size: var(--text-body); color: var(--muted); }
.reject-ranking { border-top: 1px solid var(--line); padding-top: 12px; }
.reject-ranking h3 { margin-bottom: 4px; font-size: var(--text-body); font-weight: 550; }
.reject-ranking ul { list-style: none; padding: 0; }
.reject-ranking a { display: grid; grid-template-columns: auto 1fr auto 14px; align-items: center; gap: 10px; padding: 6px 4px; color: var(--ink); text-decoration: none; border-radius: 6px; font-variant-numeric: tabular-nums; }
.reject-ranking a b, .reject-ranking a strong { font-weight: 580; }
.reject-ranking svg { width: 14px; height: 14px; color: var(--muted); }
.reject-ranking li:first-child strong { color: var(--accent); }
.reject-ranking a:focus-visible { outline: 2px solid var(--accent); }
@media (hover: hover) { .reject-ranking a:hover { background: var(--canvas); } }
.plot { --height: 132px; --cap: 19px; display: grid; grid-template-columns: auto minmax(0, 1fr); column-gap: 9px; }
.ticks { margin-top: var(--cap); height: var(--height); display: flex; flex-direction: column; justify-content: space-between; text-align: end; color: var(--muted); font-size: var(--text-label); }
.ticks span { line-height: 0; }
.chart-scroll { min-width: 0; overflow-x: auto; overscroll-behavior-inline: contain; padding-block: var(--cap) 3px; scrollbar-width: thin; }
.columns { display: grid; grid-template-columns: repeat(var(--count), minmax(0, 1fr)); min-width: calc(var(--count) * 34px); position: relative; }
.columns::before { content: ''; pointer-events: none; position: absolute; inset: 0 0 auto; height: calc(var(--height) + 1px); border-block: 1px solid var(--line); background: linear-gradient(var(--line), var(--line)) center / 100% 1px no-repeat; }
.columns a { position: relative; color: var(--muted); min-width: 0; text-align: center; text-decoration: none; }
.bar-slot { height: var(--height); display: flex; align-items: end; justify-content: center; }
.bar { position: relative; width: min(72%, 44px); }
.column-fill { display: block; height: 100%; background: repeating-linear-gradient(135deg,var(--chart-fill) 0 4px,var(--chart-stripe) 4px 5.5px); border-radius: 6px 6px 2px 2px; }
.value { position: absolute; bottom: calc(100% + 3px); left: 50%; transform: translateX(-50%); padding: 1px 3px; background: var(--surface); border-radius: 3px; font-size: var(--text-label); font-variant-numeric: tabular-nums; line-height: 1; color: var(--ink); }
.code { display: block; padding-top: 7px; font-size: var(--text-label); }
.peak .column-fill { background: var(--accent); }
.columns a:focus-visible .bar { outline: 1px solid currentColor; }
@media (hover: hover) { .columns a:hover .column-fill { box-shadow: inset 0 0 0 1px currentColor; } }
.peak .value, .peak .code { color: var(--accent); font-weight: 650; }
.columns a:hover .code, .columns a:focus-visible .code { text-decoration: underline; color: var(--accent); }
.columns a:focus-visible { outline-offset: -2px; border-radius: 3px; }
.rank-meter { display: none; }
html[data-theme='dark'] .column-fill { background: linear-gradient(to top, #424142, #717072); border-radius: 7px 7px 2px 2px; }
html[data-theme='dark'] .peak .column-fill { background: linear-gradient(to top, #a34439, var(--accent)); }
html[data-theme='dark'] .peak .value { background: var(--accent); color: #201615; padding-inline: 6px; border-radius: 5px; }
html[data-theme='dark'] .reject-ranking { border: 0; padding: 0; }
html[data-theme='dark'] .reject-ranking h3 { margin-bottom: 9px; color: var(--muted); }
html[data-theme='dark'] .reject-ranking ul { display: grid; gap: 4px; }
html[data-theme='dark'] .reject-ranking a { grid-template-columns: auto auto minmax(0, 1fr) auto 14px; background: var(--inset); padding: 8px 10px; }
html[data-theme='dark'] .reject-ranking a:is(:hover, :focus-visible) { background: #343232; }
html[data-theme='dark'] .rank-meter { display: block; height: 4px; background: #393839; border-radius: 4px; overflow: hidden; }
.rank-meter i { display: block; height: 100%; background: var(--chart-stripe); border-radius: inherit; }
.reject-ranking li:first-child .rank-meter i { background: var(--accent); }
@container report (max-width: 760px) {
  .period-story { grid-template-columns: 1fr; }
  .rejects { display: grid; grid-template-columns: 1fr 1.3fr; align-items: start; }
  .reject-ranking { border-top: 0; border-inline-start: 1px solid var(--line); padding: 0 0 0 16px; }
}
@container report (max-width: 430px) {
  .comparison, .rejects { padding: 14px 12px; }
  .rejects { display: flex; }
  .reject-ranking { border-inline-start: 0; border-top: 1px solid var(--line); padding: 10px 0 0; }
  .chart-key { justify-content: start; }
  .foot-main svg { display: none; }
  .plot { --height: 88px; }
  .columns { min-width: calc(var(--count) * 28px); }
}
@media (forced-colors: active) {
  .column-fill { background: CanvasText; forced-color-adjust: none; }
  .peak .column-fill { background: Highlight; }
}
</style>
