<script setup lang="ts">
// A grade 0–10 in half points: tap a number, "+½" adds the half. Tapping the chosen number
// again clears the grade (not tasted).
import { computed } from 'vue'

const props = defineProps<{ label: string; person: 'alex' | 'harry' }>()
const grade = defineModel<number | null>({ required: true })

const whole = computed(() => (grade.value == null ? null : Math.floor(grade.value)))
const half = computed(() => grade.value != null && grade.value % 1 !== 0)

function pick(n: number) {
  grade.value = whole.value === n ? null : n + (half.value && n < 10 ? 0.5 : 0)
}
function toggleHalf() {
  if (grade.value == null || grade.value >= 10) return
  grade.value = half.value ? Math.floor(grade.value) : Math.floor(grade.value) + 0.5
}
</script>

<template>
  <fieldset class="grade" :class="props.person">
    <legend>
      <span class="person-dot" :class="props.person" aria-hidden="true" />
      {{ props.label }}
      <strong class="value">{{ grade ?? '–' }}</strong>
    </legend>
    <div class="row">
      <button
        v-for="n in 11"
        :key="n"
        type="button"
        class="n"
        :aria-pressed="whole === n - 1"
        :aria-label="`${props.label} ${n - 1}`"
        @click="pick(n - 1)"
      >
        {{ n - 1 }}
      </button>
      <button
        type="button"
        class="n half"
        :aria-pressed="half"
        :disabled="grade == null || grade >= 10"
        :aria-label="`${props.label} plus a half`"
        @click="toggleHalf"
      >
        +½
      </button>
    </div>
  </fieldset>
</template>

<style scoped>
fieldset {
  border: none;
  margin: 0;
  padding: 0;
}
legend {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--ink-2);
  margin-bottom: 6px;
  padding: 0;
}
.value {
  color: var(--ink);
  font-variant-numeric: tabular-nums;
  margin-left: 2px;
}
.row {
  display: grid;
  grid-template-columns: repeat(11, minmax(0, 1fr)) 1.4fr;
  gap: 3px;
}
.n {
  font: inherit;
  font-size: 0.9rem;
  font-variant-numeric: tabular-nums;
  min-height: 36px;
  padding: 0;
  border-radius: 6px;
  border: 1px solid var(--hairline);
  background: var(--page);
  color: var(--ink);
  cursor: pointer;
}
.n:hover:not(:disabled) {
  border-color: var(--muted);
}
.alex .n[aria-pressed='true'] {
  background: var(--alex);
  border-color: var(--alex);
  color: #fff;
  font-weight: 700;
}
.harry .n[aria-pressed='true'] {
  background: var(--harry);
  border-color: var(--harry);
  color: #1a120c; /* white on orange is below 4.5:1 */
  font-weight: 700;
}
.n:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
.n:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
</style>
