import type { ReportShift, ShiftReportData } from './reportApi'

export type ReportSort = 'shift_id' | 'start' | 'oee' | 'plan_ratio' | 'downtime_seconds'
export type SortDirection = 'asc' | 'desc'

const nameOrder = new Intl.Collator('ru', { numeric: true })

export function orderShifts(shifts: ReportShift[], key: ReportSort, direction: SortDirection) {
  const sign = direction === 'asc' ? 1 : -1
  return [...shifts].sort((a, b) => {
    if (key === 'shift_id') {
      return nameOrder.compare(a.shift_id, b.shift_id) * sign || a.machine_id.localeCompare(b.machine_id)
    }
    const x = key === 'start' ? Date.parse(a.start) : a[key]
    const y = key === 'start' ? Date.parse(b.start) : b[key]
    if (x === null && y !== null) return 1
    if (y === null && x !== null) return -1
    const delta = x !== null && y !== null ? x - y : 0
    return delta * sign || a.shift_id.localeCompare(b.shift_id) || a.machine_id.localeCompare(b.machine_id)
  })
}

export function highestRejectShifts(chronological: ReportShift[]) {
  return chronological
    .filter((row): row is ReportShift & { reject_ratio: number } => row.reject_ratio !== null && row.rejected > 0)
    .sort((a, b) => b.reject_ratio - a.reject_ratio || b.rejected - a.rejected)
    .slice(0, 3)
}

export function reasonsByMachine(data: ShiftReportData) {
  // Порядок причин общий для всех станков: в PDF значения одной причины стоят в одной строке.
  // Сохраняем категорию и при нулевом простое, иначе столбцы станков разойдутся.
  const categories = [...data.reasons].sort((a, b) => b.duration_seconds - a.duration_seconds)
  return data.machines.map(machine => {
    const reasons = categories.map(({ category, stops }) => {
      const records = stops.filter(stop => stop.machine_id === machine.machine_id)
      return { category, key: machine.machine_id + '-' + category, stops: records,
        seconds: records.reduce((sum, stop) => sum + stop.duration_seconds, 0) }
    })
    return { machine, reasons }
  })
}
