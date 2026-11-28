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
function scale(value: number) {
  return Math.min(1, Math.max(0, value)) * 100 + '%'
}
</script>

<template>
  <div class="overview">
    <div class="overview-grid">
      <section class="efficiency-panel" aria-labelledby="efficiency-heading">
        <h2 id="efficiency-heading">Эффективность оборудования</h2>
        <div class="efficiency-body">
          <div class="gauge" :style="{ '--fill': scale(shift.oee) }">
            <div class="gauge-centre">
              <span class="gauge-label">OEE</span>
              <strong class="gauge-value">{{ number(shift.oee * 100) }}<small>%</small></strong>
            </div>
          </div>
          <dl class="factors">
            <div v-for="factor in factors" :key="factor.label">
              <dt>{{ factor.label }}</dt>
              <dd>{{ percent(factor.value) }}</dd>
              <div class="factor-track" aria-hidden="true"><i :style="{ width: scale(factor.value) }" /></div>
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

      <section class="output-panel" aria-labelledby="production-heading">
        <h2 id="production-heading">Выполнение плана</h2>
        <div class="plan-reading">
          <div>
            <span class="plan-value">{{ number(shift.good) }}</span>
            <span class="plan-unit">годных из {{ number(shift.target_good) }} шт.</span>
          </div>
          <span v-if="planRatio !== null" class="plan-percent">{{ percent(planRatio) }}</span>
        </div>
        <div v-if="planRatio !== null" class="plan-track" aria-hidden="true"><span :style="{ width: scale(planRatio) }" /></div>
        <p v-else class="plan-no-target">План выпуска не задан</p>
        <dl class="output-totals">
          <div><dt>Выпущено</dt><dd>{{ number(shift.produced) }} <small>шт.</small></dd></div>
          <div><dt>Брак</dt><dd>{{ number(shift.rejected) }} <small>шт.</small></dd></div>
          <div><dt>{{ shift.shortfall < 0 ? 'Сверх плана' : 'Недовыпуск' }}</dt><dd :class="{ 'below-plan': shift.shortfall > 0 }">{{ number(Math.abs(shift.shortfall)) }} <small>шт.</small></dd></div>
        </dl>
      </section>
    </div>
  </div>
</template>

