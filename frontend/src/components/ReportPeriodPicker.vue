<script setup lang="ts">
import { computed, ref } from 'vue'
import ChoicePicker from './ChoicePicker.vue'

export type ReportPeriod = 'day' | 'week' | 'month' | 'custom'
const props = defineProps<{
  selected: ReportPeriod | null
  from: string
  to: string
  firstDay: string | null
  lastDay: string | null
}>()
const emit = defineEmits<{ select: [period: ReportPeriod | null, from: string, to: string] }>()
const presets = [
  { id: 'day', label: 'День', days: 1 },
  { id: 'week', label: 'Неделя', days: 7 },
  { id: 'month', label: 'Месяц', days: 30 },
] as const
const formatter = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeZone: 'UTC' })
const dayMonth = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', timeZone: 'UTC' })
function formatPeriod(from: string | null, to: string | null) {
  const start = new Date((from || '') + 'T12:00:00Z')
  const end = new Date((to || '') + 'T12:00:00Z')
  if (!to && Number.isFinite(+start)) return 'С ' + formatter.format(start)
  if (!from && Number.isFinite(+end)) return 'По ' + formatter.format(end)
  if (!Number.isFinite(+start) || !Number.isFinite(+end) || start > end) return ''
  const rangeFormatter = start.getUTCFullYear() === end.getUTCFullYear() ? dayMonth : formatter
  return rangeFormatter.formatRange(start, end)
}
const subtitle = computed(() => props.from || props.to
  ? formatPeriod(props.from, props.to) : formatPeriod(props.firstDay, props.lastDay))
const ranges = computed(() => {
  // Период заканчивается датой последней смены в каталоге. Эту дату включаем в отсчёт 1, 7 или 30 дней.
  const end = props.lastDay
  if (!end) return []
  return presets.map(preset => {
    const start = new Date(end + 'T00:00:00Z')
    start.setUTCDate(start.getUTCDate() - preset.days + 1)
    return { ...preset, from: start.toISOString().slice(0, 10), to: end }
  })
})
const choices = computed(() => [
  { value: '', label: 'Весь период', subtitle: formatPeriod(props.firstDay, props.lastDay) },
  ...ranges.value.map(preset => ({ value: preset.id, label: preset.label, subtitle: formatPeriod(preset.from, preset.to) })),
  { value: 'custom', label: 'Выбрать период', subtitle: props.selected === 'custom' ? subtitle.value : '' },
])
const display = computed(() => props.selected === 'custom' ? 'Свой период'
  : presets.find(preset => preset.id === props.selected)?.label ?? 'Весь период')
const dialog = ref<HTMLDialogElement | null>(null)
const draftFrom = ref('')
const draftTo = ref('')

function selectPeriod(value: string) {
  if (value === 'custom') { openDialog(); return }
  if (!value) { emit('select', null, '', ''); return }
  const preset = ranges.value.find(item => item.id === value)
  if (preset) emit('select', preset.id, preset.from, preset.to)
}
function openDialog() {
  draftFrom.value = props.from || props.firstDay || ''
  draftTo.value = props.to || props.lastDay || ''
  dialog.value?.showModal()
}
function applyRange() {
  if (!draftFrom.value || !draftTo.value || draftFrom.value > draftTo.value) return
  emit('select', 'custom', draftFrom.value, draftTo.value)
  dialog.value?.close()
}
</script>

<template>
  <div class="period-filter">
    <ChoicePicker :choices="choices" :value="selected ?? ''" :display="display" :label="'Период: ' + display"
      group-label="Период отчёта" @select="selectPeriod" />
    <div class="period-subtitle" aria-live="polite">{{ subtitle }}</div>
  </div>
  <Teleport to="body">
    <dialog ref="dialog" class="period-dialog" aria-labelledby="report-period-title" @click.self="dialog?.close()">
      <form @submit.prevent="applyRange">
        <h2 id="report-period-title">Выбрать период</h2>
        <div class="date-fields">
          <label>Дата начала<input v-model="draftFrom" type="date" required autofocus /></label>
          <label>Дата окончания<input v-model="draftTo" type="date" :min="draftFrom || undefined" required /></label>
        </div>
        <p v-if="draftFrom && draftTo && draftFrom > draftTo" class="text-error" role="alert">Дата окончания должна быть не раньше даты начала.</p>
        <footer>
          <button type="button" class="button secondary" @click="dialog?.close()">Отмена</button>
          <button type="submit" class="button primary">Применить</button>
        </footer>
      </form>
    </dialog>
  </Teleport>
</template>

<style scoped>
.period-filter { width: 190px; min-width: 0; max-width: 100%; }
.period-filter :deep(.shift-picker), .period-filter :deep(.picker-panel) { width: 100%; min-width: 0; }
.period-subtitle { min-height: 1.5em; margin-top: 4px; padding-inline: 3px; color: var(--muted); font-size: var(--text-label); }
.period-dialog { margin: auto; padding: 0; width: min(26rem, calc(100% - 24px)); border: 1px solid var(--line); border-radius: 16px; background: var(--surface); color: var(--ink); box-shadow: 0 16px 60px rgb(27 26 22 / 15%); }
.period-dialog::backdrop { background: rgb(34 35 33 / 30%); }
.period-dialog form { display: grid; gap: 18px; padding: 22px; }
.date-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.date-fields label { display: grid; gap: 5px; font-size: var(--text-label); color: var(--muted); }
.date-fields input { width: 100%; min-width: 0; min-height: 38px; padding: 6px 8px; font: inherit; font-size: var(--text-body); color: var(--ink); background: var(--surface); border: 1px solid var(--line); border-radius: 8px; }
.period-dialog footer { display: flex; justify-content: end; gap: 8px; }
@media (max-width: 380px) { .date-fields { grid-template-columns: 1fr; } }
</style>
