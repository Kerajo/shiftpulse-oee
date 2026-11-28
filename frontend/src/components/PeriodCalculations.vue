<script setup lang="ts">
import { computed } from 'vue'
import { minutes, number, percent } from '../format'
import type { ReportMetrics } from '../reportApi'
import type { PeriodSummary } from './ShiftOverview.vue'

const props = defineProps<{ totals: ReportMetrics; metrics: PeriodSummary }>()
const planned = computed(() => props.totals.observed_planned_seconds + props.totals.missing_seconds)
const segments = computed(() => [
  { key: 'run', label: 'Время работы', seconds: props.totals.run_seconds },
  { key: 'stop', label: 'Простой', seconds: props.totals.downtime_seconds },
  { key: 'missing', label: 'Без связи', seconds: props.totals.missing_seconds },
].filter(item => item.key !== 'missing' || item.seconds > 0))
const times = computed(() => [{ key: 'plan', label: 'Плановое время', seconds: planned.value }, ...segments.value])
const ratio = (value: number | null) => value === null ? '—' : percent(value)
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
      <section class="factor">
        <h3>Доступность</h3><strong>{{ ratio(metrics.availability) }}</strong>
        <p>Время работы ÷ плановое время с известным состоянием.</p>
        <div v-if="totals.observed_planned_seconds" class="equation">{{ minutes(totals.run_seconds) }} мин ÷ {{ minutes(totals.observed_planned_seconds) }} мин</div>
        <div v-else class="equation">Нет планового времени с известным состоянием.</div>
      </section>
      <section class="factor">
        <span class="operator" aria-hidden="true">×</span>
        <h3>Производительность</h3><strong>{{ ratio(metrics.performance) }}</strong>
        <p>Время выпуска по нормативу ÷ время работы. Разница — {{ minutes(totals.performance_loss_seconds) }} мин.</p>
        <div v-if="totals.run_seconds" class="equation">{{ minutes(totals.ideal_produced_seconds) }} мин ÷ {{ minutes(totals.run_seconds) }} мин</div>
        <div v-else class="equation">Время работы не зарегистрировано.</div>
      </section>
      <section class="factor">
        <span class="operator" aria-hidden="true">×</span>
        <h3>Качество</h3><strong>{{ ratio(metrics.quality) }}</strong>
        <p>Нормативное время годных изделий ÷ нормативное время всего выпуска. На брак — {{ minutes(totals.quality_loss_seconds) }} мин.</p>
        <div v-if="totals.ideal_produced_seconds" class="equation">{{ minutes(totals.ideal_good_seconds) }} мин ÷ {{ minutes(totals.ideal_produced_seconds) }} мин</div>
        <div v-else class="equation">Выпуск не зарегистрирован.</div>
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
.time-band i + i { box-shadow: inset 1px 0 white; }
.run { background: var(--run); }
.stop { background: var(--stop); }
.missing { background: repeating-linear-gradient(135deg,#eeedea 0 3px,#aaa79f 3px 4px); }
.times { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,160px),1fr)); gap: 10px; margin-bottom: 21px; }
.time-card, .factor { min-width: 0; border: 1px solid var(--line); border-radius: 12px; background: white; }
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
.result { border-color: #e0c6c3; }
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
