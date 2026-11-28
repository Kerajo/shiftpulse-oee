<script setup lang="ts">
import { computed } from 'vue'
import { stateLabels, type RunEvent, type RunSnapshot, type ShiftSummary } from '../api'
import { minutes, number, percent, time } from '../format'
import UiIcon from './UiIcon.vue'

const props = defineProps<{ run: RunSnapshot | null; events: RunEvent[]; error: boolean; shift: ShiftSummary | null }>()
const newestFirst = computed(() => [...props.events].reverse())

function eventTitle(event: RunEvent) {
  if (event.type === 'state_changed') return event.state ? stateLabels[event.state] : 'Смена состояния'
  if (event.type === 'shift_finished') return 'Смена завершена'
  return event.cycle_no === undefined ? 'Цикл завершён' : `Цикл ${number(event.cycle_no)}`
}
</script>

<template>
  <section v-if="!run" class="surface empty-panel" aria-labelledby="no-run-heading">
    <UiIcon name="live" />
    <h2 id="no-run-heading">Ожидаем события эмулятора</h2>
    <p>Запустите эмулятор S01 по команде из README. Здесь автоматически появятся состояние станка, счётчики и лента событий.</p>
    <p v-if="error" class="text-error" role="status">Связь с API прервана. Повторяем подключение.</p>
  </section>
  <template v-else>
    <section class="surface live-summary" aria-label="Состояние прогона">
      <header class="section-heading">
        <div><h2>Станок {{ run.machine_id }}</h2><p class="muted">Смена {{ run.shift_id }} · UTC+05:00</p></div>
        <span v-if="run.finished" class="live-status"><UiIcon name="check" /> Прогон завершён</span>
        <span v-else class="live-status"><i v-if="run.state" class="state-dot" :class="run.state" />{{ run.state ? stateLabels[run.state] : 'До начала' }}</span>
      </header>
      <dl class="live-metrics">
        <div><dt>Время последнего события</dt><dd>{{ run.occurred_at ? time(run.occurred_at, true) : '—' }}</dd></div>
        <div><dt>Циклы</dt><dd>{{ number(run.cycles) }}</dd></div>
        <div><dt>Изготовлено</dt><dd>{{ number(run.produced) }} <small>шт.</small></dd></div>
        <div><dt>Простой</dt><dd>{{ minutes(run.downtime_seconds) }} <small>мин</small></dd></div>
      </dl>
      <p v-if="run.finished && shift" class="quality-summary">
        По сводке ОТК · годных {{ number(shift.good) }} шт. · брак {{ number(shift.rejected) }} шт. · OEE {{ percent(shift.oee) }}
      </p>
      <p v-if="error" class="text-error" role="status">Связь с API прервана. Показаны последние принятые данные.</p>
    </section>
    <section class="surface event-panel" aria-labelledby="event-heading">
      <header class="section-heading"><h2 id="event-heading">Лента событий</h2><p class="muted">Последние {{ newestFirst.length }}</p></header>
      <table v-if="newestFirst.length" class="data-table">
        <thead><tr><th scope="col">Время</th><th scope="col">Событие</th><th scope="col">Выпуск, шт.</th></tr></thead>
        <tbody>
          <tr v-for="event in newestFirst" :key="event.seq">
            <td><time :datetime="event.occurred_at">{{ time(event.occurred_at, true) }}</time></td>
            <td><i v-if="event.state" class="state-dot" :class="event.state" />{{ eventTitle(event) }}</td>
            <td>{{ event.type === 'cycle_completed' && event.produced !== undefined ? `+${number(event.produced)}` : '—' }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">Первое событие ещё не поступило.</p>
    </section>
  </template>
</template>
