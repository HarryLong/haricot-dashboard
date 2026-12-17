<script setup lang="ts">
// Settings window (native <dialog>: focus trap, Escape to close).
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { ref, watch } from 'vue'

import { api } from '../api'
import { isCheeseSite } from '../site'
import { setThemePref, type ThemePref, themePref } from '../theme'

const THEMES: { value: ThemePref; label: string }[] = [
  { value: 'dark', label: 'Dark' },
  { value: 'light', label: 'Light' },
  { value: 'auto', label: 'Automatic (follow device)' },
]

const dialog = ref<HTMLDialogElement>()
const client = useQueryClient()

// The cheese side only has the theme (no infusion sets there).
const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings, enabled: !isCheeseSite })
const interval = ref<number>(3)
watch(
  () => settings.data.value,
  (s) => s && (interval.value = s.infusion_set_interval_days),
  { immediate: true },
)

const save = useMutation({
  mutationFn: () => api.saveSettings({ infusion_set_interval_days: interval.value }),
  onSuccess: (s) => {
    client.setQueryData(['settings'], s)
    client.invalidateQueries({ queryKey: ['infusion-status'] })
    client.invalidateQueries({ queryKey: ['infusion-history'] })
    dialog.value?.close()
  },
})

function open() {
  save.reset()
  if (settings.data.value) interval.value = settings.data.value.infusion_set_interval_days
  dialog.value?.showModal()
}
defineExpose({ open })

const valid = () => interval.value >= 1 && interval.value <= 14 && (interval.value * 2) % 1 === 0
</script>

<template>
  <dialog ref="dialog" aria-labelledby="settings-title" @click.self="dialog?.close()">
    <form method="dialog" @submit.prevent="isCheeseSite ? dialog?.close() : valid() && save.mutate()">
      <h2 id="settings-title">Settings</h2>

      <fieldset class="theme">
        <legend>Theme</legend>
        <label v-for="t in THEMES" :key="t.value" class="radio">
          <input
            type="radio"
            name="theme"
            :value="t.value"
            :checked="themePref === t.value"
            @change="setThemePref(t.value)"
          />
          {{ t.label }}
        </label>
        <p class="hint">Applies immediately and is remembered on this device only.</p>
      </fieldset>

      <fieldset v-if="!isCheeseSite">
        <legend>Infusion set</legend>
        <label for="interval">Change every</label>
        <div class="row">
          <input id="interval" v-model.number="interval" type="number" min="1" max="14" step="0.5" required />
          <span>days</span>
        </div>
        <p class="hint">
          Used for the reminder ("due soon" 12 hours before, then "overdue") and to count late
          changes in the statistics. 1–14 days, in half days.
        </p>
      </fieldset>

      <p v-if="save.isError.value" class="error">Could not save: {{ save.error.value?.message }}</p>

      <div class="buttons">
        <button v-if="isCheeseSite" type="submit" class="primary">Done</button>
        <template v-else>
          <button type="button" class="secondary" @click="dialog?.close()">Cancel</button>
          <button type="submit" class="primary" :disabled="!valid() || save.isPending.value">Save</button>
        </template>
      </div>
    </form>
  </dialog>
</template>

<style scoped>
dialog {
  border: 1px solid var(--hairline);
  border-radius: 12px;
  padding: 0;
  background: var(--surface);
  color: var(--ink);
  width: min(420px, calc(100vw - 32px));
}
dialog::backdrop {
  background: rgba(0, 0, 0, 0.35);
}
form {
  padding: 20px;
}
h2 {
  margin: 0 0 12px;
  font-size: 1.1rem;
}
fieldset {
  border: none;
  margin: 0;
  padding: 0;
}
fieldset.theme {
  margin-bottom: 18px;
}
label.radio {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  cursor: pointer;
}
label.radio input {
  width: auto;
  margin: 0;
  accent-color: var(--ink);
}
legend {
  font-weight: 600;
  color: var(--ink-2);
  margin-bottom: 8px;
  padding: 0;
}
label {
  display: block;
  font-size: 0.9rem;
  margin-bottom: 4px;
}
.row {
  display: flex;
  align-items: center;
  gap: 8px;
}
input {
  font: inherit;
  width: 6em;
  padding: 4px 8px;
  border: 1px solid var(--hairline);
  border-radius: 6px;
  background: var(--page);
  color: var(--ink);
}
input:focus-visible,
button:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
}
.hint {
  font-size: 0.8rem;
  color: var(--muted);
  margin: 8px 0 0;
}
.error {
  color: var(--critical);
  font-size: 0.85rem;
}
.buttons {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 20px;
}
button {
  font: inherit;
  font-size: 0.875rem;
  border-radius: 8px;
  padding: 6px 14px;
  cursor: pointer;
}
.primary {
  background: var(--ink);
  color: var(--surface);
  border: 1px solid var(--ink);
  font-weight: 600;
}
.secondary {
  background: transparent;
  color: var(--ink);
  border: 1px solid var(--hairline);
}
button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
