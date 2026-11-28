<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { categories, categoryLabels, type Category, type StopDetail } from '../api'
import { minutes, range, time } from '../format'
import UiIcon from './UiIcon.vue'

const props = defineProps<{
  detail: StopDetail
  suggesting: boolean
  saving: boolean
  error: string | null
  saved: boolean
}>()
const emit = defineEmits<{ suggest: []; decide: [category: Category] }>()
const edit = ref(false)
const selectedCategory = ref<Category | ''>('')
const editControl = ref<HTMLButtonElement | null>(null)
const reasonSelect = ref<HTMLSelectElement | null>(null)
const suggestion = computed(() => props.detail.suggestion)
const proposed = computed(() => suggestion.value?.category ?? null)
const decision = computed(() => props.detail.decision)
const failed = computed(() => suggestion.value?.status === 'error')
const clarify = computed(() => suggestion.value?.needs_clarification === true)
const busy = computed(() => props.suggesting || props.saving)
const reasonHeading = computed(() => {
  if (decision.value) return 'Подтверждённая причина — ' + categoryLabels[decision.value].toLowerCase()
  if (failed.value) return 'Подсказка недоступна'
  if (clarify.value) return 'Нужно уточнение'
  if (proposed.value) return 'Вероятная причина — ' + categoryLabels[proposed.value].toLowerCase()
  return 'Причина ещё не выбрана'
})

const explanation = computed(() => {
  const text = suggestion.value?.explanation.trim() ?? ''
  // Older suggestions include the two source excerpts at the end of the explanation.
  const quotes = / Станок: «([^»]+)»\. Мастер: «([^»]+)»\.$/u.exec(text)
  if (quotes && quotes.index > 0
      && props.detail.messages.some(row => row.message.includes(quotes[1]))
      && props.detail.notes.some(row => row.comment.includes(quotes[2]))) {
    return text.slice(0, quotes.index).trimEnd()
  }
  return text
})
const showExplanation = computed(() => suggestion.value?.status === 'ok'
  && (!decision.value || decision.value === proposed.value))
const showPriorSuggestion = computed(() => decision.value && suggestion.value?.status === 'ok'
  && decision.value !== proposed.value)

watch(() => props.detail.record_id, () => { edit.value = false })
watch(() => props.saved, async saved => {
  if (saved) {
    edit.value = false
    await nextTick()
    editControl.value?.focus({ preventScroll: true })
  }
})

async function startEdit() {
  selectedCategory.value = decision.value ?? ''
  edit.value = true
  await nextTick()
  reasonSelect.value?.focus()
}
async function cancelEdit() {
  edit.value = false
  await nextTick()
  editControl.value?.focus()
}
function saveEdit() {
  if (selectedCategory.value) emit('decide', selectedCategory.value)
}
</script>

