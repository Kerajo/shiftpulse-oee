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

export const stateLabels = { RUN: 'Работа', STOP: 'Простой', BREAK: 'Перерыв' } as const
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
}

const base = '/api/shifts/TPA-01/S01'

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

function stopPath(stopId: string) {
  return `${base}/stops/${encodeURIComponent(stopId)}`
}

export const api = {
  shift: () => request<ShiftSummary>(base),
  stop: (id: string) => request<StopDetail>(stopPath(id)),
  suggest: (id: string) => request<Suggestion>(`${stopPath(id)}/suggestion`, 'POST'),
  decide: (id: string, category: Category) => request<unknown>(`${stopPath(id)}/decision`, 'PUT', { category }),
  startRun: () => request<RunSnapshot>('/api/runs/start', 'POST'),
  latestRun: async () => {
    const result = await request<RunSnapshot | { snapshot: RunSnapshot | null } | null>('/api/runs/latest')
    return result && 'snapshot' in result ? result.snapshot : result
  },
  run: (id: string, after: number) => request<RunResponse>(`/api/runs/${encodeURIComponent(id)}?after=${after}`),
}
