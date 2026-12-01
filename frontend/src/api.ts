export const categoryLabels = {
  breakdown: 'Поломка',
  changeover: 'Переналадка',
  material: 'Ожидание сырья',
  other: 'Иное',
  unclassified: 'На разборе',
} as const

export type Reason = keyof typeof categoryLabels
export type Category = Exclude<Reason, 'unclassified'>
export const categories = ['breakdown', 'changeover', 'material', 'other'] as const

export const stateLabels = { RUN: 'Работа', STOP: 'Простой', BREAK: 'Перерыв', NO_SIGNAL: 'Нет связи' } as const
export type MachineState = keyof typeof stateLabels

export interface Interval {
  record_id: string
  start: string
  end: string
  state: MachineState
  seconds: number
}

export interface StopListItem {
  record_id: string
  start: string
  end: string
  duration_seconds: number
  category: Category | null
  suggested_category: Category | null
  decision: Category | null
  needs_clarification?: boolean
}

export interface ShiftSummary {
  machine_id: string
  shift_id: string
  product: string
  start: string
  end: string
  planned_seconds: number
  missing_seconds: number
  coverage: number
  quality_scope: 'whole_shift' | 'observed_cycles_only'
  run_seconds: number
  downtime_seconds: number
  ideal_cycle_s: number
  active_cavities: number
  target_good: number
  produced: number
  rejected: number
  good: number
  shortfall: number
  availability: number
  performance: number
  quality: number
  oee: number
  intervals: Interval[]
  stops: StopListItem[]
  minutes_by_category: Record<Reason, number>
}

export interface Suggestion {
  category: Category | null
  explanation: string
  needs_clarification: boolean
  status: 'ok' | 'error'
  provider?: 'openai' | 'ollama' | 'local' | null
  model?: string | null
}

export interface StopDetail {
  record_id: string
  start: string
  end: string
  duration_seconds: number
  messages: { record_id: string; time: string; message: string }[]
  notes: { record_id: string; start: string; end: string; comment: string }[]
  suggestion: Suggestion | null
  decision: Category | null
}

export interface RunSnapshot {
  run_id: string
  web_managed: boolean
  speed_multiplier: 1 | 2
  machine_id: string
  shift_id: string
  state: MachineState | null
  occurred_at: string | null
  as_of?: string | null
  cycles: number
  produced: number
  downtime_seconds: number
  finished: boolean
}

export interface RunEvent {
  seq: number
  type: 'state_changed' | 'cycle_completed' | 'shift_finished'
  occurred_at: string
  state?: MachineState
  record_id?: string
  cycle_no?: number
  produced?: number
}

export interface RunDiagnostic {
  id: string
  stop_id: string
  type: 'machine_message' | 'master_note' | 'analysis_started' | 'analysis_result'
  occurred_at: string
  text: string
  suggestion?: Suggestion | null
}

export interface RunResponse {
  snapshot: RunSnapshot
  events: RunEvent[]
  next_after: number
  diagnostics: RunDiagnostic[]
  diagnostics_pending: boolean
  diagnostics_cleared?: boolean
}

export type ShiftChoice = Pick<ShiftSummary, 'machine_id' | 'shift_id'>
export interface Notice extends ShiftChoice {
  kind: 'confirm' | 'clarify' | 'unavailable' | 'finished'
  stop_id: string | null
  category: Category | null
  run_id: string | null
}
export const firstShift: ShiftChoice = { machine_id: 'TPA-01', shift_id: 'S01' }

// В таблице shifts смену определяет пара machine_id и shift_id: код смены может повторяться у разных станков.
export function sameShift(candidate: ShiftChoice | null | undefined, choice: ShiftChoice) {
  return candidate?.shift_id === choice.shift_id && candidate.machine_id === choice.machine_id
}

export function overviewUrl(shift: ShiftChoice, stopId?: string) {
  const query = new URLSearchParams()
  if (!sameShift(shift, firstShift)) {
    query.set('machine', shift.machine_id)
    query.set('shift', shift.shift_id)
  }
  if (stopId) query.set('stop', stopId)
  return query.size ? '/?' + query : '/'
}

export function reportOverviewUrl(shift: ShiftChoice, stopId?: string) {
  const url = new URL(overviewUrl(shift, stopId), window.location.origin)
  url.searchParams.set('returnTo', window.location.pathname + window.location.search)
  return url.pathname + url.search + (stopId ? '#stop-heading' : '')
}

function shiftPath(shift: ShiftChoice) {
  return '/api/shifts/' + encodeURIComponent(shift.machine_id) + '/' + encodeURIComponent(shift.shift_id)
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

async function request<T>(path: string, method = 'GET', body?: object): Promise<T> {
  const response = await fetch(path, {
    method,
    cache: 'no-store',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })

  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    const message = typeof payload?.detail === 'string' ? payload.detail : `HTTP ${response.status}`
    throw new ApiError(response.status, message)
  }
  return response.json() as Promise<T>
}

function stopPath(shift: ShiftChoice, stopId: string) {
  return `${shiftPath(shift)}/stops/${encodeURIComponent(stopId)}`
}

export const api = {
  notifications: () => request<Notice[]>('/api/notifications'),
  shifts: () => request<ShiftChoice[]>('/api/shifts'),
  shift: (shift: ShiftChoice) => request<ShiftSummary>(shiftPath(shift)),
  stop: (shift: ShiftChoice, id: string) => request<StopDetail>(stopPath(shift, id)),
  suggest: (shift: ShiftChoice, id: string, reuse = false) => request<Suggestion>(`${stopPath(shift, id)}/suggestion${reuse ? '?reuse=true' : ''}`, 'POST'),
  decide: (shift: ShiftChoice, id: string, category: Category) => request<unknown>(`${stopPath(shift, id)}/decision`, 'PUT', { category }),
  startRun: (shift: ShiftChoice, speed: 1 | 2 = 1) =>
    request<RunSnapshot>('/api/runs/start', 'POST', { ...shift, speed_multiplier: speed }),
  setRunSpeed: (id: string, speed: 1 | 2) =>
    request<{ speed_multiplier: 1 | 2 }>(`/api/runs/${encodeURIComponent(id)}/speed`, 'PUT', { speed_multiplier: speed }),
  runOptions: () => request<ShiftChoice[]>('/api/runs/options'),
  latestRun: async (shift?: ShiftChoice) => {
    const query = shift ? '?' + new URLSearchParams({ machine_id: shift.machine_id, shift_id: shift.shift_id }) : ''
    const result = await request<RunSnapshot | { snapshot: RunSnapshot | null } | null>('/api/runs/latest' + query)
    return result && 'snapshot' in result ? result.snapshot : result
  },
  run: async (id: string, after: number) => {
    const path = '/api/runs/' + encodeURIComponent(id)
    const response = await request<RunResponse>(`${path}?after=${after}`)
    if (response.diagnostics_cleared) {
      return request<RunResponse>(`${path}/diagnostics/restore?after=${after}`, 'POST')
    }
    return response
  },
}
