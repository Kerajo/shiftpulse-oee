import { stateLabels, type MachineState } from '../api'
import { duration, time } from '../format'
import type { PdfSection } from './types'

export type ReportTimeline = NonNullable<PdfSection['timeline']>

interface TimelineSegment {
  start: number
  end: number
  state: MachineState
  lengthLabel: string
  ongoing: boolean
}

export function reportTimeline(data: ReportTimeline) {
  const start = Date.parse(data.start)
  const end = Date.parse(data.end)
  const segments: TimelineSegment[] = []
  // В промежуточном протоколе конец шкалы — время на часах прогона.
  // Длительность открытого интервала учитываем только до этого момента в обоих форматах отчёта.
  for (const part of data.intervals) {
    const from = Math.max(start, Date.parse(part.start))
    const to = Math.min(end, Date.parse(part.end))
    if (to <= from) continue
    const seconds = (to - from) / 1000
    segments.push({
      start: from, end: to, state: part.state,
      lengthLabel: seconds < 60 ? Math.floor(seconds) + ' с' : duration(seconds),
      ongoing: Boolean(data.ongoing && part === data.intervals.at(-1) && to === end),
    })
  }
  const state = data.intervals.at(-1)?.state
  const initialLabel = end > start ? null
    : time(start, start % 60000 !== 0) + (state ? ' · ' + stateLabels[state] : '')
  return { start, end, segments, initialLabel }
}
