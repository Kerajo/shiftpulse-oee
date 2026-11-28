<script setup lang="ts">
import { computed } from 'vue'
import type { ShiftSummary } from '../api'
import { minutes, number, percent } from '../format'
import DisclosurePanel from './DisclosurePanel.vue'

const props = defineProps<{ shift: ShiftSummary }>()
const durations = computed(() => [
  { label: 'Плановое время', seconds: props.shift.planned_seconds },
  { label: 'Время работы', seconds: props.shift.run_seconds },
  { label: 'Простой', seconds: props.shift.downtime_seconds },
])
const factors = computed(() => [
  { label: 'Доступность', value: props.shift.availability },
  { label: 'Производительность', value: props.shift.performance },
  { label: 'Качество', value: props.shift.quality },
])
const planRatio = computed(() => props.shift.target_good > 0 ? props.shift.good / props.shift.target_good : null)
const idealOutputSeconds = computed(() => props.shift.produced * props.shift.ideal_cycle_s / props.shift.active_cavities)
function percentageOfTrack(value: number) {
  return Math.max(0, Math.min(1, value)) * 100
}
</script>

<template>
  <div class="overview">
    <div class="overview-grid">
      <section class="metric efficiency-panel" aria-labelledby="efficiency-heading">
        <h2 id="efficiency-heading">Эффективность<span class="long-label"> оборудования</span></h2>
        <div class="efficiency-body">
          <div class="gauge">
            <svg viewBox="0 0 140 76" aria-hidden="true">
              <defs>
                <pattern id="oee-remainder" patternUnits="userSpaceOnUse" width="5" height="5" patternTransform="rotate(36)">
                  <rect width="5" height="5" fill="#f6f5f2" />
                  <rect width="2" height="5" fill="#dedbd5" />
                </pattern>
              </defs>
              <path class="arc" d="M8 70 A62 62 0 0 1 132 70" stroke="url(#oee-remainder)" />
              <path class="arc" d="M8 70 A62 62 0 0 1 132 70" pathLength="100" stroke="var(--signal)"
                :stroke-dasharray="`${percentageOfTrack(shift.oee)} 100`" />
            </svg>
            <div v-auto-animate class="gauge-reading">
              <strong :key="percent(shift.oee)">{{ number(shift.oee * 100) }}<small>%</small></strong>
              <span>OEE</span>
            </div>
          </div>
          <dl v-auto-animate class="factors">
            <div v-for="factor in factors" :key="factor.label + percent(factor.value)">
              <dt>{{ factor.label }}</dt><dd>{{ percent(factor.value) }}</dd>
            </div>
          </dl>
        </div>
        <div class="calculation">
          <DisclosurePanel label="Формулы и исходные данные">
            <div class="calculation-body">
              <div class="calculation-grid">
                <section v-for="duration in durations" :key="duration.label" class="calc-tile time-tile">
                  <h3>{{ duration.label }}</h3>
                  <p class="duration-values">
                    <strong>{{ minutes(duration.seconds) }} <small>мин</small></strong>
                    <span class="time-equivalents"><span>{{ number(duration.seconds) }} с</span> · <span>{{ number(duration.seconds / 3600) }} ч</span></span>
                  </p>
                </section>
                <section class="calc-tile">
                  <h3>Доступность</h3>
                  <strong>{{ percent(shift.availability) }}</strong>
                  <p>Станок работал {{ minutes(shift.run_seconds) }} из {{ minutes(shift.planned_seconds) }} плановых минут.</p>
                </section>
                <section class="calc-tile">
                  <h3>Качество</h3>
                  <strong>{{ percent(shift.quality) }}</strong>
                  <p v-if="shift.produced">Годных изделий — {{ number(shift.good) }} из {{ number(shift.produced) }} выпущенных.</p>
                  <p v-else>За смену не выпущено ни одного изделия.</p>
                </section>
                <section class="calc-tile wide-tile">
                  <header><h3>Производительность</h3><strong>{{ percent(shift.performance) }}</strong></header>
                  <div>
                    <p>По нормативу за {{ number(shift.ideal_cycle_s) }} с станок выпускает {{ number(shift.active_cavities) }} шт.
                      На {{ number(shift.produced) }} шт. требуется {{ minutes(idealOutputSeconds) }} мин.</p>
                    <p v-if="shift.run_seconds" class="equation">{{ minutes(idealOutputSeconds) }} мин по нормативу ÷ {{ minutes(shift.run_seconds) }} мин работы ≈ {{ percent(shift.performance) }}</p>
                    <p v-else>За смену станок не работал.</p>
                  </div>
                </section>
                <section class="calc-tile wide-tile oee-result">
                  <header><h3>Итоговый OEE</h3><strong>{{ percent(shift.oee) }}</strong></header>
                  <div>
                    <p>Доступность × производительность × качество</p>
                    <p class="equation">{{ percent(shift.availability) }} × {{ percent(shift.performance) }} × {{ percent(shift.quality) }} ≈ {{ percent(shift.oee) }}</p>
                  </div>
                </section>
              </div>
            </div>
          </DisclosurePanel>
        </div>
      </section>

      <section v-auto-animate class="metric plan-panel" aria-labelledby="production-heading">
        <h2 id="production-heading">Выполнение плана</h2>
        <p v-if="planRatio !== null" :key="percent(planRatio)" class="metric-reading">{{ number(planRatio * 100) }}<small>%</small></p>
        <p v-else class="no-plan">План выпуска не задан</p>
        <div v-if="planRatio !== null" class="plan-track" aria-hidden="true">
          <i :style="{ width: percentageOfTrack(planRatio) + '%' }" />
        </div>
        <p :key="shift.good + '/' + shift.target_good" class="plan-quantity"><b>{{ number(shift.good) }}</b> годных<span v-if="planRatio !== null"> из <b>{{ number(shift.target_good) }}</b> шт.</span></p>
      </section>

      <section class="metric output-panel" aria-labelledby="output-heading">
        <div v-auto-animate class="output-total">
          <h2 id="output-heading">Выпуск за смену</h2>
          <p :key="shift.produced" class="metric-reading">{{ number(shift.produced) }}<small>шт.</small></p>
        </div>
        <dl v-auto-animate class="output-totals">
          <div :key="'rejected-' + shift.rejected"><dt>Брак</dt><dd>{{ number(shift.rejected) }} <small>шт.</small></dd></div>
          <div :key="'shortfall-' + shift.shortfall"><dt>{{ shift.shortfall < 0 ? 'Сверх плана' : 'Недовыпуск' }}</dt><dd>{{ number(Math.abs(shift.shortfall)) }} <small>шт.</small></dd></div>
        </dl>
      </section>
    </div>
  </div>
