// Chart colours by role, light and dark (each mode selected and validated separately).
// Categorical slots and chrome: the dataviz reference palette. Glucose range scale:
// diverging, red arm (lows) | neutral grey (in range) | amber arm (highs); validated with
// the dataviz palette validator for CVD and normal-vision separation in both modes.

import { computed, ref, watchEffect } from 'vue'

export interface Palette {
  surface: string
  ink: string
  ink2: string
  muted: string
  grid: string
  axis: string
  /** Fixed entity colours, never reassigned: glucose, bolus, carbs, basal. */
  glucose: string
  bolus: string
  carbs: string
  basal: string
  /** Infusion set changes (categorical slot 7, violet). */
  setChange: string
  /** Custom notes (categorical slot 3, aqua). */
  note: string
  bands: { veryLow: string; low: string; inRange: string; high: string; veryHigh: string }
  targetFill: string
  agp: { outer: string; inner: string; median: string }
  good: string
  critical: string
}

const LIGHT: Palette = {
  surface: '#fcfcfb',
  ink: '#0b0b0b',
  ink2: '#52514e',
  muted: '#898781',
  grid: '#e1e0d9',
  axis: '#c3c2b7',
  glucose: '#2a78d6',
  bolus: '#eb6834',
  carbs: '#1baf7a',
  basal: '#eda100',
  setChange: '#6250d6',
  note: '#1baf7a',
  bands: {
    veryLow: '#9b1c1c',
    low: '#e34948',
    inRange: '#a3a29b',
    high: '#eda100',
    veryHigh: '#a86400',
  },
  targetFill: 'rgba(163, 162, 155, 0.14)',
  agp: { outer: '#cde2fb', inner: '#86b6ef', median: '#1c5cab' },
  good: '#006300',
  critical: '#d03b3b',
}

const DARK: Palette = {
  surface: '#1a1a19',
  ink: '#f0efec',
  ink2: '#c3c2b7',
  muted: '#898781',
  grid: '#2c2c2a',
  axis: '#383835',
  glucose: '#3987e5',
  bolus: '#d95926',
  carbs: '#199e70',
  basal: '#c98500',
  setChange: '#9085e9',
  note: '#199e70',
  bands: {
    veryLow: '#ad2f2f',
    low: '#e27070',
    inRange: '#5f5e5a',
    high: '#c88a14',
    veryHigh: '#8f5600',
  },
  targetFill: 'rgba(137, 135, 129, 0.16)',
  agp: { outer: '#104281', inner: '#1c5cab', median: '#86b6ef' },
  good: '#0ca30c',
  critical: '#d03b3b',
}

// Theme setting, per device (localStorage): 'dark' (default), 'light', or 'auto' (follow the
// device's colour-scheme preference). index.html applies the stored value before the app
// loads, to avoid a flash of the wrong theme.
export type ThemePref = 'dark' | 'light' | 'auto'
const STORAGE_KEY = 'glucose.theme'

function loadPref(): ThemePref {
  try {
    const v = localStorage.getItem(STORAGE_KEY)
    if (v === 'dark' || v === 'light' || v === 'auto') return v
  } catch {
    /* storage unavailable */
  }
  return 'dark'
}

export const themePref = ref<ThemePref>(loadPref())

const media = window.matchMedia('(prefers-color-scheme: dark)')
const systemDark = ref(media.matches)
media.addEventListener('change', (e) => (systemDark.value = e.matches))

export const isDark = computed(() =>
  themePref.value === 'auto' ? systemDark.value : themePref.value === 'dark',
)

export function setThemePref(pref: ThemePref) {
  themePref.value = pref
  try {
    localStorage.setItem(STORAGE_KEY, pref)
  } catch {
    /* storage unavailable: applies for this visit only */
  }
}

// Keep <html data-theme> in step with the setting (no attribute = automatic).
watchEffect(() => {
  const root = document.documentElement
  if (themePref.value === 'auto') root.removeAttribute('data-theme')
  else root.setAttribute('data-theme', themePref.value)
})

export const palette = computed(() => (isDark.value ? DARK : LIGHT))