<style scoped>
.overview { container: overview / inline-size; margin-bottom: 18px; }
.overview-grid { display: grid; grid-template-columns: minmax(0, 1.03fr) minmax(0, 1fr); gap: 18px; }
.overview-grid:has(.calculation[open]) { align-items: start; }
.efficiency-panel, .output-panel { min-width: 0; border-radius: 10px; padding: 22px 24px 0; }
.efficiency-panel { --panel: #173c3a; color: #f7faf7; background: var(--panel); }
.output-panel { display: flex; flex-direction: column; color: #213a35; background: white; border: 1px solid #dce1dc; }
.overview h2 { margin: 0; font-size: 1.12rem; line-height: 1.3; font-weight: 650; letter-spacing: -.018em; }
.efficiency-body { display: grid; grid-template-columns: 7rem minmax(0, 1fr); gap: 25px; align-items: center; padding-block: 19px; }
.gauge { position: relative; display: grid; place-items: center; width: 100%; aspect-ratio: 1; border-radius: 50%; background: conic-gradient(from -90deg, #f9aa51 var(--fill), #3a5854 0); }
.gauge-centre { position: absolute; inset: 7px; display: flex; align-items: center; justify-content: center; flex-direction: column; gap: 3px; border-radius: 50%; background: var(--panel); }
.gauge-label { font-size: .7rem; letter-spacing: .075em; font-weight: 650; color: #c5dad4; }
.gauge-value { font-size: 2.18rem; font-weight: 630; line-height: 1.05; letter-spacing: -.035em; white-space: nowrap; }
.gauge-value small { margin-left: 2px; font-size: .97rem; font-weight: 500; }
.factors { display: grid; gap: 11px; }
.factors > div { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: baseline; gap: 4px 8px; }
.factors dt { color: #d5e3df; font-size: .82rem; line-height: 1.24; }
.factors dd { font-size: .86rem; font-weight: 650; line-height: 1.2; white-space: nowrap; }
.factor-track { grid-column: 1 / -1; overflow: hidden; height: 3px; border-radius: 1px; background: #3a5854; }
.factor-track i { display: block; height: 100%; background: #7eafa3; }
.calculation { border-top: 1px solid #43615c; }
.calculation summary { display: flex; align-items: center; justify-content: space-between; gap: 12px; min-height: 43px; width: 100%; color: #dae7e2; list-style: none; font-size: .81rem; cursor: pointer; }
.calculation summary::-webkit-details-marker { display: none; }
.calculation summary:hover { color: white; }
.calculation summary:focus-visible { outline: 2px solid #f9aa51; outline-offset: -2px; }
.calculation .icon { width: .9rem; height: .9rem; transform: rotate(90deg); }
.calculation[open] .icon { transform: rotate(-90deg); }
.calculation dl { display: grid; gap: 8px; padding: 2px 0 17px; }
.calculation dl > div { display: grid; grid-template-columns: minmax(100px, .78fr) minmax(0, 1.25fr); gap: 8px; font-size: .81rem; }
.calculation dl dt { color: #bdd3cc; }
.plan-reading { display: flex; justify-content: space-between; align-items: end; gap: 12px; margin: auto 0 10px; padding-top: 16px; }
.plan-reading > div { display: flex; flex-wrap: wrap; align-items: baseline; gap: 3px 8px; }
.plan-value { font-size: 2.65rem; font-weight: 610; line-height: 1.08; letter-spacing: -.04em; }
.plan-unit, .plan-no-target, .output-totals dt { color: #536861; font-size: .81rem; }
.plan-percent { margin-bottom: 2px; color: #14695f; font-size: .88rem; font-weight: 680; white-space: nowrap; }
.plan-track { overflow: hidden; height: 8px; border-radius: 2px; background: #e4ece6; }
.plan-track > span { display: block; height: 100%; background: #19776e; }
.output-totals { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); margin: 19px 0 16px; padding-top: 12px; border-top: 1px solid #dce1dc; }
.output-totals > div + div { border-inline-start: 1px solid #dce1dc; padding-inline-start: 12px; }
.output-totals dt { font-size: .77rem; line-height: 1.35; }
.output-totals dd { margin-top: 3px; font-size: 1.24rem; font-weight: 660; line-height: 1.2; }
.output-totals small { font-size: .75rem; font-weight: 500; }
.below-plan { color: #9e4b22; }
@container overview (max-width: 815px) {
  .overview-grid { gap: 12px; }
  .efficiency-panel, .output-panel { padding-inline: 16px; }
  .efficiency-body { grid-template-columns: 5.5rem minmax(0, 1fr); gap: 14px; }
  .gauge-value { font-size: 1.76rem; }
}
@container overview (max-width: 710px) {
  .overview-grid { grid-template-columns: 1fr; }
  .efficiency-panel, .output-panel { padding-top: 17px; }
  .efficiency-body { grid-template-columns: 6.7rem minmax(0, 1fr); gap: 22px; padding-block: 14px; }
  .gauge-value { font-size: 2rem; }
  .plan-reading { padding-top: 14px; }
}
@container overview (max-width: 370px) {
  .efficiency-body { grid-template-columns: 5.25rem minmax(0, 1fr); gap: 12px; }
  .gauge-value { font-size: 1.65rem; }
  .factors dt, .factors dd { font-size: .75rem; }
  .output-totals > div + div { padding-inline-start: 7px; }
  .plan-value { font-size: 2.1rem; }
  .calculation dl > div { grid-template-columns: 1fr; gap: 0; }
}
@media (forced-colors: active) {
  .efficiency-panel, .gauge, .plan-track, .factor-track { border: 1px solid CanvasText; }
}
</style>
