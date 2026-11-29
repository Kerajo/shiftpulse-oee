import { categoryLabels } from '../api'
import { date, duration, minutes, number, percent } from '../format'
import type { ShiftReportData } from '../reportApi'
import { highestRejectShifts, orderShifts, reasonsByMachine, type ReportSort, type SortDirection } from '../reportPresentation'
import type { PdfReport } from './types'

interface PeriodSelection {
  from: string
  to: string
  machine: string
  sort: ReportSort
  direction: SortDirection
}

const rate = (value: number | null) => value === null ? '—' : percent(value)
const dateRange = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'long', timeZone: 'UTC' })

export function buildPeriodReport(report: ShiftReportData, selection: PeriodSelection): PdfReport {
  const { totals, machines, shifts } = report
  const from = selection.from || report.available.date_from
  const to = selection.to || report.available.date_to
  if (!from || !to || !shifts.length) throw new Error('За этот период смен нет.')
  const interval = dateRange.formatRange(new Date(from + 'T00:00:00Z'), new Date(to + 'T00:00:00Z'))
  const chronological = orderShifts(shifts, 'start', 'asc')
  const peak = chronological.reduce((maximum, shift) => Math.max(maximum, shift.downtime_seconds), 0)
  const partial = chronological.filter(shift => shift.missing_seconds > 0)
  const sections: PdfReport['sections'] = [{
    title: 'Итоги производства',
    metrics: [
      { label: 'OEE за период', value: rate(totals.oee) },
      { label: 'Выполнение плана', value: rate(totals.plan_ratio) },
      { label: 'Выпуск', value: number(totals.produced) + ' шт.' },
      { label: 'Доля брака', value: rate(totals.reject_ratio) },
      { label: 'Простой', value: duration(totals.downtime_seconds) },
      { label: 'Остановки', value: number(totals.stop_count) },
    ],
    text: [
      `Годные изделия — ${number(totals.good)} шт. при плане ${number(totals.target_good)} шт. Забраковано ${number(totals.rejected)} шт.`,
      ...partial.map(shift => `${shift.shift_id} · ${shift.machine_id} — ${duration(shift.missing_seconds)} без связи. Выпуск и выполнение плана известны частично.`),
    ],
  }, {
    title: 'Простой по сменам',
    bars: chronological.map(shift => ({
      label: shift.shift_id + ' · ' + shift.machine_id,
      value: shift.downtime_seconds,
      display: minutes(shift.downtime_seconds) + ' мин',
      color: shift.downtime_seconds === peak && peak > 0 ? '#be3534' : '#aeb4b4',
    })),
  }]

  const rejects = highestRejectShifts(chronological)
  if (rejects.length) {
    sections.push({
      title: 'Смены с наибольшей долей брака',
      table: {
        headers: ['Смена', 'Станок', 'Брак, шт.', 'Доля брака'],
        rows: rejects.map(shift => [shift.shift_id, shift.machine_id, number(shift.rejected), percent(shift.reject_ratio)]),
      },
    })
  }
  sections.push({
    title: 'Смены',
    chapter: shifts.length > 5 ? 'Детализация периода' : undefined,
    table: {
      headers: ['Смена', 'Дата', 'Станок / изделие', 'OEE', 'План', 'Простой'],
      widths: [0.8, 1.65, 1.55, 1, 1, 1],
      rows: orderShifts(shifts, selection.sort, selection.direction).map(shift => [
        shift.shift_id, date(shift.start), shift.machine_id + '\n' + shift.product,
        rate(shift.oee), rate(shift.plan_ratio), duration(shift.downtime_seconds),
      ]),
    },
  })
  if (machines.length > 1) {
    sections.push({
      title: 'Сравнение станков',
      table: {
        headers: ['Станок', 'Изделия', 'OEE', 'План', 'Простой', 'Без связи'],
        widths: [1, 1.4, 1, 1, 1.1, 1.1],
        rows: machines.map(item => [item.machine_id, item.products.join(', '), rate(item.oee), rate(item.plan_ratio),
          duration(item.downtime_seconds), duration(item.missing_seconds)]),
      },
    })
  }

  const groups = reasonsByMachine(report)
  sections.push({
    title: 'Простой по причинам',
    table: {
      headers: ['Причина', ...groups.map(group => group.machine.machine_id)],
      widths: [1.8, ...groups.map(() => 1)],
      rows: groups[0].reasons.map((reason, index) => [
        categoryLabels[reason.category], ...groups.map(group => duration(group.reasons[index].seconds)),
      ]),
    },
  })
  return {
    title: 'Производственный отчёт за период',
    meta: [interval, `${selection.machine || 'Все станки'} · Смен: ${totals.shift_count} · Станков: ${machines.length}`],
    filename: `ShiftPulse_${from}_${to}${selection.machine ? '_' + selection.machine : ''}.pdf`,
    sections,
  }
}
