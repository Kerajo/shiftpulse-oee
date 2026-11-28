<script setup lang="ts">
import { computed } from 'vue'
import type { ShiftChoice } from '../api'
import ChoicePicker from './ChoicePicker.vue'

const props = defineProps<{ choices: ShiftChoice[]; current: ShiftChoice; total: number; disabled?: boolean; error?: boolean }>()
const emit = defineEmits<{ select: [choice: ShiftChoice]; open: [] }>()
const key = (choice: ShiftChoice) => choice.machine_id + '/' + choice.shift_id
const options = computed(() => props.choices.map(choice => ({ value: key(choice), label: choice.shift_id, detail: choice.machine_id })))
const hint = computed(() => {
  if (!props.choices.length) return props.error ? 'Не удалось загрузить смены' : 'Загружаем смены…'
  if (props.total > 1 && props.choices.length === 1 && props.choices[0].shift_id === 'S01') return 'Остальные смены откроются после прогона S01.'
})
function select(value: string) {
  const choice = props.choices.find(item => key(item) === value)
  if (choice) emit('select', choice)
}
</script>

<template>
  <ChoicePicker :choices="options" :value="key(current)" :display="current.shift_id" :disabled="disabled"
    :label="'Выбрать смену, текущая ' + current.shift_id" group-label="Смены" prefix="Смена" :hint="hint"
    @open="emit('open')" @select="select" />
</template>
