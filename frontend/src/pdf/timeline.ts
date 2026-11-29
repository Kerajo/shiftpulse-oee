import type { Content } from 'pdfmake/interfaces'
import { stateLabels, type MachineState } from '../api'
import { duration, time } from '../format'
import type { PdfSection } from './types'

const stateColors: Record<MachineState, string> = {
  RUN: '#deeffa', STOP: '#c93832', BREAK: '#bbb7a7', NO_SIGNAL: '#aa94cf',
}

const clock = (ms: number) => time(ms, ms % 60000 !== 0)

export function drawTimeline(data: NonNullable<PdfSection['timeline']>, width: number): Content[] {
  const start = Date.parse(data.start)
  const end = Date.parse(data.end)
  const span = end - start
  if (!(span > 0)) {
    const state = data.intervals.at(-1)?.state
    return [{ text: state ? clock(start) + ' · ' + stateLabels[state] : clock(start) }]
  }
  const at = (ms: number) => (ms - start) / span * width
  const shapes = [`<rect width="${width}" height="16" fill="#F1F2F0"/>`]
  const details: Content[] = []
  const states = new Set<MachineState>()
  for (const part of data.intervals) {
    const from = Math.max(start, Date.parse(part.start))
    const to = Math.min(end, Date.parse(part.end))
    if (to <= from) continue
    states.add(part.state)
    shapes.push(`<rect x="${at(from)}" width="${at(to) - at(from)}" height="16" fill="${stateColors[part.state]}"/>`)
    if (part.state === 'RUN') continue
    const elapsed = (to - from) / 1000
    const length = elapsed < 60 ? Math.floor(elapsed) + ' с' : duration(elapsed)
    const ongoing = data.ongoing && part === data.intervals.at(-1) && to === end
    details.push({ text: [
      { text: '■  ', color: stateColors[part.state] },
      { text: clock(from) + '–' + clock(to), bold: true },
      '   ' + stateLabels[part.state] + ' · ' + length + (ongoing ? ' · продолжается' : ''),
    ], margin: [0, 3, 0, 0], fontSize: 9 })
  }

  // Use clock-aligned ticks and reserve room for both end labels on partial runs.
  const steps = [1, 5, 15, 30, 60, 300, 600, 900, 1800, 3600, 7200, 14400, 21600, 43200, 86400]
  const step = (steps.find(seconds => seconds * 1000 >= span / 8) ?? 86400) * 1000
  const tick = (ms: number, anchor: 'start' | 'middle' | 'end') => {
    const x = at(ms)
    shapes.push(`<path d="M ${x} 0 V 20" stroke="#707A79" stroke-width="0.55"/>`,
      `<text x="${x}" y="30" text-anchor="${anchor}" font-size="8.5" font-family="Inter" fill="#49534F">${clock(ms)}</text>`)
  }
  tick(start, 'start')
  for (let ms = (Math.floor(start / step) + 1) * step; ms < end; ms += step) {
    if (at(ms) >= 45 && width - at(ms) >= 45) tick(ms, 'middle')
  }
  tick(end, 'end')
  return [{
    unbreakable: true, stack: [
      { svg: `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="34">${shapes.join('')}</svg>`, width },
      { text: Array.from(states, state => [
        { text: '■ ', color: stateColors[state] }, { text: stateLabels[state] + '     ', color: '#58615C' },
      ]).flat(), fontSize: 8.5 },
    ], margin: [0, 3, 0, 3],
  }, ...details]
}
