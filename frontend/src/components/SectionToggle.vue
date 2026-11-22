<script setup lang="ts">
// Section heading that collapses/expands its section (state remembered per device).
// Put it inside the section's <h2>; the section body uses useCollapsed(id) with v-if.
import { useCollapsed } from '../collapse'

const props = defineProps<{ id: string; title: string }>()
const collapsed = useCollapsed(props.id)
</script>

<template>
  <button
    type="button"
    class="section-toggle"
    :aria-expanded="!collapsed"
    :aria-controls="`${id}-body`"
    @click="collapsed = !collapsed"
  >
    <svg class="chevron" :class="{ closed: collapsed }" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
      <path d="M4 6l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
    </svg>
    {{ title }}
  </button>
</template>

<style scoped>
.section-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font: inherit;
  font-weight: inherit;
  color: inherit;
  background: none;
  border: none;
  padding: 2px 4px 2px 0;
  margin: 0;
  cursor: pointer;
  text-align: left;
}
.section-toggle:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
  border-radius: 4px;
}
.chevron {
  flex: none;
  color: var(--muted);
  transition: transform 0.15s;
}
.chevron.closed {
  transform: rotate(-90deg);
}
.section-toggle:hover .chevron {
  color: var(--ink);
}
</style>
