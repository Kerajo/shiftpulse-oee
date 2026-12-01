<script setup lang="ts">
import { computed, useId } from 'vue'
import type { ShiftSummary } from '../api'
import { minutes, number, percent } from '../format'
import DisclosurePanel from './DisclosurePanel.vue'
import ShiftCalculations from './ShiftCalculations.vue'

export interface PeriodSummary {
  produced: number; good: number; rejected: number; target_good: number; shortfall: number
  availability: number | null; performance: number | null; quality: number | null; oee: number | null
}
const props = defineProps<{
  shift: ShiftSummary | PeriodSummary
  live?: { produced: number; availability: number | null; performance: number | null }
  replay?: boolean
}>()
const singleShift = computed(() => 'ideal_cycle_s' in props.shift ? props.shift : null)
const period = computed(() => singleShift.value === null)
const periodPanelId = 'period-formulas-' + useId()
// Для одной смены сервер считает OEE по данным shifts.source: доступность × производительность × качество.
// Во время прогона ждём сводку ОТК, чтобы узнать долю годных изделий.
const oee = computed(() => props.live ? null : props.shift.oee)
const factors = computed(() => [
  { label: 'Доступность', value: props.live ? props.live.availability : props.shift.availability },
  { label: 'Производительность', value: props.live ? props.live.performance : props.shift.performance },
  { label: 'Качество', value: props.live ? null : props.shift.quality },
])
// Выполнение плана смены = (выпуск − брак) из shifts.source.quality ÷ цель из shifts.source.shift.target_good.
const planRatio = computed(() => !props.live && props.shift.target_good > 0 ? props.shift.good / props.shift.target_good : null)
function percentageOfTrack(value: number) {
  return Math.max(0, Math.min(1, value)) * 100
}
</script>

