// Which types of statistic tiles the dashboard shows (filter buttons), remembered per browser.

import { reactive, watch } from 'vue'

export type Section = 'glucose' | 'insulin' | 'infusion'

export const SECTIONS: { key: Section; label: string }[] = [
  { key: 'glucose', label: 'Glucose' },
  { key: 'insulin', label: 'Insulin' },
  { key: 'infusion', label: 'Infusion sets' },
]

const STORAGE_KEY = 'glucose.dashboard.sections'

function load(): Record<Section, boolean> {
  const all: Record<Section, boolean> = { glucose: true, insulin: true, infusion: true }
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}')
    for (const key of Object.keys(all) as Section[]) {
      if (typeof saved[key] === 'boolean') all[key] = saved[key]
    }
  } catch {
    /* storage unavailable: show everything */
  }
  return all
}

export const shownSections = reactive(load())

watch(shownSections, (v) => {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(v))
  } catch {
    /* ignore */
  }
})
