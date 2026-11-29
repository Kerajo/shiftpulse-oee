import type { Interval, RunEvent, RunSnapshot, ShiftSummary } from './api'

// Смены состояния берём из replay_events.
// Последний интервал тянется до времени прогона из replay_runs, даже если во время простоя новые циклы не приходят.
export function getRunProgress(run: RunSnapshot | null, events: RunEvent[], shift: ShiftSummary | null) {
  const asOf = run?.as_of ?? run?.occurred_at
  if (!run || !shift || !asOf) return null
  const start = Date.parse(shift.start)
  const end = Date.parse(shift.end)
  const through = Math.min(end, Math.max(start, Date.parse(asOf)))
  const span = end - start
  if (!(span > 0) || !Number.isFinite(through)) return null

  const durations = { RUN: 0, STOP: 0, BREAK: 0, NO_SIGNAL: 0 }
  const intervals: Interval[] = []
  const changes = events.filter(event => event.type === 'state_changed')
  for (const [index, change] of changes.entries()) {
    if (!change.state) continue
    const from = Math.max(start, Date.parse(change.occurred_at))
    const next = changes[index + 1]
    const until = next ? Math.min(through, Date.parse(next.occurred_at)) : through
    const elapsed = Math.max(0, until - from)
    durations[change.state] += elapsed / 1000
    if (from <= through) intervals.push({
      record_id: change.record_id ?? String(change.seq), state: change.state,
      start: change.occurred_at, end: new Date(until).toISOString(), seconds: elapsed / 1000,
    })
  }

  // Доступность за прошедшую часть смены — доля работы во времени RUN + STOP.
  // Производительность — нормативное время выпуска из replay_runs.produced и shifts.source.shift, делённое на секунды RUN.
  const plannedSoFar = durations.RUN + durations.STOP
  const idealSeconds = run.produced * shift.ideal_cycle_s / shift.active_cavities
  return {
    value: (through - start) / span,
    intervals,
    availability: plannedSoFar > 0 ? durations.RUN / plannedSoFar : null,
    performance: durations.RUN > 0 ? idealSeconds / durations.RUN : null,
  }
}
