import type { Content } from 'pdfmake/interfaces'
import { stateLabels, type MachineState } from '../api'
import { time } from '../format'
import { reportTimeline, type ReportTimeline } from './timelineData'

const stateColors: Record<MachineState, string> = {
  RUN: '#deeffa', STOP: '#c93832', BREAK: '#bbb7a7', NO_SIGNAL: '#aa94cf',
}

const clock = (ms: number) => time(ms, ms % 60000 !== 0)

export function drawTimeline(data: ReportTimeline, width: number): Content[] {
  const { start, end, segments, initialLabel } = reportTimeline(data)
  if (initialLabel !== null) return [{ text: initialLabel }]
  const span = end - start
  const at = (ms: number) => (ms - start) / span * width
  const shapes = [`<rect width="${width}" height="16" fill="#F1F2F0"/>`]
  const details: Content[] = []
  const states = new Set<MachineState>()
  for (const segment of segments) {
    const { state, start: from, end: to } = segment
    states.add(state)
    shapes.push(`<rect x="${at(from)}" width="${at(to) - at(from)}" height="16" fill="${stateColors[state]}"/>`)
    if (state === 'RUN') continue
    details.push({ text: [
      { text: '■  ', color: stateColors[state] },
      { text: clock(from) + '–' + clock(to), bold: true },
      '   ' + stateLabels[state] + ' · ' + segment.lengthLabel + (segment.ongoing ? ' · продолжается' : ''),
    ], margin: [0, 3, 0, 0], fontSize: 9 })
  }

  // Деления привязаны к часам станка. У краёв оставляем место для времени начала и конца прогона.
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
