<script setup lang="ts">
import LoadingRows from './LoadingRows.vue'
import StopDetailPanel, { type StopReviewContent } from './StopDetailPanel.vue'
import StopJournal, { type StopJournalRow } from './StopJournal.vue'

defineProps<{
  rows: StopJournalRow[]
  selected?: string | null
  review?: (StopReviewContent & { row: Pick<StopJournalRow, 'id' | 'start' | 'end' | 'durationSeconds'> }) | null
  journalHeadingId: string
  detailHeadingId: string
  emptyJournal: string
  emptyMessages?: string
  emptyNotes?: string
  loading?: boolean
  busy?: boolean
}>()
const emit = defineEmits<{ select: [id: string] }>()
</script>

<template>
  <div class="stop-grid" :class="{ 'has-supplement': $slots.supplement }">
    <StopJournal :heading-id="journalHeadingId" :rows="rows" :selected="selected"
      :empty-text="emptyJournal" @select="emit('select', $event)" />
    <StopDetailPanel v-if="review" :heading-id="detailHeadingId" :record-id="review.row.id"
      :start="review.row.start" :end="review.row.end ?? undefined" :duration-seconds="review.row.durationSeconds ?? undefined"
      :summary="review.summary" :messages="review.messages" :notes="review.notes" :busy="busy || loading"
      :inert="loading" :aria-busy="loading || busy"
      :empty-messages="emptyMessages" :empty-notes="emptyNotes">
      <template v-if="$slots.actions" #actions><slot name="actions" /></template>
    </StopDetailPanel>
    <section v-else class="surface detail-placeholder" aria-label="Карточка остановки">
      <LoadingRows v-if="loading" label="Загружаем остановку" :rows="3" />
      <slot v-else name="empty-detail">
        <p class="muted">Здесь появятся записи по остановке и разбор её причины.</p>
      </slot>
    </section>
    <slot name="supplement" />
  </div>
</template>

<style src="../stop-analysis.css"></style>
