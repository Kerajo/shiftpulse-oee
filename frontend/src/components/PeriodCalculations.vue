<script setup lang="ts">
import { computed } from 'vue'
import { minutes, number, percent } from '../format'
import type { ReportMetrics } from '../reportApi'
import type { PeriodSummary } from './ShiftOverview.vue'

const props = defineProps<{ totals: ReportMetrics; metrics: PeriodSummary }>()
// Отчёт суммирует план смен из shifts.source без перерывов. Для полосы времени возвращаем минуты без связи, исключённые из расчёта доступности.
const planned = computed(() => props.totals.observed_planned_seconds + props.totals.missing_seconds)
const segments = computed(() => [
  { key: 'run', label: 'Время работы', seconds: props.totals.run_seconds },
  { key: 'stop', label: 'Простой', seconds: props.totals.downtime_seconds },
  { key: 'missing', label: 'Без связи', seconds: props.totals.missing_seconds },
].filter(item => item.key !== 'missing' || item.seconds > 0))
const times = computed(() => [{ key: 'plan', label: 'Плановое время', seconds: planned.value }, ...segments.value])
const ratio = (value: number | null) => value === null ? '—' : percent(value)
const factors = computed(() => {
  const { totals, metrics } = props
  return [
    {
      label: 'Доступность', value: metrics.availability,
      numerator: totals.run_seconds, denominator: totals.observed_planned_seconds,
      description: 'Время работы ÷ плановое время с известным состоянием.',
      empty: 'Нет планового времени с известным состоянием.',
    },
    {
      label: 'Производительность', value: metrics.performance,
      numerator: totals.ideal_produced_seconds, denominator: totals.run_seconds,
      description: `Время выпуска по нормативу ÷ время работы. Разница — ${minutes(totals.performance_loss_seconds)} мин.`,
      empty: 'Время работы не зарегистрировано.',
    },
    {
      label: 'Качество', value: metrics.quality,
      numerator: totals.ideal_good_seconds, denominator: totals.ideal_produced_seconds,
      description: `Нормативное время годных изделий ÷ нормативное время всего выпуска. На брак — ${minutes(totals.quality_loss_seconds)} мин.`,
      empty: 'Выпуск не зарегистрирован.',
    },
  ]
})
</script>

<template>
  <section class="surface period-calculations" aria-label="Формулы и исходные данные">
    <h2>Распределение планового времени</h2>
    <div class="time-band" aria-hidden="true">
      <i v-for="item in segments" :key="item.key" :class="item.key"
        :style="{ width: (planned ? 100 * item.seconds / planned : 0) + '%' }" />
    </div>
    <div class="times">
      <section v-for="item in times" :key="item.key" class="time-card">
        <h3><i v-if="item.key !== 'plan'" class="swatch" :class="item.key" aria-hidden="true"></i>{{ item.label }}</h3>
        <strong>{{ minutes(item.seconds) }} <small>мин</small></strong>
        <p>{{ number(item.seconds) }} с · {{ number(item.seconds / 3600) }} ч</p>
      </section>
    </div>
    <h2>Расчёт OEE</h2>
    <div class="factors">
      <section v-for="(factor, index) in factors" :key="factor.label" class="factor">
        <span v-if="index > 0" class="operator" aria-hidden="true">×</span>
        <h3>{{ factor.label }}</h3><strong>{{ ratio(factor.value) }}</strong>
        <p>{{ factor.description }}</p>
        <div class="equation">
          <template v-if="factor.denominator">{{ minutes(factor.numerator) }} мин ÷ {{ minutes(factor.denominator) }} мин</template>
          <template v-else>{{ factor.empty }}</template>
        </div>
      </section>
      <section class="factor result">
        <span class="operator" aria-hidden="true">≈</span>
        <h3>Итоговый OEE</h3><strong>{{ ratio(metrics.oee) }}</strong>
        <p>Доступность × производительность × качество.</p>
        <div v-if="metrics.availability !== null && metrics.performance !== null && metrics.quality !== null" class="equation">{{ percent(metrics.availability) }} × {{ percent(metrics.performance) }} × {{ percent(metrics.quality) }}</div>
      </section>
    </div>
  </section>
</template>

<style scoped>
.period-calculations { container: period-calculations / inline-size; padding: var(--panel-pad-y) var(--panel-pad-x); }
.period-calculations h2 { font-size: var(--text-section); }
.period-calculations h3 { color: var(--muted); font-size: var(--text-body); font-weight: 520; }
.time-band { display: flex; height: 9px; margin: 14px 0 12px; overflow: hidden; border-radius: 5px; background: var(--canvas); }
.time-band i + i { box-shadow: inset 1px 0 var(--surface); }
.run { background: var(--run); }
.stop { background: var(--stop); }
.missing { background: repeating-linear-gradient(135deg,light-dark(#eeedea, #303638) 0 3px,light-dark(#aaa79f, #666d70) 3px 4px); }
.times { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,160px),1fr)); gap: 10px; margin-bottom: 21px; }
.time-card, .factor { min-width: 0; border: 1px solid var(--line); border-radius: 12px; background: var(--surface); }
.time-card { padding: 12px 16px; }
.time-card h3 { display: flex; align-items: center; gap: 6px; }
.swatch { width: 10px; height: 10px; border-radius: 3px; }
.time-card strong, .factor strong { display: block; margin: 5px 0; line-height: 1.18; font-weight: 570; letter-spacing: -.035em; }
.time-card strong { font-size: clamp(1.35rem,2.1cqi,1.85rem); }
.time-card small, .time-card p { color: var(--muted); font-size: var(--text-label); font-weight: 450; letter-spacing: normal; }
.factors { display: grid; grid-template-columns: repeat(4,minmax(0,1fr)); gap: 18px; margin: 12px 0 4px; }
.factor { display: flex; flex-direction: column; position: relative; padding: clamp(14px,1.45cqi,20px); }
.factor strong { font-size: clamp(1.6rem,2.5cqi,2.15rem); }
.factor p { flex: 1; margin: 6px 0 12px; font-size: var(--text-body); line-height: 1.45; }
.equation { border-top: 1px solid var(--line); padding-top: 9px; font-weight: 550; font-size: .8125rem; }
.operator { position: absolute; inset-inline-start: -19px; top: 36px; width: 18px; text-align: center; color: var(--muted); }
.result { border-color: light-dark(#e0c6c3, #493033); }
.result strong { color: var(--accent); }
@container period-calculations (max-width: 880px) {
  .factors { grid-template-columns: repeat(2,minmax(0,1fr)); gap: 12px; }
  .operator { display: none; }
}
@container period-calculations (max-width: 560px) {
  .times { grid-template-columns: repeat(2,minmax(0,1fr)); }
  .time-card { padding: 10px; }
  .factors { grid-template-columns: 1fr; }
  .factor { display: grid; grid-template-columns: 1fr auto; gap: 6px 12px; align-items: baseline; }
  .factor strong { margin: 0; }
  .factor p, .equation { grid-column: 1 / -1; }
  .factor p { margin: 0 0 4px; }
}
</style>
