<script lang="ts">
import type { Category } from '../api'
export interface StopJournalRow {
  id: string
  start: string
  end?: string | null
  durationSeconds?: number | null
  category?: Category
  cause?: string
  status?: string
}
</script>

<script setup lang="ts">
import { minutes, range, time } from '../format'
import { arrivalsOnly } from '../motion'
import JournalPanel from './JournalPanel.vue'
import UiIcon from './UiIcon.vue'
import ReasonLabel from './ReasonLabel.vue'

defineProps<{
  headingId: string
  rows: StopJournalRow[]
  selected?: string | null
  emptyText: string
}>()
const emit = defineEmits<{ select: [id: string] }>()
</script>

<template>
  <JournalPanel class="stop-log" :heading-id="headingId" title="Журнал остановок"
    :count="rows.length" count-label="Количество остановок">
    <table v-show="rows.length" class="data-table journal-table">
      <thead>
        <tr>
          <th scope="col">Код</th><th scope="col">Время</th><th scope="col" class="stop-minutes-cell">Мин</th><th scope="col">Разбор причины</th>
          <th scope="col"><span class="sr-only">Открыть</span></th>
        </tr>
      </thead>
      <tbody v-auto-animate="arrivalsOnly">
        <tr v-for="row in rows" :key="row.id" :class="{ 'selected-row': selected === row.id }"
          @click="emit('select', row.id)">
          <td class="stop-code">{{ row.id }}</td>
          <td>
            <button type="button" class="table-link" :aria-pressed="selected === row.id" @click.stop="emit('select', row.id)">
              {{ row.end ? range(row.start, row.end) : 'с ' + time(row.start) }}
            </button>
          </td>
          <td class="stop-minutes-cell">{{ row.durationSeconds == null ? '—' : minutes(row.durationSeconds) }}</td>
          <td v-auto-animate="arrivalsOnly">
            <div :key="(row.category ?? row.cause) + '/' + (row.status ?? '')">
              <ReasonLabel v-if="row.category" :category="row.category" />
              <template v-else>{{ row.cause }}</template>
              <small v-if="row.status">{{ row.status }}</small>
            </div>
          </td>
          <td><UiIcon name="arrow" /></td>
        </tr>
      </tbody>
    </table>
    <p v-if="!rows.length" class="muted">{{ emptyText }}</p>
  </JournalPanel>
</template>
