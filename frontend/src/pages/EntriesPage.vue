<script setup lang="ts">
// Entries: manage what is entered by hand (infusion set changes, notes): record, add past,
// edit, delete. Statistics live on the dashboard.
import { useQuery } from '@tanstack/vue-query'
import { computed, nextTick, ref } from 'vue'

import { api, type InfusionChange } from '../api'
import InfusionReminder from '../components/InfusionReminder.vue'
import NotesManager from '../components/NotesManager.vue'
import { fmtDays, toLocalInput, useRecordChange } from '../infusion'
import { fmtDateTime } from '../units'

const all = useQuery({ queryKey: ['infusion-history', 'all'], queryFn: () => api.infusionHistory() })
const { record, remove, update } = useRecordChange()

const rows = computed(() => [...(all.data.value?.changes ?? [])].reverse())
const intervalDays = computed(() => all.data.value?.interval_days ?? 3)
const maxWhen = computed(() => toLocalInput(new Date()))

// Add a past change
const when = ref(toLocalInput(Date.now() - 86_400_000))
const note = ref('')
function addPast() {
  if (!when.value) return
  record.mutate(
    { ts: new Date(when.value).toISOString(), note: note.value || undefined },
    { onSuccess: () => (note.value = '') },
  )
}

// Inline edit
const editing = ref<number | null>(null)
const editWhen = ref('')
const editNote = ref('')
const editInput = ref<HTMLInputElement[]>()
async function startEdit(c: InfusionChange) {
  update.reset()
  editing.value = c.id
  editWhen.value = toLocalInput(c.ts)
  editNote.value = c.note ?? ''
  await nextTick()
  editInput.value?.[0]?.focus()
}
function saveEdit(c: InfusionChange) {
  const ts = new Date(editWhen.value).toISOString()
  update.mutate(
    {
      id: c.id,
      ts: new Date(editWhen.value).getTime() === c.ts ? undefined : ts,
      note: editNote.value,
    },
    { onSuccess: () => (editing.value = null) },
  )
}

// Delete needs a second click on the same row (no confirm dialog).
const confirmDelete = ref<number | null>(null)
function del(id: number) {
  if (confirmDelete.value !== id) {
    confirmDelete.value = id
    window.setTimeout(() => confirmDelete.value === id && (confirmDelete.value = null), 4000)
    return
  }
  confirmDelete.value = null
  remove.mutate(id)
}

const isLate = (interval: number | null) => interval != null && interval > intervalDays.value + 1 / 24
const errorText = (e: Error | null) =>
  e?.message.includes('409') ? 'Another change is recorded within 30 minutes of that time.' : e?.message
</script>

<template>
  <div class="stack">
    <h2 class="group-title">Infusion sets</h2>
    <InfusionReminder variant="card" />

    <section class="card">
      <h2>Add a set change you didn't record at the time</h2>
      <form class="add" @submit.prevent="addPast">
        <label>
          Changed at
          <input v-model="when" type="datetime-local" :max="maxWhen" required />
        </label>
        <label class="grow">
          Note (optional)
          <input v-model="note" type="text" maxlength="200" placeholder="e.g. site: left abdomen" />
        </label>
        <button type="submit" class="primary" :disabled="record.isPending.value">Add</button>
      </form>
      <p v-if="record.isError.value" class="warn small">Could not save: {{ record.error.value?.message }}</p>
    </section>

    <section class="card">
      <h2>All set changes <span class="muted count">({{ rows.length }})</span></h2>
      <p v-if="update.isError.value" class="warn small" role="alert">
        Could not save: {{ errorText(update.error.value) }}
      </p>
      <div v-if="rows.length" class="table-scroll">
        <table class="data">
          <thead>
            <tr>
              <th>Changed</th>
              <th>Previous set worn</th>
              <th class="left">Note</th>
              <th class="actions-col"><span class="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in rows" :key="c.id">
              <template v-if="editing === c.id">
                <td>
                  <input
                    ref="editInput"
                    v-model="editWhen"
                    type="datetime-local"
                    :max="maxWhen"
                    aria-label="Changed at"
                    required
                  />
                </td>
                <td class="muted">recalculated on save</td>
                <td class="left">
                  <input v-model="editNote" type="text" maxlength="200" aria-label="Note" class="note-input" />
                </td>
                <td class="actions">
                  <button type="button" class="primary small-btn" :disabled="update.isPending.value" @click="saveEdit(c)">
                    Save
                  </button>
                  <button type="button" class="link" @click="editing = null">Cancel</button>
                </td>
              </template>
              <template v-else>
                <td>{{ fmtDateTime(c.ts) }}</td>
                <td>
                  {{ fmtDays(c.interval_days) }}
                  <span v-if="isLate(c.interval_days)" class="warn">▲ late</span>
                </td>
                <td class="left note">{{ c.note ?? '' }}</td>
                <td class="actions">
                  <button type="button" class="link" :aria-label="`Edit change of ${fmtDateTime(c.ts)}`" @click="startEdit(c)">
                    Edit
                  </button>
                  <button
                    type="button"
                    class="link"
                    :class="{ danger: confirmDelete === c.id }"
                    :aria-label="`Delete change of ${fmtDateTime(c.ts)}`"
                    :disabled="remove.isPending.value"
                    @click="del(c.id)"
                  >
                    {{ confirmDelete === c.id ? 'Click again to delete' : 'Delete' }}
                  </button>
                </td>
              </template>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else-if="all.isPending.value" class="muted">Loading…</p>
      <p v-else class="muted">No set changes recorded yet.</p>
    </section>

    <h2 class="group-title">Notes</h2>
    <NotesManager />
  </div>
</template>

<style scoped>
.group-title {
  margin: 8px 0 -4px;
  font-size: 1.05rem;
  font-weight: 600;
  color: var(--ink);
}
.count {
  font-weight: 400;
}
.small {
  font-size: 0.85rem;
}
.warn {
  color: var(--critical);
  font-weight: 600;
}
.add {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
}
.add label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.85rem;
  color: var(--ink-2);
}
.add .grow {
  flex: 1 1 220px;
}
input {
  font: inherit;
  font-size: 0.875rem;
  color: var(--ink);
  background: var(--page);
  border: 1px solid var(--hairline);
  border-radius: 6px;
  padding: 4px 8px;
}
.note-input {
  width: 100%;
}
input:focus-visible,
button:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
}
button.primary {
  font: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  border-radius: 8px;
  padding: 6px 14px;
  background: var(--ink);
  color: var(--surface);
  border: 1px solid var(--ink);
  cursor: pointer;
}
button.small-btn {
  padding: 3px 10px;
}
button:disabled {
  opacity: 0.6;
}
td.left,
th.left {
  text-align: left;
}
td.note {
  color: var(--ink-2);
}
td.actions {
  white-space: nowrap;
  text-align: right;
}
td.actions > * + * {
  margin-left: 12px;
}
.danger {
  color: var(--critical);
  font-weight: 600;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
}
.table-scroll {
  max-height: none;
}
</style>
