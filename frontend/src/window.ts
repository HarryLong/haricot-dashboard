// The time window shared by every chart on a page (one filter row scopes everything).

import { computed, reactive } from 'vue'

import type { Range } from './api'

export type Preset = '24h' | '7d' | '14d' | '30d' | '90d' | 'custom'

export const PRESETS: { value: Preset; label: string; hours: number }[] = [
  { value: '24h', label: '24 h', hours: 24 },
  { value: '7d', label: '7 d', hours: 24 * 7 },
  { value: '14d', label: '14 d', hours: 24 * 14 },
  { value: '30d', label: '30 d', hours: 24 * 30 },
  { value: '90d', label: '90 d', hours: 24 * 90 },
]

const STORAGE_KEY = 'glucose.window'

function loadPreset(): Preset {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved && PRESETS.some((p) => p.value === saved)) return saved as Preset
  } catch {
    /* storage unavailable: use the default */
  }
  return '14d'
}

export const windowState = reactive({
  preset: loadPreset(),
  custom: null as [Date, Date] | null,
  /** Advances every minute so rolling windows move with time. */
  now: Date.now(),
})

setInterval(() => (windowState.now = Date.now()), 60_000)

export function setPreset(preset: Preset) {
  windowState.preset = preset
  if (preset !== 'custom') {
    try {
      localStorage.setItem(STORAGE_KEY, preset)
    } catch {
      /* ignore */
    }
  }
}

/** The active [from, to) range. Rolling windows end at the next full minute. */
export const range = computed<Range>(() => {
  if (windowState.preset === 'custom' && windowState.custom) {
    const [start, end] = windowState.custom
    const from = new Date(start.getFullYear(), start.getMonth(), start.getDate())
    const to = new Date(end.getFullYear(), end.getMonth(), end.getDate() + 1)
    return { from, to }
  }
  const preset = PRESETS.find((p) => p.value === windowState.preset) ?? PRESETS[2]!
  const to = new Date(Math.ceil(windowState.now / 60_000) * 60_000)
  return { from: new Date(to.getTime() - preset.hours * 3_600_000), to }
})

/** Stable query-key part for a range. */
export const rangeKey = (r: Range) => [r.from.getTime(), r.to.getTime()]
