// Glucose is stored and served as mg/dL; it is displayed in mmol/L.

export const MGDL_PER_MMOL = 18.016

export const toMmol = (mgdl: number) => mgdl / MGDL_PER_MMOL

export function fmtMmol(mgdl: number | null | undefined, digits = 1): string {
  return mgdl == null ? '–' : toMmol(mgdl).toFixed(digits)
}

export function fmtPct(value: number | null | undefined, digits = 1): string {
  return value == null ? '–' : `${value.toFixed(digits)}%`
}

/** Consensus thresholds in mg/dL (same as backend app/metrics.py). */
export const THRESHOLDS = { veryLow: 54, low: 70, tightHigh: 140, high: 180, veryHigh: 250 }

/** Target range for chart bands, mmol/L. */
export const TARGET_MMOL = { low: 3.9, high: 10.0 }

export const TREND_ARROWS: Record<string, string> = {
  DoubleUp: '⇈',
  SingleUp: '↑',
  FortyFiveUp: '↗',
  Flat: '→',
  FortyFiveDown: '↘',
  SingleDown: '↓',
  DoubleDown: '⇊',
}

export const TREND_LABELS: Record<string, string> = {
  DoubleUp: 'rising fast',
  SingleUp: 'rising',
  FortyFiveUp: 'rising slowly',
  Flat: 'steady',
  FortyFiveDown: 'falling slowly',
  SingleDown: 'falling',
  DoubleDown: 'falling fast',
}

const timeFmt = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' })
const dateTimeFmt = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
})

export const fmtTime = (ms: number) => timeFmt.format(ms)
export const fmtDateTime = (ms: number) => dateTimeFmt.format(ms)

export function fmtAge(seconds: number): string {
  if (seconds < 90) return 'just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 90) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  return hours < 48 ? `${hours} h ago` : `${Math.round(hours / 24)} days ago`
}