<template>
  <div class="overview shift-overview" :class="{ 'replay-overview': replay || period, 'period-overview': period }">
    <p v-if="!live && singleShift?.missing_seconds" class="coverage-note">Без связи {{ minutes(singleShift.missing_seconds) }} мин.
      Покрытие смены — {{ percent(singleShift.coverage) }}.
      Выпуск, выполнение плана и OEE показаны по зарегистрированным данным.</p>
    <div class="overview-grid">
      <section class="metric efficiency-panel" aria-labelledby="efficiency-heading">
        <h2 id="efficiency-heading">Эффективность<span class="long-label"> оборудования</span></h2>
        <div class="efficiency-body">
          <div class="gauge">
            <svg viewBox="0 0 140 89" role="img" :aria-label="oee !== null ? 'OEE ' + percent(oee) : live ? 'OEE ожидает данных ОТК' : 'Нет данных для OEE'">
              <defs>
                <pattern id="oee-remainder" patternUnits="userSpaceOnUse" width="5" height="5" patternTransform="rotate(36)">
                  <rect width="5" height="5" fill="light-dark(var(--canvas), var(--chart-fill))" />
                  <rect width="2" height="5" fill="light-dark(var(--line), var(--chart-stripe))" />
                </pattern>
              </defs>
              <path class="arc" d="M8 70 A62 62 0 0 1 132 70" stroke="url(#oee-remainder)" />
              <path v-if="oee !== null" class="arc" d="M8 70 A62 62 0 0 1 132 70" pathLength="100" stroke="var(--signal)"
                :stroke-dasharray="`${percentageOfTrack(oee)} 100`" />
              <text x="70" y="70" text-anchor="middle" class="gauge-value" font-size="30">{{ oee === null ? '—' : number(oee * 100) }}<tspan v-if="oee !== null" font-size=".59em">%</tspan></text>
              <text x="70" y="86" text-anchor="middle" class="gauge-caption">OEE</text>
            </svg>
          </div>
          <dl v-auto-animate class="factors">
            <div v-for="factor in factors" :key="factor.label">
              <dt>{{ factor.label }}</dt><dd>{{ factor.value === null ? '—' : percent(factor.value) }}</dd>
              <span class="factor-track" aria-hidden="true"><i v-if="factor.value !== null" :style="{ inlineSize: percentageOfTrack(factor.value) + '%' }" /></span>
            </div>
          </dl>
        </div>
        <p v-if="live" class="quality-pending">Качество и OEE появятся после сводки ОТК.</p>
        <div v-else class="calculation">
          <DisclosurePanel label="Формулы и исходные данные" :body-target="period ? '#' + periodPanelId : undefined">
            <ShiftCalculations v-if="singleShift" :shift="singleShift" />
            <slot v-else name="period-formulas" />
          </DisclosurePanel>
        </div>
      </section>

      <section v-auto-animate class="metric plan-panel" aria-labelledby="production-heading">
        <h2 id="production-heading">Выполнение плана</h2>
        <p v-if="planRatio !== null" :key="percent(planRatio)" class="metric-reading">{{ number(planRatio * 100) }}<small>%</small></p>
        <p v-else-if="live && shift.target_good" class="metric-reading">—</p>
        <p v-else class="no-plan">План выпуска не задан</p>
        <div v-if="planRatio !== null" class="plan-track" aria-hidden="true">
          <i :style="{ width: percentageOfTrack(planRatio) + '%' }" />
        </div>
        <p v-if="live && shift.target_good" class="plan-quantity">Цель — <b>{{ number(shift.target_good) }} годных шт.</b> Итог после ОТК.</p>
        <p v-else-if="!live" class="plan-quantity"><b>{{ number(shift.good) }}</b> годных<span v-if="planRatio !== null"> из <b>{{ number(shift.target_good) }}</b> шт.</span></p>
        <p v-if="planRatio !== null" class="plan-balance">{{ shift.shortfall < 0 ? 'Сверх плана' : 'До плана' }} <b>{{ number(Math.abs(shift.shortfall)) }} шт.</b></p>
      </section>

      <section class="metric output-panel" aria-labelledby="output-heading">
        <div v-auto-animate class="output-total">
          <h2 id="output-heading">{{ period ? 'Выпуск за период' : 'Выпуск за смену' }}</h2>
          <p class="metric-reading">{{ number(live?.produced ?? shift.produced) }}<small>шт.</small></p>
        </div>
        <div v-if="live || shift.produced" class="output-composition" :class="{ 'awaiting-quality': live }" aria-hidden="true"><i v-if="!live" :style="{ inlineSize: percentageOfTrack(shift.good / shift.produced) + '%' }" /></div>
        <dl v-auto-animate class="output-totals">
          <div><dt>Годные</dt><dd>{{ live ? '—' : number(shift.good) }} <small v-if="!live">шт.</small></dd></div>
          <div><dt>Брак</dt><dd>{{ live ? '—' : number(shift.rejected) }} <small v-if="!live">шт.</small></dd></div>
        </dl>
      </section>
    </div>
    <div v-if="period" :id="periodPanelId" class="period-formulas" />
  </div>
</template>

