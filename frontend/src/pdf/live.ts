import { stateLabels, type Interval, type MachineState, type RunSnapshot, type ShiftSummary } from '../api'
import { date, duration, number, percent, range, time } from '../format'
import type { getRunProgress } from '../runProgress'
import type { StopJournalRow } from '../components/StopJournal.vue'
import type { PdfReport } from './types'

interface DiagnosticLine {
  at: string
  title: string
  text?: string
  stopId?: string
  rank: number
}

interface LiveReportData {
  run: RunSnapshot
  shift: ShiftSummary
  progress: NonNullable<ReturnType<typeof getRunProgress>>
  stops: StopJournalRow[]
  diagnostics: DiagnosticLine[]
  disconnected: boolean
}

const quantity = (count: number) => number(count) + ' шт.'
const rate = (value: number | null) => value === null ? '—' : percent(value)

function stopSection(stop: StopJournalRow, diagnostics: DiagnosticLine[], intervals: Interval[], asOf: string) {
  const lines: DiagnosticLine[] = [
    { at: stop.start, title: 'Остановка зарегистрирована', rank: 0 },
    ...diagnostics.filter(line => line.stopId === stop.id),
  ]
  if (stop.end) {
    const next = intervals.find(interval => interval.start === stop.end)
    lines.push({ at: stop.end, title: 'Остановка завершена', rank: 0,
      text: next ? 'Состояние станка — ' + stateLabels[next.state].toLowerCase() : 'Смена завершена' })
  }
  lines.sort((a, b) => Date.parse(a.at) - Date.parse(b.at) || a.rank - b.rank)
  const seconds = (Date.parse(stop.end ?? asOf) - Date.parse(stop.start)) / 1000
  const interval = stop.end ? range(stop.start, stop.end) : 'С ' + time(stop.start) + ' · продолжается на момент отчёта'
  return {
    title: stop.id + ' · ' + interval,
    text: [duration(seconds) + (stop.state === 'pending' ? ' · ' + stop.status : '')],
    table: {
      headers: ['Время', 'Событие', 'Подробности'],
      widths: [16, 31, 53],
      rows: lines.map(line => [time(line.at, true), line.title, line.text || '—']),
    },
  }
}

export function liveReport({ run, shift, progress, stops, diagnostics, disconnected }: LiveReportData): PdfReport {
  // Промежуточный протокол фиксирует показатели на момент прогона.
  // Итоги ОТК из shifts.source можно включить лишь после события завершения смены.
  const asOf = run.as_of ?? run.occurred_at!
  const totals: Record<MachineState, number> = { RUN: 0, STOP: 0, BREAK: 0, NO_SIGNAL: 0 }
  for (const interval of progress.intervals) totals[interval.state] += interval.seconds
  const status = run.finished ? 'Прогон завершён' : run.state ? stateLabels[run.state] : 'Состояние неизвестно'
  const sections: PdfReport['sections'] = [{
    title: 'Ход смены',
    metrics: [
      { label: 'Прошло смены', value: percent(progress.value) },
      { label: 'Циклы', value: number(run.cycles) },
      { label: 'Выпуск', value: quantity(run.produced) },
    ],
    text: disconnected ? ['Связь со стендом прервана. Показаны последние полученные данные.'] : [],
  }, {
    title: 'Производственные показатели',
    metrics: [
      { label: 'Доступность', value: rate(run.finished ? shift.availability : progress.availability) },
      { label: 'Производительность', value: rate(run.finished ? shift.performance : progress.performance) },
      ...(run.finished ? [
        { label: 'Качество', value: percent(shift.quality) },
        { label: 'OEE', value: percent(shift.oee) },
        { label: 'Годные', value: quantity(shift.good) },
        { label: 'Брак', value: quantity(shift.rejected) },
        { label: 'Выполнение плана', value: rate(shift.target_good ? shift.good / shift.target_good : null) },
      ] : []),
    ],
    text: [
      'План по годным изделиям — ' + quantity(shift.target_good) + '.',
      ...(!run.finished ? ['Годные изделия, брак, качество, OEE и выполнение плана ожидают сводку ОТК.'] : []),
      ...(totals.NO_SIGNAL ? ['Без связи ' + duration(totals.NO_SIGNAL) + '. Показатели отражают зарегистрированные данные.'] : []),
    ],
  }, {
    title: 'Хронология прогона',
    timeline: {
      start: shift.start, end: new Date(Math.min(Date.parse(shift.end), Date.parse(asOf))).toISOString(),
      intervals: progress.intervals, ongoing: !run.finished,
    },
    text: [Object.entries(stateLabels).filter(([key]) => key !== 'NO_SIGNAL' || totals.NO_SIGNAL > 0)
      .map(([state, label]) => label + ' — ' + duration(totals[state as MachineState])).join('   ·   ')],
  }]
  if (stops.length) {
    const incidents: PdfReport['sections'] = stops.map(stop => stopSection(stop, diagnostics, progress.intervals, asOf))
    if (incidents.length > 1) incidents[0].chapter = 'События остановок'
    sections.push(...incidents)
  }
  else sections.push({ title: 'Остановки', text: ['К моменту отчёта остановок не зарегистрировано.'] })
  const stamp = time(asOf, true).replaceAll(':', '-')
  return {
    title: 'Протокол демонстрационного прогона',
    filename: 'Протокол-' + run.shift_id + '-' + run.run_id + '-' + stamp + '.pdf',
    meta: [
      (run.finished ? 'Итоговый' : 'Промежуточный') + ' · ' + run.shift_id + ' · ' + run.machine_id + ' · ' + shift.product,
      date(shift.start) + ' · ' + range(shift.start, shift.end) + ' · UTC+05:00',
      'Данные на ' + time(asOf, true) + ' по часам смены · ' + status,
    ],
    sections,
  }
}
