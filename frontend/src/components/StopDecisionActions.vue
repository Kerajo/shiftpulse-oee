<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { RefreshCw } from '@lucide/vue'
import { categoryLabels, type Category, type StopDetail } from '../api'
import { minutes } from '../format'
import ReasonDialog from './ReasonDialog.vue'
import DisclosurePanel from './DisclosurePanel.vue'

const props = defineProps<{
  detail: StopDetail
  explanation: string
  loading: boolean
  suggesting: boolean
  saving: boolean
  error: string | null
  saved: boolean
}>()
const emit = defineEmits<{ suggest: []; decide: [category: Category] }>()
const edit = ref(false)
const submittedEdit = ref(false)
const editControl = ref<HTMLButtonElement | null>(null)
const suggestion = computed(() => props.detail.suggestion)
const proposed = computed(() => suggestion.value?.category ?? null)
const decision = computed(() => props.detail.decision)
const failed = computed(() => suggestion.value?.status === 'error')
const clarify = computed(() => suggestion.value?.needs_clarification === true)
const busy = computed(() => props.suggesting || props.saving)
const showPriorSuggestion = computed(() => decision.value && suggestion.value?.status === 'ok'
  && decision.value !== proposed.value)

watch([() => props.detail.record_id, () => props.loading], () => {
  edit.value = false
  submittedEdit.value = false
})
watch(() => props.saved && !props.saving, saved => {
  if (saved) void closeEdit()
})

function startEdit() {
  submittedEdit.value = false
  edit.value = true
}
async function closeEdit() {
  edit.value = false
  await nextTick()
  editControl.value?.focus({ preventScroll: true })
}
function saveEdit(category: Category) {
  submittedEdit.value = true
  emit('decide', category)
}
</script>

<template>
  <div v-auto-animate class="actions">
    <button v-if="!decision && proposed" type="button" class="button primary"
      :disabled="busy" @click="emit('decide', proposed)">
      {{ saving ? 'Сохранение…' : 'Подтвердить причину' }}
    </button>
    <button v-if="!decision && !suggestion" type="button" class="button primary"
      :disabled="busy" @click="emit('suggest')">{{ suggesting ? 'Сравниваем записи…' : 'Предложить причину' }}</button>
    <button ref="editControl" type="button" class="button" aria-haspopup="dialog"
      :class="!decision && (failed || clarify) ? 'primary' : 'secondary'" :disabled="busy" @click="startEdit">
      {{ decision ? 'Изменить причину' : proposed ? 'Выбрать другую причину' : 'Выбрать вручную' }}
    </button>
    <button v-if="failed && !decision" type="button" class="text-button" :disabled="busy" @click="emit('suggest')">
      {{ suggesting ? 'Сравниваем записи…' : 'Повторить разбор' }}
    </button>
  </div>

  <DisclosurePanel v-if="decision || (suggestion && !failed)" :key="detail.record_id"
    label="Подробности разбора" button-class="review-toggle" body-class="review-details">
    <div class="review-notes">
      <template v-if="showPriorSuggestion">
        <p class="prior-reason">{{ proposed ? 'Подсказка по записям — ' + categoryLabels[proposed].toLowerCase() : 'При разборе потребовалось уточнение.' }}</p>
        <p class="reason-explanation">{{ explanation }}</p>
      </template>
      <p v-else-if="decision && failed">Получить подсказку по этим записям не удалось.</p>
      <p v-if="decision">Повторная проверка записей сохранит выбранную вами причину.</p>
      <p v-else>До подтверждения {{ minutes(detail.duration_seconds) }} мин этой остановки остаются на разборе.</p>
    </div>
    <button type="button" class="button secondary retry-review" :disabled="busy" @click="emit('suggest')">
      <RefreshCw class="icon" aria-hidden="true" />
      {{ suggesting ? 'Сравниваем записи…' : suggestion ? 'Повторить разбор' : 'Предложить причину' }}
    </button>
  </DisclosurePanel>
  <div v-auto-animate class="decision-feedback">
    <p v-if="error && !edit" role="alert" class="text-error">{{ error }}</p>
    <p v-if="saved" role="status" class="text-success">Решение сохранено.</p>
  </div>
  <ReasonDialog :open="edit" :stop="detail" :current="decision"
    :saving="saving" :error="submittedEdit ? error : null" @close="closeEdit" @save="saveEdit" />
</template>
