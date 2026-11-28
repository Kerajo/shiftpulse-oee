import type { Reason, ShiftChoice } from './api'

export interface ReportMetrics {
  shift_count: number
  stop_count: number
  produced: number
  good: number
  rejected: number
  target_good: number
  run_seconds: number
  downtime_seconds: number
  break_seconds: number
  missing_seconds: number
  observed_planned_seconds: number
  ideal_produced_seconds: number
  ideal_good_seconds: number
  performance_loss_seconds: number
  quality_loss_seconds: number
  oee: number | null
  plan_ratio: number | null
  reject_ratio: number | null
  coverage: number | null
}

export interface ReportShift extends ShiftChoice, ReportMetrics {
  product: string
  start: string
  end: string
}

export interface ShiftReportData {
  available: { date_from: string | null; date_to: string | null; machine_ids: string[] }
  totals: ReportMetrics
  machines: (ReportMetrics & { machine_id: string; products: string[] })[]
  shifts: ReportShift[]
  reasons: {
    category: Reason
    duration_seconds: number
    stops: (ShiftChoice & { record_id: string; start: string; end: string; duration_seconds: number })[]
  }[]
}

export async function getShiftReport(from: string, to: string, machine: string, signal: AbortSignal): Promise<ShiftReportData> {
  const query = new URLSearchParams()
  if (from) query.set('date_from', from)
  if (to) query.set('date_to', to)
  if (machine) query.set('machine_id', machine)
  const response = await fetch('/api/reports/shifts?' + query, { signal, cache: 'no-store' })
  if (!response.ok) throw new Error('Не удалось загрузить отчёт.')
  return response.json()
}
