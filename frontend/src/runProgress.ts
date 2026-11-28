import type { MachineState, RunEvent, RunSnapshot, ShiftSummary } from './api'

// The emulator's clock can advance during a stop even when no cycle arrives.
export function getRunProgress(run: RunSnapshot | null, events: RunEvent[], shift: ShiftSummary | null) {
  const asOf = run?.as_of ?? run?.occurred_at
  if (!run || !shift || !asOf) return null
  const start = Date.parse(shift.start)
  const end = Date.parse(shift.end)
  const through = Math.min(end, Math.max(start, Date.parse(asOf)))
  const span = end - start
  if (!(span > 0) || !Number.isFinite(through)) return null

  const durations = { RUN: 0, STOP: 0, BREAK: 0 }
  const segments: { key: number; state: MachineState; width: number }[] = []
  const changes = events.filter(event => event.type === 'state_changed')
  for (const [index, change] of changes.entries()) {
    if (!change.state) continue
    const from = Math.max(start, Date.parse(change.occurred_at))
    const next = changes[index + 1]
    const until = next ? Math.min(through, Date.parse(next.occurred_at)) : through
    const elapsed = Math.max(0, until - from)
    durations[change.state] += elapsed / 1000
    segments.push({ key: change.seq, state: change.state, width: 100 * elapsed / span })
  }

  const plannedSoFar = durations.RUN + durations.STOP
  const idealSeconds = run.produced * shift.ideal_cycle_s / shift.active_cavities
  return {
    value: (through - start) / span,
    segments,
    availability: plannedSoFar > 0 ? durations.RUN / plannedSoFar : null,
    performance: durations.RUN > 0 ? idealSeconds / durations.RUN : null,
  }
}