<style scoped>
.coverage-note { padding: 10px 14px; margin-bottom: 12px; border-radius: 9px; background: light-dark(#f2eafa, #392f46); }
.overview.replay-overview { margin-bottom: 0; }
.period-formulas :deep(.disclosure-content) { padding-top: var(--panel-gap); }
.quality-pending { padding-block: 8px; border-top: 1px solid var(--line); color: var(--muted); }
.replay-overview .output-totals > div { display: grid; gap: 2px; }
.replay-overview .output-totals dt { font-size: var(--text-body); }
.replay-overview .output-totals dd { font-size: 1.375rem; line-height: 1.15; }
.replay-overview .factors dd { font-size: 1rem; }
.overview {
  --signal: light-dark(#e34943, var(--accent));
  --metric-gap: 8px;
  --metric-number: 2.25rem;
  --gauge-width: 144px;
  --rule-height: 6px;
  container: overview / inline-size;
  margin-bottom: var(--panel-gap, 12px);
}
.overview-grid { display: grid; grid-template-columns: minmax(0, 1.37fr) minmax(0, 1fr) minmax(0, .95fr); gap: var(--panel-gap, 12px); }
.metric { min-width: 0; background: var(--surface); border: 1px solid var(--line); border-radius: 16px; padding: var(--panel-pad-y, 14px) var(--panel-pad-x, 19px); font-size: var(--text-body, .875rem); }
.metric h2 { color: var(--ink); font-size: var(--text-section, 1.125rem); font-weight: 600; letter-spacing: -.02em; line-height: 1.25; }
.efficiency-panel { padding-bottom: 0; }
.efficiency-body { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-block: var(--metric-gap); }
.gauge { position: relative; width: var(--gauge-width); max-width: 40%; flex: none; }
.gauge svg { width: 100%; display: block; }
.arc { stroke-width: 14px; fill: none; }
.gauge-value { fill: var(--ink); font-weight: 600; letter-spacing: -.035em; }
.gauge-caption { fill: var(--muted); font-size: 10px; font-weight: 600; letter-spacing: .06em; }
.factors { flex: 1; max-width: 290px; display: grid; gap: 4px; }
.factors > div { display: flex; align-items: baseline; justify-content: space-between; gap: 6px; }
.factors dt, .factors dd { font-size: var(--text-body); line-height: 1.4; }
.factors dt { color: var(--muted); }
.factors dd { font-weight: 610; white-space: nowrap; }
.calculation { border-top: 1px solid var(--line); }
.calculation :deep(.disclosure-toggle) { width: 100%; min-height: 32px; justify-content: space-between; color: var(--muted); font-size: var(--text-label, .75rem); line-height: 1.4; }
.calculation :deep(.disclosure-toggle:focus-visible) { outline-offset: -2px; }
.period-overview .calculation :deep(.disclosure-toggle) { padding-inline: 6px; border-radius: 5px; }
.period-overview .calculation :deep(.disclosure-toggle[aria-expanded=true]) { color: var(--ink); background: light-dark(#f8f7f5, #303638); }
.calculation :deep(.disclosure-body) { margin-inline: -8px; }
.metric-reading { margin-top: var(--metric-gap); color: var(--ink); font-size: var(--metric-number); line-height: 1.1; font-weight: 560; letter-spacing: -.035em; }
.metric-reading small { margin-left: .2em; font-size: .48em; font-weight: 500; color: var(--muted); letter-spacing: normal; }
.plan-track { margin-block: var(--metric-gap); height: var(--rule-height); background: light-dark(#f4ded9, #493033); border-radius: 12px; overflow: hidden; }
.plan-track i { display: block; height: 100%; background: var(--signal); border-radius: inherit; }
.plan-quantity, .no-plan { font-size: inherit; line-height: 1.5; color: var(--muted); }
.plan-quantity b { font-weight: 600; color: var(--ink); }
.no-plan { margin-block: 12px; }
.output-totals { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 18px; margin-top: var(--metric-gap); padding-top: calc(var(--metric-gap) + var(--rule-height) - 1px); border-top: 1px solid var(--line); }
.output-totals > div { display: flex; flex-wrap: wrap; align-items: baseline; gap: 1px 6px; }
.output-totals dt, .output-totals small { color: var(--muted); font-size: var(--text-label, .75rem); font-weight: 450; }
.output-totals dt, .output-totals dd { line-height: 1.5; }
.output-totals dd { font-weight: 620; white-space: nowrap; }
.shift-overview .factors > div { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 3px 8px; }
.shift-overview .factors { gap: 7px; }
.shift-overview .factors dd { text-align: end; }
.factor-track, .output-composition { display: block; overflow: hidden; border-radius: 8px; }
.factor-track { grid-column: 1 / -1; height: 3px; background: var(--canvas); }
.factor-track i { display: block; height: 100%; border-radius: inherit; background: light-dark(#a3aca9, #a19b96); }
.output-composition { height: var(--rule-height); margin-block: var(--metric-gap); background: var(--stop); }
.output-composition i { display: block; height: 100%; background: light-dark(#608773, #87bca1); }
.output-composition.awaiting-quality { background: var(--line); }
.shift-overview .output-totals { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; padding: 0; margin: 0; border: 0; }
.shift-overview .output-totals > div { display: grid; gap: 2px; }
.shift-overview .output-totals dt { display: inline-flex; align-items: center; gap: 6px; }
.shift-overview .output-totals dt::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: light-dark(#608773, #83bda5); }
.shift-overview .output-totals > div:nth-child(2) dt::before { background: var(--stop); }
.shift-overview .output-totals dd { font-size: 1.2rem; line-height: 1.2; }
.plan-balance { margin-top: 3px; font-size: var(--text-label); color: var(--muted); }
.plan-balance b { font-weight: 600; color: var(--ink); }
@media (min-width: 1100px) and (min-height: 830px) {
  .overview { --metric-gap: 11px; --metric-number: 2.5rem; --gauge-width: 164px; }
  .calculation :deep(.disclosure-toggle) { min-height: 36px; }
  .factors { gap: 5px; }
}
@container overview (width > 660px) {
  /* The title, readings and toggle set the shared card height. Formulas get their own row. */
  .overview-grid { row-gap: 0; }
  .efficiency-panel {
    grid-column: 1; grid-row: 1 / 5; display: grid; grid-template-rows: subgrid;
    border-block-end: 0; outline: 1px solid var(--line); outline-offset: -1px;
  }
  .calculation { display: contents; }
  .calculation :deep(.disclosure-toggle) { border-top: 1px solid var(--line); }
  .plan-panel, .output-panel { grid-row: 1 / 4; }
  .plan-panel { grid-column: 2; display: flex; flex-direction: column; }
  .output-panel { grid-column: 3; }
  .plan-panel :is(.metric-reading, .no-plan) { flex: 1; align-content: center; }
}
@container overview (width > 840px) {
  .output-panel, .output-total { display: flex; flex-direction: column; }
  .output-total, .output-total .metric-reading { flex: 1; }
  .output-total .metric-reading { align-content: center; }
}
@container overview (max-width: 950px) {
  .overview-grid { grid-template-columns: minmax(0, 1.42fr) minmax(0, 1fr) minmax(0, 1fr); }
  .metric { padding-inline: 14px; }
  .efficiency-body { gap: 9px; }
  .gauge { width: 124px; }
  .output-totals { gap: 10px; }
}
@container overview (max-width: 840px) {
  .overview-grid { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .output-panel { grid-column: 1 / -1; display: flex; align-items: center; gap: 20px; padding-block: 12px; }
  .output-total { display: flex; gap: 12px; align-items: baseline; }
  .output-total .metric-reading { margin: 0; font-size: 2rem; }
  .output-totals { margin: 0 0 0 auto; padding: 0; gap: 15px; border: 0; }
  .output-totals > div { display: grid; gap: 3px; }
}
@container overview (660px < width <= 840px) {
  .output-panel { grid-row: 5; margin-block-start: var(--panel-gap, 12px); }
  .output-composition { flex: 1; }
}
@container overview (max-width: 660px) {
  .overview-grid { gap: 8px; }
  .metric { padding: 12px; }
  .efficiency-panel { grid-column: 1 / -1; padding-bottom: 0; }
  .output-panel, .output-total { display: block; grid-column: auto; }
  .metric-reading, .output-total .metric-reading { margin-top: 8px; font-size: 1.875rem; }
  .output-totals { margin-top: 8px; padding-top: 6px; border-top: 1px solid var(--line); gap: 4px 12px; }
  .output-totals > div { display: flex; gap: 1px 4px; }
}
@container overview (max-width: 350px) {
  .gauge { width: 98px; }
  .factors > div { flex-wrap: wrap; gap: 0 4px; }
}
@container overview (max-width: 425px) {
  .shift-overview .overview-grid { grid-template-columns: minmax(0, 1fr); }
  .shift-overview :is(.plan-panel, .output-panel) h2 { min-height: auto; }
  .shift-overview .output-totals { grid-template-columns: repeat(2, auto); justify-content: start; gap: 26px; }
}
@container overview (max-width: 385px) {
  .shift-overview .efficiency-body { flex-direction: column; align-items: stretch; }
  .shift-overview .gauge { align-self: center; width: 128px; max-width: 100%; }
  .shift-overview .factors { max-width: none; }
}
@container overview (max-width: 410px) {
  .plan-panel h2, .output-panel h2 { min-height: 2.5em; }
}
@media (forced-colors: active) {
  .arc { stroke: GrayText; }
  .arc:last-child { stroke: Highlight; }
  .plan-track { border: 1px solid CanvasText; }
  .plan-track i { background: Highlight; forced-color-adjust: none; }
}
</style>
