<script setup lang="ts">
import { computed } from 'vue'
import type { ShiftSummary } from '../api'
import { minutes, number, percent } from '../format'
import UiIcon from './UiIcon.vue'

const props = defineProps<{ shift: ShiftSummary }>()
const factors = computed(() => [
  { label: 'Доступность', value: props.shift.availability },
  { label: 'Производительность', value: props.shift.performance },
  { label: 'Качество', value: props.shift.quality },
])
const planRatio = computed(() => props.shift.target_good > 0 ? props.shift.good / props.shift.target_good : null)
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
            <div class="gauge-reading">
              <strong>{{ number(shift.oee * 100) }}<small>%</small></strong>
              <span>OEE</span>
            </div>
          </div>
          <dl class="factors">
            <div v-for="factor in factors" :key="factor.label">
              <dt>{{ factor.label }}</dt><dd>{{ percent(factor.value) }}</dd>
            </div>
          </dl>
        </div>
        <details class="calculation">
          <summary>Формулы и исходные данные <UiIcon name="arrow" /></summary>
          <dl>
            <div><dt>Плановое время</dt><dd>{{ minutes(shift.planned_seconds) }} мин · {{ number(shift.planned_seconds) }} с</dd></div>
            <div><dt>Время работы</dt><dd>{{ minutes(shift.run_seconds) }} мин · {{ number(shift.run_seconds) }} с</dd></div>
            <div><dt>Простой</dt><dd>{{ minutes(shift.downtime_seconds) }} мин · {{ number(shift.downtime_seconds) }} с</dd></div>
            <div><dt>Доступность</dt><dd>{{ minutes(shift.run_seconds) }} мин ÷ {{ minutes(shift.planned_seconds) }} мин = {{ percent(shift.availability) }}</dd></div>
            <div><dt>Производительность</dt><dd>({{ number(shift.ideal_cycle_s) }} с/цикл ÷ {{ number(shift.active_cavities) }} шт./цикл) × {{ number(shift.produced) }} шт. ÷ {{ number(shift.run_seconds) }} с = {{ percent(shift.performance) }}</dd></div>
            <div><dt>Качество</dt><dd>{{ number(shift.good) }} годных ÷ {{ number(shift.produced) }} изготовленных = {{ percent(shift.quality) }}</dd></div>
            <div><dt>OEE</dt><dd>{{ percent(shift.availability) }} × {{ percent(shift.performance) }} × {{ percent(shift.quality) }} ≈ {{ percent(shift.oee) }}</dd></div>
          </dl>
        </details>
      </section>

      <section class="metric plan-panel" aria-labelledby="production-heading">
        <h2 id="production-heading">Выполнение плана</h2>
        <p v-if="planRatio !== null" class="metric-reading">{{ number(planRatio * 100) }}<small>%</small></p>
        <p v-else class="no-plan">План выпуска не задан</p>
        <div v-if="planRatio !== null" class="plan-track" aria-hidden="true">
          <i :style="{ width: percentageOfTrack(planRatio) + '%' }" />
        </div>
        <p class="plan-quantity"><b>{{ number(shift.good) }}</b> годных<span v-if="planRatio !== null"> из <b>{{ number(shift.target_good) }}</b> шт.</span></p>
      </section>

      <section class="metric output-panel" aria-labelledby="output-heading">
        <div class="output-total">
          <h2 id="output-heading">Выпуск за смену</h2>
          <p class="metric-reading">{{ number(shift.produced) }}<small>шт.</small></p>
        </div>
        <dl class="output-totals">
          <div><dt>Брак</dt><dd>{{ number(shift.rejected) }} <small>шт.</small></dd></div>
          <div><dt>{{ shift.shortfall < 0 ? 'Сверх плана' : 'Недовыпуск' }}</dt><dd>{{ number(Math.abs(shift.shortfall)) }} <small>шт.</small></dd></div>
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
.overview-grid { display: grid; grid-template-columns: minmax(0, 1.37fr) minmax(0, 1fr) minmax(0, .95fr); gap: var(--panel-gap, 12px); align-items: stretch; }
.overview-grid:has(.calculation[open]) { align-items: start; }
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
.calculation summary { min-height: 32px; display: flex; align-items: center; justify-content: space-between; gap: 6px; color: var(--muted); font-size: var(--text-label, .75rem); list-style: none; line-height: 1.4; cursor: pointer; }
.calculation summary::-webkit-details-marker { display: none; }
.calculation summary:hover { color: var(--accent); }
.calculation summary:focus-visible { outline-offset: -2px; }
.calculation .icon { width: .8rem; height: .8rem; transform: rotate(90deg); }
.calculation[open] .icon { transform: rotate(-90deg); }
.calculation dl { display: grid; gap: 7px; padding: 5px 0 16px; }
.calculation dl > div { display: grid; grid-template-columns: minmax(0, .9fr) minmax(0, 1.4fr); column-gap: 12px; overflow-wrap: anywhere; }
.calculation dt { color: var(--muted); font-size: var(--text-label, .75rem); }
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
  .calculation summary { min-height: 36px; }
  .factors { gap: 5px; }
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
  .calculation dl > div { grid-template-columns: 1fr; }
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
