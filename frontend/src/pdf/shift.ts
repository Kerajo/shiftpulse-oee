import { api, categoryLabels, type Reason, type ShiftSummary, type StopDetail } from '../api'
import { date, minutes, number, percent, range, time } from '../format'
import { getOverviewStopReview } from '../overviewStopReview'
import type { PdfReport, PdfSection } from './types'

const reasonColors: Record<Reason, string> = {
  breakdown: '#bc322e', changeover: '#7955a4', material: '#3274ad', other: '#39786b', unclassified: '#9b641e',
}
const pieces = (value: number) => number(value) + ' шт.'

function stopEvidence(detail: StopDetail): PdfSection {
  const { messages, notes, explanation, summary } = getOverviewStopReview(detail)
  const rows: string[][] = [
    ...messages.map(row => ['Сообщение станка', time(row.at, true), row.text]),
    ...notes.map(row => ['Заметка мастера', range(row.at, row.end), row.text]),
  ]
  const text: string[] = []
  if (detail.suggestion?.status === 'ok') {
    const { category, needs_clarification } = detail.suggestion
    if (needs_clarification) text.push('Разбор ИИ требует уточнения.')
    else if (category) text.push('Вероятная причина по версии ИИ — ' + categoryLabels[category] + '.')
    if (explanation) text.push(explanation)
    if (summary.question) text.push(summary.question)
  } else if (detail.suggestion?.status === 'error') {
    text.push('Разбор ИИ недоступен.')
  }
  if (detail.decision) text.push('Решение мастера — ' + categoryLabels[detail.decision] + '.')
  else text.push('Ожидает решения мастера.')
  if (!rows.length) text.push('Сообщений станка и заметок мастера нет.')
  return {
    title: detail.record_id + ' · ' + range(detail.start, detail.end),
    text,
    table: rows.length ? { headers: ['Источник', 'Время', 'Запись'], rows, widths: [25, 20, 55] } : undefined,
  }
}

export async function buildShiftReport(shift: ShiftSummary): Promise<PdfReport> {
  // Сводка смены содержит итоги, но в PDF нужны и первичные записи каждой остановки.
  // API связывает их с решением из stop_reviews по станку, смене и коду остановки.
  const details = await Promise.all(shift.stops.map(stop => api.stop(shift, stop.record_id)))
  const sections: PdfSection[] = []
  const plan = shift.target_good > 0
  const result: string[] = []
  if (plan) {
    const balance = shift.shortfall < 0 ? 'Сверх плана' : 'До плана'
    result.push(`Годных изделий — ${number(shift.good)} из ${pieces(shift.target_good)} по плану. ${balance} — ${pieces(Math.abs(shift.shortfall))}.`)
  }
  if (shift.missing_seconds) {
    result.push(`Без связи — ${minutes(shift.missing_seconds)} мин. Покрытие смены — ${percent(shift.coverage)}. Выпуск, выполнение плана и OEE рассчитаны по зарегистрированным данным.`)
  }
  sections.push({
    title: 'Производственные показатели',
    metrics: [
      { label: 'OEE', value: percent(shift.oee) },
      { label: 'Доступность', value: percent(shift.availability) },
      { label: 'Производительность', value: percent(shift.performance) },
      { label: 'Качество', value: percent(shift.quality) },
      { label: 'Выполнение плана', value: plan ? percent(shift.good / shift.target_good) : 'План не задан' },
      { label: 'Выпущено', value: pieces(shift.produced) },
      { label: 'Годные', value: pieces(shift.good) },
      { label: 'Брак', value: pieces(shift.rejected) },
    ],
    text: result,
  })
  const breakSeconds = shift.intervals.filter(row => row.state === 'BREAK').reduce((sum, row) => sum + row.seconds, 0)
  sections.push({
    title: 'Хронология смены',
    text: [`Работа — ${minutes(shift.run_seconds)} мин. Простой — ${minutes(shift.downtime_seconds)} мин. Перерыв — ${minutes(breakSeconds)} мин. Остановок — ${details.length}.`],
    timeline: { start: shift.start, end: shift.end, intervals: shift.intervals },
  })
  if (details.length) {
    const secondsByReason = new Map<Reason, number>()
    const journal = details.map(detail => {
      const reason = detail.decision ?? 'unclassified'
      secondsByReason.set(reason, (secondsByReason.get(reason) ?? 0) + detail.duration_seconds)
      const { summary } = getOverviewStopReview(detail)
      return [detail.record_id, range(detail.start, detail.end), minutes(detail.duration_seconds),
        summary.category ? categoryLabels[summary.category] : '—', summary.heading]
    })
    sections.push({
      title: 'Журнал остановок',
      table: { headers: ['Код', 'Время', 'Мин', 'Причина', 'Статус'], rows: journal, widths: [15, 20, 8, 29, 28] },
    }, {
      title: 'Простой по причинам',
      bars: [...secondsByReason].sort((a, b) => b[1] - a[1]).map(([reason, seconds]) => ({
        label: categoryLabels[reason], value: seconds / 60, display: minutes(seconds) + ' мин', color: reasonColors[reason],
      })),
    })
    const evidence = details.map(stopEvidence)
    if (details.length > 1) evidence[0].chapter = 'Разбор остановок'
    sections.push(...evidence)
  }
  return {
    title: 'Итоги смены ' + shift.shift_id,
    meta: [`Станок ${shift.machine_id} · Изделие «${shift.product}»`, `${date(shift.start)} · ${range(shift.start, shift.end)} · UTC+05:00`],
    filename: `Итоги смены ${shift.shift_id} — ${shift.machine_id}.pdf`,
    sections,
  }
}
