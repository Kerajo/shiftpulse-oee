<script setup lang="ts">
import { ref } from 'vue'
import type { PdfReport } from '../pdf/types'
import ChoicePicker from './ChoicePicker.vue'
import UiIcon from './UiIcon.vue'

const props = defineProps<{ build: () => PdfReport | Promise<PdfReport>; disabled?: boolean }>()
const busy = ref(false)
const failed = ref(false)

const formats = [{ value: 'pdf', label: 'PDF', detail: '.pdf' }, { value: 'word', label: 'Word', detail: '.docx' }]

async function download(format: string) {
  if (busy.value || props.disabled) return
  busy.value = true
  failed.value = false
  try {
    const [report, { downloadReport }] = await Promise.all([
      props.build(), format === 'word' ? import('../pdf/word') : import('../pdf/render'),
    ])
    await downloadReport(report)
  } catch {
    failed.value = true
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="report-download" :aria-busy="busy">
    <ChoicePicker :choices="formats" value="" :display="busy ? 'Готовим файл…' : 'Скачать отчёт'"
      button-trigger label="Скачать отчёт" group-label="Формат отчёта" :disabled="disabled || busy" @select="download">
      <template #icon><UiIcon name="import" /></template>
    </ChoicePicker>
    <p v-if="failed" role="alert">Не удалось скачать отчёт. Попробуйте ещё раз.</p>
  </div>
</template>

<style scoped>
.report-download { display: grid; justify-items: start; gap: 4px; }
.report-download :deep(.shift-picker) { inline-size: auto; }
.report-download :deep(.button) { white-space: nowrap; }
.report-download p { color: var(--danger); font-size: var(--text-label); }
</style>
