<script setup lang="ts">
import { computed } from 'vue'
import type { ShiftSummary } from '../api'
import { minutes, number, percent } from '../format'

const props = defineProps<{ shift: ShiftSummary }>()
const durations = computed(() => [
  { label: 'Плановое время', seconds: props.shift.planned_seconds },
  { label: 'Время работы', seconds: props.shift.run_seconds },
  { label: 'Простой', seconds: props.shift.downtime_seconds },
])
// В shifts.source.shift план уже исключает перерывы. Для доступности дополнительно вычитаем интервалы без связи.
const observedPlannedSeconds = computed(() => props.shift.planned_seconds - (props.shift.missing_seconds || 0))
// В shifts.source.shift норматив задан на цикл. На одно изделие приходится длительность цикла, делённая на число активных гнёзд.
const idealOutputSeconds = computed(() => props.shift.produced * props.shift.ideal_cycle_s / props.shift.active_cavities)
</script>

<template>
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
        <p>Станок работал {{ minutes(shift.run_seconds) }} из {{ minutes(observedPlannedSeconds) }} плановых минут{{ shift.missing_seconds ? ' с известным состоянием' : '' }}.</p>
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
</template>

<style scoped src="./calculation-tiles.css"></style>
