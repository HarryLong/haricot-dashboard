// Collapsed/expanded state of the dashboard sections, remembered per device.

import { computed, reactive, watch } from 'vue'

const STORAGE_KEY = 'glucose.collapsed'

function load(): Record<string, boolean> {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}')
    return typeof saved === 'object' && saved ? saved : {}
  } catch {
    return {}
  }
}

const collapsed = reactive<Record<string, boolean>>(load())

watch(collapsed, (v) => {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(v))
  } catch {
    /* storage unavailable: state lasts for this visit only */
  }
})

/** true when the section is collapsed (all sections start expanded). */
export function useCollapsed(id: string) {
  return computed({
    get: () => collapsed[id] === true,
    set: (value: boolean) => {
      collapsed[id] = value
    },
  })
}
