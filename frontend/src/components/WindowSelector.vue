<script setup lang="ts">
// The time window: rolling presets or a custom date range, plus "Compare" with a second
// period (previous period of the same length, or custom dates). Plain HTML controls.
import { computed } from 'vue'

import { type Preset, PRESETS, range, rangeB, setPreset, windowState } from '../window'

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

/** Two-way binding for one end of a [start, end] date pair. */
function dateModel(get: () => [Date, Date] | null, set: (v: [Date, Date]) => void, end: 0 | 1) {
  return computed({
    get: () => {
      const v = get()
      return v ? toInput(v[end]) : ''
    },
    set: (s: string) => {
      const v = get()
      if (!s || !v) return
      const next: [Date, Date] = [...v]
      next[end] = fromInput(s)
      set(next)
    },
  })
}
const customFrom = dateModel(() => windowState.custom, (v) => (windowState.custom = v), 0)
const customTo = dateModel(() => windowState.custom, (v) => (windowState.custom = v), 1)
const compareFrom = dateModel(() => windowState.compareCustom, (v) => (windowState.compareCustom = v), 0)
const compareTo = dateModel(() => windowState.compareCustom, (v) => (windowState.compareCustom = v), 1)

function chooseCompare(mode: 'previous' | 'custom') {
  if (mode === 'custom' && !windowState.compareCustom) {
    const { from, to } = rangeB.value // start from the previous period
    windowState.compareCustom = [from, new Date(to.getTime() - 1)]
  }
  windowState.compareMode = mode
}

const dateFmt = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const fmtRange = (r: { from: Date; to: Date }) =>
  `${dateFmt.format(r.from)} – ${dateFmt.format(new Date(r.to.getTime() - 1))}`
const label = computed(() => fmtRange(range.value))
const labelB = computed(() => fmtRange(rangeB.value))
</script>

<template>
  <div class="window">
    <div class="filters">
      <span v-if="windowState.compare" class="period a">A</span>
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
      <button
        type="button"
        class="compare-toggle"
        :aria-pressed="windowState.compare"
        :class="{ on: windowState.compare }"
        @click="windowState.compare = !windowState.compare"
      >
        {{ windowState.compare ? '✓ ' : '' }}Compare
      </button>
    </div>

    <div v-if="windowState.compare" class="filters">
      <span class="period b">B</span>
      <div class="segmented" role="radiogroup" aria-label="Compare with">
        <button
          type="button"
          role="radio"
          :aria-checked="windowState.compareMode === 'previous'"
          :class="{ active: windowState.compareMode === 'previous' }"
          @click="chooseCompare('previous')"
        >
          Previous period
        </button>
        <button
          type="button"
          role="radio"
          :aria-checked="windowState.compareMode === 'custom'"
          :class="{ active: windowState.compareMode === 'custom' }"
          @click="chooseCompare('custom')"
        >
          Custom
        </button>
      </div>
      <div v-if="windowState.compareMode === 'custom'" class="custom">
        <label>
          From
          <input v-model="compareFrom" type="date" :max="compareTo || today" />
        </label>
        <label>
          to
          <input v-model="compareTo" type="date" :min="compareFrom" :max="today" />
        </label>
      </div>
      <span class="muted range">{{ labelB }}</span>
    </div>
  </div>
</template>

<style scoped>
.window {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.period {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 6px;
  font-weight: 700;
  font-size: 0.85rem;
  border: 1px solid var(--ink-2);
  color: var(--ink);
}
.period.b {
  border-style: solid;
  background: var(--hairline);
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
.custom input:focus-visible,
.compare-toggle:focus-visible {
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
.compare-toggle {
  font: inherit;
  font-size: 0.875rem;
  padding: 4px 12px;
  border-radius: 999px;
  border: 1px solid var(--hairline);
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
}
.compare-toggle.on {
  color: var(--ink);
  border-color: var(--ink-2);
  background: var(--surface);
  font-weight: 600;
}
</style>
