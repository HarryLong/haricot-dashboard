<script setup lang="ts">
// Small (i) button with an explanation panel. Hover shows it; click/tap pins it open
// (touch, keyboard). Escape or a click elsewhere closes it.
import { nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'

defineProps<{ label: string }>() // accessible name, e.g. "About GRI"

const hovering = ref(false)
const pinned = ref(false)
const open = ref(false)
const alignRight = ref(false)
const root = ref<HTMLElement>()
const id = useId()

const PANEL_WIDTH = 300

function onDocClick(e: MouseEvent) {
  if (!root.value?.contains(e.target as Node)) pinned.value = false
}
function onKey(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    pinned.value = false
    hovering.value = false
  }
}

watch([hovering, pinned], async () => {
  const next = hovering.value || pinned.value
  if (next && !open.value) {
    const rect = root.value?.getBoundingClientRect()
    alignRight.value = !!rect && rect.left + PANEL_WIDTH > window.innerWidth - 16
  }
  open.value = next
  await nextTick()
})

watch(pinned, (p) => {
  if (p) {
    document.addEventListener('click', onDocClick)
    document.addEventListener('keydown', onKey)
  } else {
    document.removeEventListener('click', onDocClick)
    document.removeEventListener('keydown', onKey)
  }
})
onBeforeUnmount(() => {
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('keydown', onKey)
})
</script>

<template>
  <span ref="root" class="info" @mouseenter="hovering = true" @mouseleave="hovering = false">
    <button
      type="button"
      class="icon"
      :aria-label="label"
      :aria-expanded="open"
      :aria-controls="id"
      @click.stop="pinned = !pinned"
      @keydown.esc="pinned = false"
    >
      i
    </button>
    <div v-if="open" :id="id" class="panel" :class="{ right: alignRight }" role="note">
      <slot />
    </div>
  </span>
</template>

<style scoped>
.info {
  position: relative;
  display: inline-flex;
  vertical-align: middle;
  margin-left: 6px;
}
.icon {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  border: 1px solid var(--muted);
  background: transparent;
  color: var(--ink-2);
  font: italic 600 10px/1 Georgia, 'Times New Roman', serif;
  padding: 0;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.icon:hover,
.icon[aria-expanded='true'] {
  border-color: var(--ink-2);
  color: var(--ink);
}
.icon:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
}
.panel {
  position: absolute;
  top: calc(100% + 6px);
  left: -8px;
  z-index: 20;
  width: min(300px, calc(100vw - 32px));
  padding: 10px 12px;
  background: var(--surface);
  color: var(--ink);
  border: 1px solid var(--hairline);
  border-radius: 8px;
  box-shadow: 0 6px 24px rgba(0, 0, 0, 0.18);
  font-size: 0.8rem;
  font-weight: 400;
  line-height: 1.45;
  text-align: left;
  white-space: normal;
}
.panel.right {
  left: auto;
  right: -8px;
}
.panel :deep(p) {
  margin: 0 0 6px;
}
.panel :deep(p:last-child) {
  margin-bottom: 0;
}
.panel :deep(table) {
  border-collapse: collapse;
  margin: 4px 0 6px;
  font-variant-numeric: tabular-nums;
}
.panel :deep(td) {
  padding: 1px 10px 1px 0;
}
.panel :deep(td:first-child) {
  color: var(--ink-2);
}
</style>
