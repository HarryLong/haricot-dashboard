<script setup lang="ts">
// Type filter buttons for the dashboard's statistics groups (toggle buttons).
import { SECTIONS, shownSections } from '../sections'
</script>

<template>
  <div class="filter" role="group" aria-label="Show statistics for">
    <span class="muted label">Show</span>
    <button
      v-for="s in SECTIONS"
      :key="s.key"
      type="button"
      :aria-pressed="shownSections[s.key]"
      :class="{ on: shownSections[s.key] }"
      @click="shownSections[s.key] = !shownSections[s.key]"
    >
      <span class="check" aria-hidden="true">{{ shownSections[s.key] ? '✓' : '' }}</span>
      {{ s.label }}
    </button>
  </div>
</template>

<style scoped>
.filter {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.label {
  font-size: 0.875rem;
  margin-right: 4px;
}
button {
  font: inherit;
  font-size: 0.875rem;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 12px 4px 8px;
  border-radius: 999px;
  border: 1px solid var(--hairline);
  background: transparent;
  color: var(--muted);
  cursor: pointer;
}
button.on {
  color: var(--ink);
  background: var(--surface);
  border-color: var(--ink-2);
  font-weight: 600;
}
button:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
}
.check {
  display: inline-block;
  width: 1em;
  text-align: center;
}
</style>
