// Typed access to the private API. All glucose values are mg/dL; timestamps are epoch ms.

export interface GlucoseSeries {
  bucket_minutes: number
  ts: number[]
  mgdl: number[]
}

export interface Latest {
  ts: number | null
  mgdl: number | null
  trend: string | null
  age_s: number | null
  delta_5min_mgdl: number | null
}

export interface Metrics {
  readings: number
  coverage_pct: number
  time_very_low_pct?: number
  time_low_pct?: number
  time_in_range_pct?: number
  time_in_tight_range_pct?: number
  time_high_pct?: number
  time_very_high_pct?: number
  mean_mgdl?: number
  sd_mgdl?: number
  cv_pct?: number
  gmi_pct?: number
  gmi_mmol_mol?: number
  gri?: number
  gri_hypo?: number
  gri_hyper?: number
  lbgi?: number
  hbgi?: number
  low_episodes?: number
  high_episodes?: number
}

export interface Agp {
  slot_minutes: number
  minutes: number[]
  p5: (number | null)[]
  p25: (number | null)[]
  p50: (number | null)[]
  p75: (number | null)[]
  p95: (number | null)[]
  days: number
}

export interface InsulinDay {
  date: string
  basal_u: number | null
  bolus_u: number | null
  total_u: number | null
  bolus_from_rows_u: number
  basal_from_segments_u: number
  carbs_g: number
  bolus_count: number
  /** null = Glooko has no daily row for this day (e.g. last, partial day of an export) */
  consistent: boolean | null
}

export interface Insulin {
  boluses: { ts: number[]; units: number[]; carbs_g: (number | null)[] }
  basal: { ts: number[]; duration_min: number[]; rate_u_per_h: number[] }
  pump_events: { ts: number; type: string }[]
  days: InsulinDay[]
}

export interface InfusionChange {
  id: number
  ts: number
  note: string | null
}

export interface InfusionStatus {
  last_change: InfusionChange | null
  interval_days: number
  age_s?: number
  due_at: number | null
  /** negative = overdue */
  due_in_s: number | null
}

export interface InfusionHistory {
  interval_days: number
  changes: (InfusionChange & { interval_days: number | null })[]
  stats: {
    count: number
    intervals: number
    mean_days: number | null
    median_days: number | null
    min_days: number | null
    max_days: number | null
    late: number
  }
}

export interface Note {
  id: number
  ts: number
  text: string
}

export interface ImportRun {
  id: number
  kind: string
  started_at: number
  finished_at: number | null
  /** Per-kind counts from the importer (see backend glooko.store), plus `file`. */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- shape owned by the backend
  counts: Record<string, any> | null
  error: string | null
}

export interface Span {
  count: number
  first: number | null
  last: number | null
}

export interface DataSummary {
  glucose_gdh: Span
  glucose_glooko: Span
  boluses: Span
  basal: Span
  pump_events: Span
  daily_totals: { count: number; first: string | null; last: string | null }
  last_reading_age_s: number | null
  gaps_7d: { from: number; to: number | null; minutes: number }[]
}

export interface BackupStatus {
  latest: { file: string; ts: number; age_s: number; bytes: number } | null
  daily_count: number
  monthly_count: number
  daily_keep: number
  monthly_keep: number
  stale_after_s: number
  last_download: { ts: number; age_s: number; file: string | null } | null
}

/** Plain link target (browser download with the Access cookie), not fetched by script. */
export const BACKUP_DOWNLOAD_URL = '/api/backups/latest'

export interface UserSettings {
  infusion_set_interval_days: number
}

/** The Cloudflare Access session expired (API calls get redirected to the login page). */
export class SessionExpired extends Error {}

export async function request<T>(
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE',
  path: string,
  params: Record<string, string> = {},
  body?: unknown,
): Promise<T> {
  const url = new URL(path, window.location.origin)
  for (const [k, v] of Object.entries(params)) url.searchParams.set(k, v)
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let response: Response
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      redirect: 'manual',
    })
  } catch {
    // A redirect to the Access login on another origin surfaces as a network error.
    throw new SessionExpired('Session expired')
  }
  if (response.type === 'opaqueredirect' || response.status === 403) {
    throw new SessionExpired('Session expired')
  }
  if (!response.ok) {
    let detail = ''
    try {
      detail = JSON.stringify((await response.json()).detail ?? '')
    } catch {
      /* no JSON body */
    }
    throw new Error(`${response.status} ${path} ${detail}`.trim())
  }
  return response.status === 204 ? (undefined as T) : ((await response.json()) as T)
}

const get = <T>(path: string, params: Record<string, string> = {}) =>
  request<T>('GET', path, params)

/** Upload a Glooko export: the zip is the raw body (application/zip, see backend data_api.py). */
async function uploadGlooko(file: File): Promise<ImportRun> {
  const url = new URL('/api/import/glooko', window.location.origin)
  url.searchParams.set('filename', file.name)
  let response: Response
  try {
    response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/zip', Accept: 'application/json' },
      body: file,
      redirect: 'manual',
    })
  } catch {
    throw new SessionExpired('Session expired')
  }
  if (response.type === 'opaqueredirect' || response.status === 403) {
    throw new SessionExpired('Session expired')
  }
  const body = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(body.detail ?? `Upload failed (${response.status})`)
  return body as ImportRun
}

export interface Range {
  from: Date
  to: Date
}

const rangeParams = (r: Range) => ({ from: r.from.toISOString(), to: r.to.toISOString() })

export const api = {
  glucose: (r: Range) => get<GlucoseSeries>('/api/glucose', rangeParams(r)),
  latest: () => get<Latest>('/api/glucose/latest'),
  metrics: (r: Range) => get<Metrics>('/api/metrics', rangeParams(r)),
  agp: (r: Range) => get<Agp>('/api/agp', rangeParams(r)),
  insulin: (r: Range) => get<Insulin>('/api/insulin', rangeParams(r)),
  infusionStatus: () => get<InfusionStatus>('/api/infusion-sets/status'),
  /** All changes when no range is given. */
  infusionHistory: (r?: Range) => get<InfusionHistory>('/api/infusion-sets', r ? rangeParams(r) : {}),
  updateInfusionChange: (id: number, update: { ts?: string; note?: string }) =>
    request<InfusionChange>('PATCH', `/api/infusion-sets/${id}`, {}, update),
  recordInfusionChange: (change: { ts?: string; note?: string } = {}) =>
    request<{ change: InfusionChange; created: boolean; status: InfusionStatus }>(
      'POST',
      '/api/infusion-sets',
      {},
      change,
    ),
  deleteInfusionChange: (id: number) => request<void>('DELETE', `/api/infusion-sets/${id}`),
  /** All notes when no range is given. */
  notes: (r?: Range) => get<Note[]>('/api/notes', r ? rangeParams(r) : {}),
  addNote: (note: { ts?: string; text: string }) => request<Note>('POST', '/api/notes', {}, note),
  updateNote: (id: number, update: { ts?: string; text?: string }) =>
    request<Note>('PATCH', `/api/notes/${id}`, {}, update),
  deleteNote: (id: number) => request<void>('DELETE', `/api/notes/${id}`),
  uploadGlooko,
  importRuns: () => get<ImportRun[]>('/api/import/runs'),
  dataSummary: () => get<DataSummary>('/api/data/summary'),
  backups: () => get<BackupStatus>('/api/backups'),
  settings: () => get<UserSettings>('/api/settings'),
  saveSettings: (update: Partial<UserSettings>) =>
    request<UserSettings>('PUT', '/api/settings', {}, update),
}
