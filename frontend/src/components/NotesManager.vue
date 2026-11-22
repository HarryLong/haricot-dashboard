<script setup lang="ts">
// Notes on the Entries page: add (any time), edit inline, delete (second click confirms).
import { useQuery } from '@tanstack/vue-query'
import { computed, nextTick, ref } from 'vue'

import { api, type Note } from '../api'
import { toLocalInput } from '../infusion'
import { NOTE_MAX_LENGTH, useNoteMutations } from '../notes'
import { fmtDateTime } from '../units'

const all = useQuery({ queryKey: ['notes', 'all'], queryFn: () => api.notes() })
const { add, update, remove } = useNoteMutations()
const rows = computed(() => [...(all.data.value ?? [])].reverse())
const maxWhen = computed(() => toLocalInput(new Date()))

// Add
const when = ref(toLocalInput(new Date()))
const text = ref('')
function addNote() {
  if (!text.value.trim()) return
  add.mutate(
    { ts: new Date(when.value).toISOString(), text: text.value },
    { onSuccess: () => ((text.value = ''), (when.value = toLocalInput(new Date()))) },
  )
}

// Edit
const editing = ref<number | null>(null)
const editWhen = ref('')
const editText = ref('')
const editInput = ref<HTMLTextAreaElement[]>()
async function startEdit(n: Note) {
  update.reset()
  editing.value = n.id
  editWhen.value = toLocalInput(n.ts)
  editText.value = n.text
  await nextTick()
  editInput.value?.[0]?.focus()
}
function saveEdit(n: Note) {
  if (!editText.value.trim()) return
  const ts = new Date(editWhen.value)
  update.mutate(
    { id: n.id, ts: ts.getTime() === n.ts ? undefined : ts.toISOString(), text: editText.value },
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
</script>

<template>
  <section class="card">
    <h2>All notes <span class="muted count">({{ rows.length }})</span></h2>

    <form class="add" @submit.prevent="addNote">
      <label>
        Time
        <input v-model="when" type="datetime-local" :max="maxWhen" required />
      </label>
      <label class="grow">
        Note
        <input v-model="text" type="text" :maxlength="NOTE_MAX_LENGTH" placeholder="What happened?" required />
      </label>
      <button type="submit" class="primary" :disabled="!text.trim() || add.isPending.value">Add note</button>
    </form>
    <p v-if="add.isError.value" class="warn small">Could not save: {{ add.error.value?.message }}</p>
    <p v-if="update.isError.value" class="warn small" role="alert">Could not save: {{ update.error.value?.message }}</p>

    <div v-if="rows.length" class="table-scroll">
      <table class="data">
        <thead>
          <tr>
            <th>Time</th>
            <th class="left">Note</th>
            <th><span class="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="n in rows" :key="n.id">
            <template v-if="editing === n.id">
              <td>
                <input v-model="editWhen" type="datetime-local" :max="maxWhen" aria-label="Time" required />
              </td>
              <td class="left">
                <textarea
                  ref="editInput"
                  v-model="editText"
                  rows="2"
                  :maxlength="NOTE_MAX_LENGTH"
                  aria-label="Note"
                  class="edit-text"
                />
              </td>
              <td class="actions">
                <button type="button" class="primary small-btn" :disabled="!editText.trim() || update.isPending.value" @click="saveEdit(n)">
                  Save
                </button>
                <button type="button" class="link" @click="editing = null">Cancel</button>
              </td>
            </template>
            <template v-else>
              <td class="when">{{ fmtDateTime(n.ts) }}</td>
              <td class="left text">{{ n.text }}</td>
              <td class="actions">
                <button type="button" class="link" :aria-label="`Edit note of ${fmtDateTime(n.ts)}`" @click="startEdit(n)">Edit</button>
                <button
                  type="button"
                  class="link"
                  :class="{ danger: confirmDelete === n.id }"
                  :aria-label="`Delete note of ${fmtDateTime(n.ts)}`"
                  :disabled="remove.isPending.value"
                  @click="del(n.id)"
                >
                  {{ confirmDelete === n.id ? 'Click again to delete' : 'Delete' }}
                </button>
              </td>
            </template>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else-if="all.isPending.value" class="muted">Loading…</p>
    <p v-else class="muted">No notes yet. Add one here or with "+ Add note" on the dashboard chart.</p>
  </section>
</template>

<style scoped>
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
  margin-bottom: 12px;
}
.add label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.85rem;
  color: var(--ink-2);
}
.add .grow {
  flex: 1 1 260px;
}
input,
textarea {
  font: inherit;
  font-size: 0.875rem;
  color: var(--ink);
  background: var(--page);
  border: 1px solid var(--hairline);
  border-radius: 6px;
  padding: 4px 8px;
}
.edit-text {
  width: 100%;
  resize: vertical;
}
input:focus-visible,
textarea:focus-visible,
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
th.left,
td.left {
  text-align: left;
}
td.when {
  white-space: nowrap;
  vertical-align: top;
}
td.text {
  white-space: pre-wrap;
  width: 100%;
}
td.actions {
  white-space: nowrap;
  text-align: right;
  vertical-align: top;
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
