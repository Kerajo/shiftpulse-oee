import type { StopDetail } from './api'
import { displayExplanation, minutes, time } from './format'
import type { StopSummary } from './components/StopDetailPanel.vue'

function overviewSummary(detail: StopDetail, explanation: string): StopSummary {
  const { decision, suggestion } = detail
  const proposed = suggestion?.category
  // Если мастер выбрал другую причину, объяснение ИИ относится к прежней версии.
  // Под подтверждённой причиной его показываем только при совпадении категорий.
  if (decision) return {
    state: 'confirmed',
    heading: 'Подтверждено',
    category: decision,
    explanation: suggestion?.status === 'ok' && decision === proposed
      ? explanation : undefined,
    description: `В сводке учтено ${minutes(detail.duration_seconds)} мин по вашему решению.`,
  }
  if (suggestion?.status === 'error') return {
    state: 'error',
    heading: 'Подсказка недоступна',
    description: 'Выберите причину вручную или повторите разбор записей.',
  }
  if (suggestion?.needs_clarification) return {
    state: 'clarify',
    heading: 'Нужно уточнение',
    explanation,
    question: explanation.endsWith('?') ? undefined : `Что помешало возобновить работу станка до ${time(detail.end)}?`,
  }
  if (proposed) return {
    state: 'proposed',
    heading: 'Вероятная причина',
    category: proposed,
    explanation,
  }
  return {
    state: 'pending',
    heading: 'Причина ещё не выбрана',
    explanation: suggestion ? explanation : undefined,
    description: 'Сравните записи или запросите подсказку.',
  }
}

export function getOverviewStopReview(detail: StopDetail) {
  const row = { id: detail.record_id, start: detail.start, end: detail.end, durationSeconds: detail.duration_seconds }
  const messages = detail.messages.map(row => ({ id: row.record_id, text: row.message, at: row.time }))
  const notes = detail.notes.map(row => ({ id: row.record_id, text: row.comment, at: row.start, end: row.end }))
  const explanation = displayExplanation(detail.suggestion?.explanation ?? '',
    messages.map(row => row.text), notes.map(row => row.text))
  return { row, summary: overviewSummary(detail, explanation), messages, notes, explanation }
}
