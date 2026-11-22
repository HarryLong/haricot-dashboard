<script setup lang="ts">
// Infusion set status with the "Set changed now" button.
//   variant="card":   always shown (Overview).
//   variant="banner": only when a change is due soon or overdue (App.vue decides where).
import { computed, nextTick, ref } from 'vue'

import { fmtDuration, useInfusionStatus, useRecordChange } from '../infusion'
import { fmtDateTime } from '../units'

const props = defineProps<{ variant: 'card' | 'banner' }>()

const { query, state } = useInfusionStatus()
const { record, remove, lastRecorded } = useRecordChange()
const s = computed(() => query.data.value)

const visible = computed(
  () => props.variant === 'card' || state.value === 'soon' || state.value === 'overdue',
)

// "Changed earlier…": record a change that wasn't recorded at the time.
const pad = (n: number) => String(n).padStart(2, '0')
const toLocalInput = (d: Date) =>
  `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
const earlierOpen = ref(false)
const earlierWhen = ref('')
const earlierInput = ref<HTMLInputElement>()
const maxWhen = computed(() => toLocalInput(new Date()))

async function openEarlier() {
  earlierWhen.value = toLocalInput(new Date(Date.now() - 86_400_000)) // default: yesterday, same time
  earlierOpen.value = true
  await nextTick()
  earlierInput.value?.focus()
}
function saveEarlier() {
  if (!earlierWhen.value) return
  record.mutate(
    { ts: new Date(earlierWhen.value).toISOString() },
    { onSuccess: () => (earlierOpen.value = false) },
  )
}

const headline = computed(() => {
  const st = s.value
  if (!st?.last_change || st.due_in_s == null) return 'No infusion set change recorded yet'
  if (state.value === 'overdue') return `Infusion set change overdue by ${fmtDuration(st.due_in_s)}`
  if (state.value === 'soon') return `Infusion set change due in ${fmtDuration(st.due_in_s)}`
  return `Next infusion set change in ${fmtDuration(st.due_in_s)}`
})
</script>

<template>
  <section
    v-if="visible && (s || variant === 'card')"
    class="reminder"
    :class="[variant, `is-${state}`]"
    :role="variant === 'banner' ? 'alert' : undefined"
  >
    <div class="text">
      <strong class="headline">
        <span v-if="state === 'overdue'" aria-hidden="true">▲ </span>
        <span v-else-if="state === 'soon'" aria-hidden="true">● </span>
        {{ headline }}
      </strong>
      <span v-if="s?.last_change" class="muted">
        Last changed {{ fmtDateTime(s.last_change.ts) }} ({{ fmtDuration(s.age_s ?? 0) }} ago)
        <template v-if="s.due_at"> · due {{ fmtDateTime(s.due_at) }}</template>
        · every {{ s.interval_days }} days
      </span>
    </div>

    <div class="actions">
      <template v-if="lastRecorded">
        <span class="done">
          {{ lastRecorded.created ? '✓ Recorded' : '✓ Already recorded' }}
          {{ fmtDateTime(lastRecorded.change.ts) }}
        </span>
        <button
          v-if="lastRecorded.created"
          type="button"
          class="secondary"
          :disabled="remove.isPending.value"
          @click="remove.mutate(lastRecorded.change.id)"
        >
          Undo
        </button>
      </template>
      <form v-else-if="earlierOpen" class="earlier" @submit.prevent="saveEarlier">
        <label>
          Changed at
          <input ref="earlierInput" v-model="earlierWhen" type="datetime-local" :max="maxWhen" required />
        </label>
        <button type="submit" class="primary" :disabled="record.isPending.value">Save</button>
        <button type="button" class="secondary" @click="earlierOpen = false">Cancel</button>
      </form>
      <template v-else>
        <button type="button" class="linkish" @click="openEarlier">Changed earlier…</button>
        <button
          type="button"
          class="primary"
          :disabled="record.isPending.value"
          @click="record.mutate({})"
        >
          Set changed now
        </button>
      </template>
      <span v-if="record.isError.value || remove.isError.value" class="error">Could not save. Try again.</span>
    </div>
  </section>
</template>

<style scoped>
.reminder {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  padding: 12px 16px;
  border-radius: 12px;
  border: 1px solid var(--hairline);
  background: var(--surface);
}
.text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.muted {
  font-size: 0.85rem;
}
.banner.is-soon {
  border-color: var(--warning);
}
.is-soon {
  box-shadow: inset 4px 0 0 var(--warning);
}
.is-overdue {
  border-color: var(--critical);
  box-shadow: inset 4px 0 0 var(--critical);
}
.is-overdue .headline {
  color: var(--critical);
}
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
button {
  font: inherit;
  font-size: 0.875rem;
  border-radius: 8px;
  padding: 6px 14px;
  cursor: pointer;
}
button.primary {
  background: var(--ink);
  color: var(--surface);
  border: 1px solid var(--ink);
  font-weight: 600;
}
button.secondary {
  background: transparent;
  color: var(--ink);
  border: 1px solid var(--hairline);
}
button.linkish {
  background: none;
  border: none;
  padding: 6px 4px;
  color: var(--ink-2);
  text-decoration: underline;
}
.earlier {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.earlier label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.85rem;
  color: var(--ink-2);
}
.earlier input {
  font: inherit;
  font-size: 0.875rem;
  color: var(--ink);
  background: var(--page);
  border: 1px solid var(--hairline);
  border-radius: 6px;
  padding: 4px 6px;
}
.earlier input:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 1px;
}
button:disabled {
  opacity: 0.6;
  cursor: progress;
}
button:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
}
.done {
  color: var(--good);
  font-weight: 600;
  font-size: 0.875rem;
}
.error {
  color: var(--critical);
  font-size: 0.85rem;
}
</style>
