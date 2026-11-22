<script setup lang="ts">
// The one filter row: rolling presets or a custom date range (plain HTML controls).
import { computed } from 'vue'

import { type Preset, PRESETS, range, setPreset, windowState } from '../window'

const options: { value: Preset; label: string }[] = [
  ...PRESETS.map((p) => ({ value: p.value, label: p.label })),
  { value: 'custom', label: 'Custom' },
]

/** yyyy-mm-dd in local time, as <input type="date"> expects. */
const toInput = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const fromInput = (s: string) => {
  const [y, m, d] = s.split('-').map(Number)
  return new Date(y!, m! - 1, d!)
}
const today = computed(() => toInput(new Date(windowState.now)))

function choose(value: Preset) {
  if (value === 'custom' && !windowState.custom) {
    const { from, to } = range.value
    windowState.custom = [from, new Date(to.getTime() - 1)]
  }
  setPreset(value)
}

const customFrom = computed({
  get: () => (windowState.custom ? toInput(windowState.custom[0]) : ''),
  set: (s: string) => {
    if (s && windowState.custom) windowState.custom = [fromInput(s), windowState.custom[1]]
  },
})
const customTo = computed({
  get: () => (windowState.custom ? toInput(windowState.custom[1]) : ''),
  set: (s: string) => {
    if (s && windowState.custom) windowState.custom = [windowState.custom[0], fromInput(s)]
  },
})

const dateFmt = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const label = computed(() => {
  const { from, to } = range.value
  return `${dateFmt.format(from)} – ${dateFmt.format(new Date(to.getTime() - 1))}`
})
</script>

<template>
  <div class="filters">
    <div class="segmented" role="radiogroup" aria-label="Time window">
      <button
        v-for="o in options"
        :key="o.value"
        type="button"
        role="radio"
        :aria-checked="windowState.preset === o.value"
        :class="{ active: windowState.preset === o.value }"
        @click="choose(o.value)"
      >
        {{ o.label }}
      </button>
    </div>
    <div v-if="windowState.preset === 'custom'" class="custom">
      <label>
        From
        <input v-model="customFrom" type="date" :max="customTo || today" />
      </label>
      <label>
        to
        <input v-model="customTo" type="date" :min="customFrom" :max="today" />
      </label>
    </div>
    <span class="muted range">{{ label }}</span>
  </div>
</template>

<style scoped>
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.segmented {
  display: inline-flex;
  padding: 3px;
  gap: 2px;
  border-radius: 10px;
  background: var(--hairline);
}
.segmented button {
  font: inherit;
  font-size: 0.875rem;
  border: none;
  background: transparent;
  color: var(--ink-2);
  padding: 5px 12px;
  border-radius: 7px;
  cursor: pointer;
}
.segmented button:hover {
  color: var(--ink);
}
.segmented button.active {
  background: var(--surface);
  color: var(--ink);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12);
}
.segmented button:focus-visible,
.custom input:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 1px;
}
.custom {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 0.875rem;
  color: var(--ink-2);
}
.custom input {
  font: inherit;
  color: var(--ink);
  background: var(--surface);
  border: 1px solid var(--hairline);
  border-radius: 6px;
  padding: 3px 6px;
  margin-left: 4px;
}
.range {
  font-size: 0.875rem;
}
</style>
