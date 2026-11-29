<script setup lang="ts">
import { ref } from 'vue'
import type { PdfReport } from '../pdf/types'
import UiIcon from './UiIcon.vue'

const props = defineProps<{ build: () => PdfReport | Promise<PdfReport>; disabled?: boolean }>()
const busy = ref(false)
const failed = ref(false)

async function download() {
  if (busy.value || props.disabled) return
  busy.value = true
  failed.value = false
  try {
    const [report, { downloadReport }] = await Promise.all([props.build(), import('../pdf/render')])
    await downloadReport(report)
  } catch {
    failed.value = true
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="pdf-download">
    <button type="button" class="button secondary" :disabled="disabled || busy" :aria-busy="busy" @click="download">
      <UiIcon name="import" />{{ busy ? 'Готовим PDF…' : 'Скачать PDF' }}
    </button>
    <p v-if="failed" role="alert">Не удалось скачать PDF. Попробуйте ещё раз.</p>
  </div>
</template>

<style scoped>
.pdf-download { display: grid; justify-items: start; gap: 4px; }
.pdf-download button { white-space: nowrap; }
.pdf-download p { color: var(--danger); font-size: var(--text-label); }
</style>
