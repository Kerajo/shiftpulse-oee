<script lang="ts">
import type { Category } from '../api'
export interface StopSource {
  id: string
  text: string
  at: string
  end?: string
}

export interface StopSummary {
  state: 'pending' | 'proposed' | 'confirmed' | 'clarify' | 'error'
  heading: string
  category?: Category
  explanation?: string
  description?: string
  question?: string
  meta?: string
}

export interface StopReviewContent {
  summary: StopSummary
  messages: StopSource[]
  notes: StopSource[]
}
</script>

<script setup lang="ts">
import { computed } from 'vue'
import { minutes, range, time } from '../format'
import { arrivalsOnly } from '../motion'
import UiIcon from './UiIcon.vue'
import ReasonLabel from './ReasonLabel.vue'

const props = withDefaults(defineProps<StopReviewContent & {
  headingId: string
  recordId: string
  start: string
  end?: string
  durationSeconds?: number
  emptyMessages?: string
  emptyNotes?: string
  busy?: boolean
}>(), {
  emptyMessages: 'Сообщений в этот период нет.',
  emptyNotes: 'Заметок в этот период нет.',
})

const groups = computed(() => [
  { title: 'Сообщение станка', icon: 'mark', entries: props.messages, empty: props.emptyMessages },
  { title: 'Заметка мастера', icon: 'note', entries: props.notes, empty: props.emptyNotes },
] as const)
const icons = { pending: 'info', proposed: 'spark', confirmed: 'check', clarify: 'info', error: 'info' } as const
// Polls can return fresh objects for the same analysis. Replay the entrance only for changed content.
const summaryKey = computed(() => {
  const { state, heading, category, explanation, description, question, meta } = props.summary
  return JSON.stringify([props.recordId, state, heading, category, explanation, description, question, meta])
})
</script>

<template>
  <section class="surface stop-card" :aria-labelledby="headingId">
    <header class="section-heading stop-heading">
      <h2 :id="headingId" tabindex="-1">Остановка {{ end ? range(start, end) : 'с ' + time(start) }}</h2>
      <span v-if="durationSeconds !== undefined" class="stop-duration">
        <UiIcon name="clock" />{{ minutes(durationSeconds) }} мин
      </span>
    </header>
    <div v-auto-animate="arrivalsOnly" class="reason-summary" :class="summary.state" aria-live="polite" :aria-busy="busy">
      <div :key="summaryKey" class="reason-content">
        <h3 class="reason-heading">
          <ReasonLabel v-if="summary.category" :category="summary.category" />
          <span class="reason-status"><UiIcon :name="icons[summary.state]" />{{ summary.heading }}</span>
        </h3>
        <p v-if="summary.explanation" class="reason-explanation">{{ summary.explanation }}</p>
        <p v-else-if="summary.description">{{ summary.description }}</p>
        <p v-if="summary.question" class="clarification-question">{{ summary.question }}</p>
        <span v-if="summary.meta" class="reason-meta">{{ summary.meta }}</span>
      </div>
    </div>
    <div class="sources">
      <section v-for="group in groups" :key="group.icon" v-auto-animate="arrivalsOnly">
        <h3><UiIcon :name="group.icon" />{{ group.title }}</h3>
        <div v-for="entry in group.entries" :key="recordId + '/' + entry.id" class="source-entry">
          <p>{{ entry.text }}</p>
          <time :datetime="entry.at">{{ entry.end ? range(entry.at, entry.end) : time(entry.at, true) }}</time>
        </div>
        <p v-if="!group.entries.length" class="muted">{{ group.empty }}</p>
      </section>
    </div>
    <div v-if="$slots.actions" class="decision"><slot name="actions" /></div>
  </section>
</template>