</template>

<style scoped>
.overview {
  --signal: #e34943;
  --metric-gap: 8px;
  --metric-number: 2.25rem;
  --gauge-width: 128px;
  --gauge-number: 1.875rem;
  --rule-height: 6px;
  container: overview / inline-size;
  margin-bottom: var(--panel-gap, 12px);
}
.overview-grid { display: grid; grid-template-columns: minmax(0, 1.37fr) minmax(0, 1fr) minmax(0, .95fr); gap: var(--panel-gap, 12px); }
.metric { min-width: 0; background: #fff; border: 1px solid var(--line); border-radius: 16px; padding: var(--panel-pad-y, 14px) var(--panel-pad-x, 19px); font-size: var(--text-body, .875rem); }
.metric h2 { color: var(--ink); font-size: var(--text-section, 1.125rem); font-weight: 600; letter-spacing: -.02em; line-height: 1.25; }
.efficiency-panel { padding-bottom: 0; }
.efficiency-body { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-block: var(--metric-gap); }
.gauge { position: relative; width: var(--gauge-width); max-width: 40%; flex: none; }
.gauge svg { width: 100%; display: block; }
.arc { stroke-width: 14px; fill: none; }
.gauge-reading { position: absolute; inset: auto 0 1.5%; display: grid; justify-items: center; gap: 2px; }
.gauge-reading strong { font-size: var(--gauge-number); font-weight: 600; line-height: 1; letter-spacing: -.035em; }
.gauge-reading small { font-size: .59em; font-weight: 510; }
.gauge-reading span { font-size: var(--text-micro, .625rem); font-weight: 600; line-height: 1.2; color: var(--muted); letter-spacing: .06em; }
.factors { flex: 1; max-width: 290px; display: grid; gap: 4px; }
.factors > div { display: flex; align-items: baseline; justify-content: space-between; gap: 6px; }
.factors dt, .factors dd { line-height: 1.4; }
.factors dt { color: var(--muted); font-size: var(--text-label, .75rem); }
.factors dd { font-weight: 610; white-space: nowrap; }
.calculation { border-top: 1px solid var(--line); }
.calculation :deep(.disclosure-toggle) { width: 100%; min-height: 32px; justify-content: space-between; color: var(--muted); font-size: var(--text-label, .75rem); line-height: 1.4; }
.calculation :deep(.disclosure-toggle:focus-visible) { outline-offset: -2px; }
.calculation :deep(.disclosure-body) { margin-inline: -8px; }
.calculation-body { container: calculation / inline-size; padding: 8px 8px 20px; }
.calculation-grid {
  display: grid; grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: clamp(12px, 2.6cqi, 16px);
}
.calc-tile {
  font-size: .8125rem;
  grid-column: span 3; display: flex; flex-direction: column;
  min-width: 0; padding: clamp(16px, 3.5cqi, 22px);
  border: 1px solid var(--line); border-radius: 16px;
  background: #fff;
  box-shadow: 0 2px 6px -3px rgb(34 35 33 / 6%);
}
.calc-tile h3 { color: var(--muted); font-size: inherit; line-height: 1.4; font-weight: 520; }
.calc-tile p { line-height: 1.55; }
.calc-tile strong {
  display: block; margin-block: 6px 0; font-size: clamp(1.75rem, 6cqi, 2.25rem);
  line-height: 1.1; font-weight: 560; letter-spacing: -.035em;
}
.calc-tile > p:not(.duration-values) { margin-top: auto; padding-top: 20px; }
.time-tile { grid-column: span 2; }
.duration-values { flex: 1; display: flex; flex-direction: column; }
.duration-values small, .time-equivalents { font-size: var(--text-label); font-weight: 450; color: var(--muted); letter-spacing: normal; }
.time-equivalents { display: block; margin-top: auto; padding-top: 22px; }
.time-equivalents span { white-space: nowrap; }
.wide-tile { grid-column: 1 / -1; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.8fr); align-items: start; gap: 22px; }
.equation { margin-top: 10px; font-weight: 550; }
.oee-result strong { color: var(--accent); }
@container calculation (max-width: 460px) {
  .wide-tile { grid-template-columns: 1fr; gap: 16px; }
}
@container calculation (max-width: 400px) {
  .calc-tile { grid-column: 1 / -1; }
  .duration-values { flex-direction: row; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 4px 12px; }
  .time-equivalents { margin: 0; padding: 0; }
}
.metric-reading { margin-top: var(--metric-gap); color: var(--ink); font-size: var(--metric-number); line-height: 1.1; font-weight: 560; letter-spacing: -.035em; }
.metric-reading small { margin-left: .2em; font-size: .48em; font-weight: 500; color: var(--muted); letter-spacing: normal; }
.plan-track { margin-block: var(--metric-gap); height: var(--rule-height); background: #f4ded9; border-radius: 12px; overflow: hidden; }
.plan-track i { display: block; height: 100%; background: var(--signal); border-radius: inherit; }
.plan-quantity, .no-plan { font-size: inherit; line-height: 1.5; color: var(--muted); }
.plan-quantity b { font-weight: 600; color: var(--ink); }
.no-plan { margin-block: 12px; }
.output-totals { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 18px; margin-top: var(--metric-gap); padding-top: calc(var(--metric-gap) + var(--rule-height) - 1px); border-top: 1px solid var(--line); }
.output-totals > div { display: flex; flex-wrap: wrap; align-items: baseline; gap: 1px 6px; }
.output-totals dt, .output-totals small { color: var(--muted); font-size: var(--text-label, .75rem); font-weight: 450; }
.output-totals dt, .output-totals dd { line-height: 1.5; }
.output-totals dd { font-weight: 620; white-space: nowrap; }
@media (min-width: 1100px) and (min-height: 830px) {
  .overview { --metric-gap: 11px; --metric-number: 2.5rem; --gauge-width: 146px; --gauge-number: 2.125rem; }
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
  .plan-panel { grid-column: 2; }
  .output-panel { grid-column: 3; }
}
@container overview (max-width: 950px) {
  .overview-grid { grid-template-columns: minmax(0, 1.42fr) minmax(0, 1fr) minmax(0, 1fr); }
  .metric { padding-inline: 14px; }
  .efficiency-body { gap: 9px; }
  .gauge { width: 110px; --gauge-number: 1.625rem; }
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
  .gauge { width: 88px; --gauge-number: 1.375rem; }
  .factors > div { flex-wrap: wrap; gap: 0 4px; }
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
@media (prefers-reduced-motion: no-preference) {
  .plan-track i { transition: width var(--motion-panel) var(--motion-ease); }
  .arc[stroke-dasharray] { transition: stroke-dasharray var(--motion-panel) var(--motion-ease); }
}
</style>