<template>
  <section class="surface stop-card" aria-labelledby="stop-heading">
    <header class="section-heading stop-heading">
      <h2 id="stop-heading" tabindex="-1">Остановка {{ range(detail.start, detail.end) }}</h2>
      <span class="stop-duration"><UiIcon name="clock" />{{ minutes(detail.duration_seconds) }} мин</span>
    </header>

    <div class="reason-summary" :class="{ confirmed: decision, clarify: !decision && clarify }"
      aria-live="polite" :aria-busy="suggesting">
      <h3 class="reason-heading">
        <UiIcon :name="decision ? 'check' : proposed ? 'spark' : 'info'" />{{ reasonHeading }}
      </h3>
      <p v-if="showExplanation" class="reason-explanation">{{ explanation }}</p>
      <p v-if="!decision && clarify && !explanation.endsWith('?')" class="clarification-question">
        Что помешало возобновить работу станка до {{ time(detail.end) }}?
      </p>
      <p v-else-if="decision && !showExplanation">В сводке учтено {{ minutes(detail.duration_seconds) }} мин по вашему решению.</p>
      <p v-else-if="failed">Выберите причину вручную или повторите разбор записей.</p>
      <p v-else-if="!suggestion && !decision">Сравните записи или запросите подсказку.</p>
    </div>

    <div class="sources">
      <section>
        <h3><UiIcon name="mark" />Сообщение станка</h3>
        <div v-for="message in detail.messages" :key="message.record_id" class="source-entry">
          <p>{{ message.message }}</p>
          <time :datetime="message.time">{{ time(message.time, true) }}</time>
        </div>
        <p v-if="!detail.messages.length" class="muted">Сообщений в этот период нет.</p>
      </section>
      <section>
        <h3><UiIcon name="note" />Заметка мастера</h3>
        <div v-for="note in detail.notes" :key="note.record_id" class="source-entry">
          <p>{{ note.comment }}</p>
          <time :datetime="note.start">{{ range(note.start, note.end) }}</time>
        </div>
        <p v-if="!detail.notes.length" class="muted">Заметок в этот период нет.</p>
      </section>
    </div>

    <div class="decision">
      <form v-if="edit" class="decision-form" @submit.prevent="saveEdit" @keydown.esc.prevent="!saving && cancelEdit()">
        <label for="decision-category">Причина остановки</label>
        <select id="decision-category" ref="reasonSelect" v-model="selectedCategory" :disabled="saving">
          <option value="" disabled>Выберите категорию</option>
          <option v-for="category in categories" :key="category" :value="category">{{ categoryLabels[category] }}</option>
        </select>
        <div class="actions">
          <button type="submit" class="button primary" :disabled="!selectedCategory || saving">
            {{ saving ? 'Сохранение…' : 'Сохранить' }}
          </button>
          <button type="button" class="button secondary" :disabled="saving" @click="cancelEdit">Отмена</button>
        </div>
      </form>
      <div v-else class="actions">
        <button v-if="!decision && proposed" type="button" class="button primary"
          :disabled="busy" @click="emit('decide', proposed)">
          {{ saving ? 'Сохранение…' : 'Подтвердить причину' }}
        </button>
        <button v-if="!decision && !suggestion" type="button" class="button primary"
          :disabled="busy" @click="emit('suggest')">{{ suggesting ? 'Сравниваем записи…' : 'Предложить причину' }}</button>
        <button ref="editControl" type="button" class="button"
          :class="!decision && (failed || clarify) ? 'primary' : 'secondary'" :disabled="busy" @click="startEdit">
          {{ decision ? 'Изменить причину' : proposed ? 'Выбрать другую причину' : 'Выбрать вручную' }}
        </button>
        <button v-if="failed && !decision" type="button" class="text-button" :disabled="busy" @click="emit('suggest')">
          {{ suggesting ? 'Сравниваем записи…' : 'Повторить разбор' }}
        </button>
      </div>

      <details v-if="!edit && (decision || (suggestion && !failed))" :key="detail.record_id" class="review-details">
        <summary>Подробности разбора <UiIcon name="arrow" /></summary>
        <template v-if="showPriorSuggestion">
          <p class="prior-reason">{{ proposed ? 'Подсказка по записям — ' + categoryLabels[proposed].toLowerCase() : 'При разборе потребовалось уточнение.' }}</p>
          <p class="reason-explanation">{{ explanation }}</p>
        </template>
        <p v-else-if="decision && failed">Получить подсказку по этим записям не удалось.</p>
        <p v-if="decision">Повторная проверка записей сохранит выбранную вами причину.</p>
        <p v-else>До подтверждения {{ minutes(detail.duration_seconds) }} мин этой остановки остаются на разборе.</p>
        <button type="button" class="text-button" :disabled="busy" @click="emit('suggest')">
          {{ suggesting ? 'Сравниваем записи…' : suggestion ? 'Повторить разбор' : 'Предложить причину' }}
        </button>
      </details>
      <p v-if="error" role="alert" class="text-error">{{ error }}</p>
      <p v-if="saved" role="status" class="text-success">Решение сохранено.</p>
    </div>
  </section>
</template>

<style src="../stop-analysis.css"></style>
