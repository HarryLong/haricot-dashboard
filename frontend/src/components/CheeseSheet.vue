<script setup lang="ts">
// Editor for one door: name, both grades, comment, origin. Native <dialog> (focus trap,
// Escape closes); a bottom sheet on phones, a centred window on wider screens.
import { computed, nextTick, ref } from 'vue'

import { type Cheese, type CheeseInput, doorDate, useCheeseMutations } from '../cheese'
import GradePicker from './GradePicker.vue'

const props = defineProps<{ origins: string[] }>()
const emit = defineEmits<{ closed: [saved: boolean] }>()

const dialog = ref<HTMLDialogElement>()
const nameInput = ref<HTMLInputElement>()
const year = ref(0)
const day = ref(0)
const existing = ref<Cheese | null>(null)
const form = ref<CheeseInput>({ name: '', grade_alex: null, grade_harry: null, comment: '', origin: '' })
const confirmDelete = ref(false)
let saved = false

const { save, remove } = useCheeseMutations()

const dateLabel = computed(() =>
  year.value
    ? doorDate(year.value, day.value).toLocaleDateString('en-GB', {
        weekday: 'long',
        day: 'numeric',
        month: 'long',
        year: 'numeric',
      })
    : '',
)

function open(y: number, d: number, cheese: Cheese | null) {
  year.value = y
  day.value = d
  existing.value = cheese
  form.value = {
    name: cheese?.name ?? '',
    grade_alex: cheese?.grade_alex ?? null,
    grade_harry: cheese?.grade_harry ?? null,
    comment: cheese?.comment ?? '',
    origin: cheese?.origin ?? '',
  }
  confirmDelete.value = false
  saved = false
  save.reset()
  remove.reset()
  dialog.value?.showModal()
  if (!cheese) nextTick(() => nameInput.value?.focus())
}
defineExpose({ open })

function submit() {
  if (!form.value.name.trim()) return
  save.mutate(
    { year: year.value, day: day.value, input: form.value },
    {
      onSuccess: () => {
        saved = true
        dialog.value?.close()
      },
    },
  )
}

function del() {
  if (!confirmDelete.value) {
    confirmDelete.value = true
    return
  }
  remove.mutate({ year: year.value, day: day.value }, { onSuccess: () => dialog.value?.close() })
}

const error = computed(() => save.error.value?.message ?? remove.error.value?.message)
</script>

<template>
  <dialog ref="dialog" aria-labelledby="sheet-title" @click.self="dialog?.close()" @close="emit('closed', saved)">
    <form @submit.prevent="submit">
      <header>
        <span class="door-no" aria-hidden="true">{{ day }}</span>
        <div>
          <h2 id="sheet-title">Day {{ day }}</h2>
          <p class="date">{{ dateLabel }}</p>
        </div>
        <button type="button" class="close" aria-label="Close" @click="dialog?.close()">×</button>
      </header>

      <label for="cheese-name">Cheese</label>
      <input
        id="cheese-name"
        ref="nameInput"
        v-model="form.name"
        type="text"
        maxlength="100"
        required
        autocomplete="off"
        placeholder="Name of the cheese"
      />

      <div class="grades">
        <GradePicker v-model="form.grade_alex" label="Alex" person="alex" />
        <GradePicker v-model="form.grade_harry" label="Harry" person="harry" />
      </div>

      <label for="cheese-comment">Comment</label>
      <textarea
        id="cheese-comment"
        v-model="form.comment"
        rows="2"
        maxlength="1000"
        placeholder="Creamy, stinky, a nice wine-cheese…"
      />

      <label for="cheese-origin">Origin <span class="optional">(optional)</span></label>
      <input
        id="cheese-origin"
        v-model="form.origin"
        type="text"
        maxlength="40"
        list="cheese-origins"
        autocomplete="off"
        placeholder="e.g. CH, FR, IT"
        class="origin"
      />
      <datalist id="cheese-origins">
        <option v-for="o in props.origins" :key="o" :value="o" />
      </datalist>

      <p v-if="error" class="error" role="alert">Could not save: {{ error }}</p>

      <div class="buttons">
        <button v-if="existing" type="button" class="btn danger" :disabled="remove.isPending.value" @click="del">
          {{ confirmDelete ? 'Really clear this door?' : 'Clear door' }}
        </button>
        <span class="spacer" />
        <button type="button" class="btn" @click="dialog?.close()">Cancel</button>
        <button type="submit" class="btn primary" :disabled="!form.name.trim() || save.isPending.value">
          Save
        </button>
      </div>
    </form>
  </dialog>
</template>

<style scoped>
dialog {
  border: 1px solid var(--hairline);
  border-radius: 16px;
  padding: 0;
  background: var(--surface);
  color: var(--ink);
  width: min(520px, calc(100vw - 32px));
  max-height: calc(100dvh - 32px);
}
dialog::backdrop {
  background: rgba(20, 12, 4, 0.45);
}
@media (max-width: 600px) {
  /* Bottom sheet on phones. */
  dialog {
    width: 100vw;
    max-width: 100vw;
    margin: auto 0 0;
    border-radius: 16px 16px 0 0;
    border-bottom: none;
  }
  dialog[open] {
    animation: slide-up 0.22s ease-out;
  }
}
@keyframes slide-up {
  from {
    transform: translateY(40%);
    opacity: 0;
  }
}
form {
  padding: 18px 20px 20px;
}
header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}
.door-no {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 10px;
  background: var(--door);
  color: var(--door-ink);
  font-family: Georgia, 'Times New Roman', serif;
  font-size: 1.4rem;
  font-weight: 700;
}
h2 {
  margin: 0;
  font-size: 1.15rem;
}
.date {
  margin: 0;
  color: var(--muted);
  font-size: 0.85rem;
}
.close {
  margin-left: auto;
  align-self: flex-start;
  font-size: 1.5rem;
  line-height: 1;
  background: none;
  border: none;
  color: var(--muted);
  cursor: pointer;
  padding: 2px 6px;
}
label {
  display: block;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--ink-2);
  margin: 14px 0 6px;
}
.optional {
  font-weight: 400;
  color: var(--muted);
}
input,
textarea {
  width: 100%;
  font: inherit;
  padding: 8px 10px;
  border: 1px solid var(--hairline);
  border-radius: 8px;
  background: var(--page);
  color: var(--ink);
}
#cheese-name {
  font-size: 1.05rem;
}
input.origin {
  width: 12em;
}
textarea {
  resize: vertical;
}
input:focus-visible,
textarea:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.grades {
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin-top: 16px;
}
.error {
  color: var(--accent);
  font-size: 0.85rem;
}
.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 20px;
}
.spacer {
  flex: 1;
}
</style>
