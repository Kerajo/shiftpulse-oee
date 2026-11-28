<script setup lang="ts">
import { computed, ref, watch } from 'vue'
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
const proposed = computed(() => props.detail.suggestion?.category ?? null)
const canConfirm = computed(() => proposed.value && proposed.value !== props.detail.decision)
const suggestionHeading = computed(() => {
  const suggestion = props.detail.suggestion
  if (!suggestion) return ''
  if (suggestion.status === 'error') return 'Ошибка вызова модели'
  if (suggestion.needs_clarification) return 'Нужно уточнить причину'
  return proposed.value ? categoryLabels[proposed.value] : ''
})

watch(() => props.detail.record_id, () => { edit.value = false })
watch(() => props.saved, (saved) => { if (saved) edit.value = false })

function startEdit() {
  selectedCategory.value = props.detail.decision ?? proposed.value ?? ''
  edit.value = true
}

function confirmProposal() {
  if (proposed.value) emit('decide', proposed.value)
}

function saveEdit() {
  if (selectedCategory.value) emit('decide', selectedCategory.value)
}
</script>

<template>
  <section class="surface stop-card" aria-labelledby="stop-heading">
    <header class="section-heading stop-heading">
      <div>
        <h2 id="stop-heading" tabindex="-1">Остановка {{ range(detail.start, detail.end) }}</h2>
        <p class="muted">{{ detail.record_id }}</p>
      </div>
      <p class="stop-duration"><UiIcon name="clock" /><strong>{{ minutes(detail.duration_seconds) }} мин</strong></p>
    </header>
    <div class="sources">
      <section>
        <h3><UiIcon name="mark" />Сообщение станка</h3>
        <div v-for="message in detail.messages" :key="message.record_id" class="source-entry">
          <time :datetime="message.time">{{ time(message.time, true) }}</time>
          <p>{{ message.message }}</p>
        </div>
        <p v-if="!detail.messages.length" class="muted">Сообщений в этот период нет.</p>
      </section>
      <section>
        <h3><UiIcon name="note" />Заметка мастера</h3>
        <div v-for="note in detail.notes" :key="note.record_id" class="source-entry">
          <time :datetime="note.start">{{ range(note.start, note.end) }}</time>
          <p>{{ note.comment }}</p>
        </div>
        <p v-if="!detail.notes.length" class="muted">Заметок в этот период нет.</p>
      </section>
    </div>

    <div class="suggestion-box" :class="{ 'suggestion-error': detail.suggestion?.status === 'error' }">
      <header>
        <h3><UiIcon name="spark" /> Предложение ИИ</h3>
        <button type="button" class="text-button" :disabled="suggesting || saving" @click="emit('suggest')">
          {{ suggesting ? 'Анализируем…' : detail.suggestion ? 'Запросить снова' : 'Предложить причину' }}
        </button>
      </header>
      <div v-if="detail.suggestion" aria-live="polite">
        <strong>{{ suggestionHeading }}</strong>
        <p>{{ detail.suggestion.explanation }}</p>
      </div>
      <p v-else class="muted">Модель сопоставит сообщение станка и заметку мастера.</p>
    </div>

    <div class="decision">
      <h3>Решение мастера</h3>
      <p v-if="detail.decision" class="decision-value"><UiIcon name="check" /> {{ categoryLabels[detail.decision] }}</p>
      <p v-if="error" role="alert" class="text-error">{{ error }}</p>
      <p v-if="saved" role="status" class="text-success">Решение сохранено.</p>
      <form v-if="edit" class="decision-form" @submit.prevent="saveEdit">
        <label for="decision-category">Причина остановки</label>
        <select id="decision-category" v-model="selectedCategory" :disabled="saving">
          <option value="" disabled>Выберите категорию</option>
          <option v-for="category in categories" :key="category" :value="category">{{ categoryLabels[category] }}</option>
        </select>
        <div class="actions">
          <button type="submit" class="button primary" :disabled="!selectedCategory || saving">
            {{ saving ? 'Сохранение…' : 'Сохранить' }}
          </button>
          <button type="button" class="button secondary" :disabled="saving" @click="edit = false">Отмена</button>
        </div>
      </form>
      <div v-else class="actions">
        <button v-if="canConfirm" type="button" class="button primary" :disabled="suggesting || saving" @click="confirmProposal">
          {{ saving ? 'Сохранение…' : 'Подтвердить' }}
        </button>
        <button type="button" class="button secondary" :disabled="saving" @click="startEdit">
          {{ detail.decision || proposed ? 'Исправить' : 'Выбрать вручную' }}
        </button>
      </div>
    </div>
  </section>
</template>
