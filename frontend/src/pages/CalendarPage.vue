<script setup lang="ts">
// The advent calendar: 24 doors scattered like a real one (same layout every visit for a
// year). Past doors and today's open; future doors stay locked (with "open anyway").
// Years: every year with cheeses plus the current one, so next season appears by itself.
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import {
  calendarYears,
  type Cheese,
  daysUntil,
  defaultYear,
  doorLayout,
  fmtGrade,
  summarise,
  together,
  useCheeseMutations,
  useCheeses,
} from '../cheese'
import CheeseSheet from '../components/CheeseSheet.vue'

const route = useRoute()
const router = useRouter()
const { query, cheeses, calendarUrls } = useCheeses()

const year = computed(() =>
  route.params.year ? Number(route.params.year) : defaultYear(cheeses.value),
)
const years = computed(() => [...new Set([...calendarYears(cheeses.value), year.value])].sort((a, b) => a - b))
const yearIndex = computed(() => years.value.indexOf(year.value))
const prevYear = computed(() => years.value[yearIndex.value - 1])
const nextYear = computed(() => years.value[yearIndex.value + 1])
const goTo = (y: number | undefined) => y && router.push({ name: 'calendar', params: { year: y } })

const byDay = computed(() => {
  const map = new Map<number, Cheese>()
  for (const c of cheeses.value) if (c.year === year.value) map.set(c.day, c)
  return map
})
const summary = computed(() => summarise(year.value, [...byDay.value.values()]))
const layout = computed(() => doorLayout(year.value))
const startsIn = computed(() => daysUntil(year.value, 1))

/** The year's three best cheeses get a star. */
const stars = computed(() => {
  const rated = [...byDay.value.values()].filter((c) => together(c) != null)
  rated.sort((a, b) => together(b)! - together(a)!)
  const cutoff = rated.length >= 3 ? together(rated[2]!)! : Infinity
  return new Set(rated.filter((c) => together(c)! >= cutoff).map((c) => c.day))
})

type DoorState = 'open' | 'today' | 'ready' | 'locked'
function doorState(day: number): DoorState {
  if (byDay.value.has(day)) return 'open'
  const until = daysUntil(year.value, day)
  return until > 0 ? 'locked' : until === 0 ? 'today' : 'ready'
}

function doorLabel(day: number): string {
  const c = byDay.value.get(day)
  if (c) return `Day ${day}: ${c.name}, Alex ${fmtGrade(c.grade_alex)}, Harry ${fmtGrade(c.grade_harry)}`
  const until = daysUntil(year.value, day)
  if (until > 0) return `Day ${day}, opens in ${until} day${until === 1 ? '' : 's'}`
  return `Day ${day}, not opened yet`
}

// --- opening doors ---------------------------------------------------------------------------
const sheet = ref<InstanceType<typeof CheeseSheet>>()
const opening = ref<number | null>(null)
const shaking = ref<number | null>(null)
const notice = ref<{ day: number; text: string } | null>(null)
let noticeTimer: ReturnType<typeof setTimeout> | undefined
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches

function openDoor(day: number, force = false) {
  const state = doorState(day)
  if (state === 'locked' && !force) {
    const until = daysUntil(year.value, day)
    shaking.value = day
    setTimeout(() => shaking.value === day && (shaking.value = null), 500)
    notice.value = { day, text: until === 1 ? `Door ${day} opens tomorrow.` : `Door ${day} opens in ${until} days.` }
    clearTimeout(noticeTimer)
    noticeTimer = setTimeout(() => (notice.value = null), 6000)
    return
  }
  notice.value = null
  const cheese = byDay.value.get(day) ?? null
  if (cheese) return sheet.value?.open(year.value, day, cheese)
  opening.value = day
  setTimeout(() => sheet.value?.open(year.value, day, null), reducedMotion ? 0 : 550)
}

function onSheetClosed() {
  // Unsaved: the door swings shut again. Saved: the refreshed data keeps it open.
  opening.value = null
}

onBeforeUnmount(() => clearTimeout(noticeTimer))
watch(year, () => {
  notice.value = null
  opening.value = null
  editingUrl.value = false
})

const origins = computed(() =>
  [...new Set(cheeses.value.map((c) => c.origin).filter((o): o is string => !!o))].sort(),
)

// --- calendar link -------------------------------------------------------------------------
const { saveCalendarUrl } = useCheeseMutations()
const calendarUrl = computed(() => calendarUrls.value[String(year.value)] ?? null)
const editingUrl = ref(false)
const urlDraft = ref('')
const urlHost = computed(() => {
  try {
    return calendarUrl.value ? new URL(calendarUrl.value).hostname.replace(/^www\./, '') : null
  } catch {
    return calendarUrl.value
  }
})
function editUrl() {
  urlDraft.value = calendarUrl.value ?? ''
  editingUrl.value = true
}
function saveUrl() {
  saveCalendarUrl.mutate(
    { year: year.value, url: urlDraft.value.trim() },
    { onSuccess: () => (editingUrl.value = false) },
  )
}

// --- swipe between years on phones ----------------------------------------------------------
let touchX = 0
let touchY = 0
function onTouchStart(e: TouchEvent) {
  touchX = e.touches[0]!.clientX
  touchY = e.touches[0]!.clientY
}
function onTouchEnd(e: TouchEvent) {
  const dx = e.changedTouches[0]!.clientX - touchX
  const dy = e.changedTouches[0]!.clientY - touchY
  if (Math.abs(dx) > 70 && Math.abs(dx) > 2 * Math.abs(dy)) goTo(dx < 0 ? nextYear.value : prevYear.value)
}
</script>

<template>
  <div class="calendar-page" @touchstart.passive="onTouchStart" @touchend.passive="onTouchEnd">
    <nav class="years" aria-label="Years">
      <button type="button" class="arrow" :disabled="!prevYear" aria-label="Previous year" @click="goTo(prevYear)">
        ‹
      </button>
      <div class="chips">
        <RouterLink
          v-for="y in years"
          :key="y"
          :to="{ name: 'calendar', params: { year: y } }"
          class="chip"
          :class="{ active: y === year }"
          :aria-current="y === year ? 'page' : undefined"
        >
          {{ y }}
        </RouterLink>
      </div>
      <button type="button" class="arrow" :disabled="!nextYear" aria-label="Next year" @click="goTo(nextYear)">
        ›
      </button>
    </nav>

    <header class="year-head">
      <h1>Advent {{ year }}</h1>
      <p v-if="query.isError.value" class="muted">Could not load the cheeses: {{ query.error.value?.message }}</p>
      <dl v-else-if="summary.count" class="summary">
        <div>
          <dt>Opened</dt>
          <dd>{{ summary.count }} / 24</dd>
        </div>
        <div>
          <dt><span class="person-dot alex" aria-hidden="true" /> Alex ⌀</dt>
          <dd>{{ fmtGrade(summary.alex) }}</dd>
        </div>
        <div>
          <dt><span class="person-dot harry" aria-hidden="true" /> Harry ⌀</dt>
          <dd>{{ fmtGrade(summary.harry) }}</dd>
        </div>
        <div v-if="summary.best" class="best">
          <dt>{{ summary.count === 24 || startsIn < -23 ? 'Best' : 'Best so far' }}</dt>
          <dd>
            <button type="button" class="linkish" @click="openDoor(summary.best.day)">{{ summary.best.name }}</button>
            <span class="muted best-grade">{{ fmtGrade(together(summary.best)) }}</span>
          </dd>
        </div>
      </dl>
      <p v-if="startsIn > 0" class="teaser">
        The {{ year }} calendar opens on 1 December — in <strong>{{ startsIn }}</strong> day{{ startsIn === 1 ? '' : 's' }}.
      </p>
    </header>

    <div class="grid" :class="{ loading: query.isPending.value }">
      <button
        v-for="(day, i) in layout"
        :key="`${year}-${day}`"
        type="button"
        class="door"
        :class="[
          doorState(day),
          `wood-${i % 3}`,
          { opening: opening === day, shake: shaking === day, star: stars.has(day) },
        ]"
        :aria-label="doorLabel(day)"
        @click="openDoor(day)"
      >
        <span class="inside">
          <template v-if="byDay.get(day)">
            <span class="day">{{ day }}<span v-if="stars.has(day)" class="star-mark" aria-hidden="true">★</span></span>
            <span class="name">{{ byDay.get(day)!.name }}</span>
            <span class="grades">
              <span class="g"><span class="person-dot alex" aria-hidden="true" />{{ fmtGrade(byDay.get(day)!.grade_alex) }}</span>
              <span class="g"><span class="person-dot harry" aria-hidden="true" />{{ fmtGrade(byDay.get(day)!.grade_harry) }}</span>
            </span>
          </template>
          <span v-else class="empty" aria-hidden="true">🧀</span>
        </span>
        <span class="leaf" aria-hidden="true">
          <span class="num">{{ day }}</span>
          <span class="knob" />
          <span v-if="doorState(day) === 'locked'" class="lock">🔒</span>
        </span>
      </button>
    </div>

    <div class="notice-slot" aria-live="polite">
      <p v-if="notice" class="notice">
        {{ notice.text }}
        <button type="button" class="linkish" @click="openDoor(notice.day, true)">Open anyway</button>
      </p>
    </div>

    <footer class="source">
      <template v-if="editingUrl">
        <form class="url-form" @submit.prevent="saveUrl">
          <label for="calendar-url">Where the {{ year }} calendar came from</label>
          <input id="calendar-url" v-model="urlDraft" type="url" placeholder="https://…" maxlength="500" />
          <button type="submit" class="btn primary" :disabled="saveCalendarUrl.isPending.value">Save</button>
          <button type="button" class="btn" @click="editingUrl = false">Cancel</button>
        </form>
      </template>
      <template v-else-if="calendarUrl">
        Calendar from <a :href="calendarUrl" target="_blank" rel="noopener noreferrer">{{ urlHost }} ↗</a>
        <button type="button" class="linkish muted" @click="editUrl">Edit</button>
      </template>
      <button v-else type="button" class="linkish muted" @click="editUrl">+ Add where this calendar came from</button>
    </footer>

    <CheeseSheet ref="sheet" :origins="origins" @closed="onSheetClosed" />
  </div>
</template>

<style scoped>
.calendar-page {
  max-width: 980px;
  margin: 0 auto;
}

/* --- years ---------------------------------------------------------------------------------- */
.years {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-bottom: 8px;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 6px;
}
.chips .chip {
  text-decoration: none;
  font-variant-numeric: tabular-nums;
}
.arrow {
  font: inherit;
  font-size: 1.6rem;
  line-height: 1;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  border: 1px solid var(--hairline);
  background: var(--surface);
  color: var(--ink);
  cursor: pointer;
}
.arrow:disabled {
  opacity: 0.3;
  cursor: default;
}
.arrow:focus-visible {
  outline: 2px solid var(--accent);
}

/* --- year header ----------------------------------------------------------------------------- */
.year-head {
  text-align: center;
  margin: 12px 0 18px;
}
h1 {
  font-family: Georgia, 'Times New Roman', serif;
  font-size: clamp(1.8rem, 5vw, 2.6rem);
  margin: 0 0 8px;
  letter-spacing: 0.01em;
}
.summary {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 6px 24px;
  margin: 0;
}
.summary div {
  display: flex;
  flex-direction: column;
  align-items: center;
}
.summary dt {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.75rem;
  color: var(--muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}
.summary dd {
  margin: 0;
  font-size: 1.1rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.summary .best dd {
  font-size: 0.95rem;
}
.best-grade {
  margin-left: 6px;
}
.teaser {
  margin: 10px auto 0;
  padding: 10px 14px;
  max-width: 520px;
  border-radius: 10px;
  background: var(--surface);
  border: 1px dashed var(--muted);
}
.linkish {
  font: inherit;
  background: none;
  border: none;
  padding: 0;
  color: inherit;
  text-decoration: underline;
  text-underline-offset: 2px;
  cursor: pointer;
}

/* --- the calendar -------------------------------------------------------------------------- */
.grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
  padding: 14px;
  border-radius: 18px;
  background:
    radial-gradient(circle at 20% 10%, rgba(255, 255, 255, 0.06), transparent 40%),
    var(--door-edge);
  box-shadow: inset 0 0 0 3px rgba(0, 0, 0, 0.15);
}
.grid.loading {
  opacity: 0.6;
}
@media (max-width: 640px) {
  .grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 7px;
    padding: 9px;
  }
}

.door {
  position: relative;
  aspect-ratio: 1 / 1.08;
  padding: 0;
  border: none;
  border-radius: 8px;
  background: var(--inside);
  color: var(--inside-ink);
  cursor: pointer;
  perspective: 700px;
  font: inherit;
  text-align: left;
  box-shadow: inset 0 2px 6px rgba(0, 0, 0, 0.35);
}
.door:focus-visible {
  outline: 3px solid var(--gold);
  outline-offset: 2px;
}

.leaf {
  position: absolute;
  inset: 0;
  border-radius: 8px;
  transform-origin: left center;
  transition: transform 0.55s cubic-bezier(0.3, 0.7, 0.3, 1);
  backface-visibility: hidden;
  background: linear-gradient(160deg, rgba(255, 255, 255, 0.14), transparent 45%), var(--door);
  box-shadow:
    inset 0 0 0 1px rgba(0, 0, 0, 0.2),
    inset 0 0 0 5px rgba(255, 255, 255, 0.06),
    0 2px 3px rgba(0, 0, 0, 0.3);
  display: grid;
  place-items: center;
  color: var(--door-ink);
}
.wood-1 .leaf {
  background: linear-gradient(200deg, rgba(255, 255, 255, 0.12), transparent 50%), var(--door-2);
}
.wood-2 .leaf {
  background:
    repeating-linear-gradient(95deg, transparent 0 9px, rgba(0, 0, 0, 0.04) 9px 11px),
    var(--door);
}
.num {
  font-family: Georgia, 'Times New Roman', serif;
  font-weight: 700;
  font-size: clamp(1.4rem, 4.5vw, 2.3rem);
  text-shadow: 0 1px 0 rgba(0, 0, 0, 0.35);
}
.knob {
  position: absolute;
  right: 9%;
  top: 50%;
  width: 7px;
  height: 7px;
  margin-top: -3px;
  border-radius: 50%;
  background: var(--gold);
  box-shadow: 0 1px 1px rgba(0, 0, 0, 0.4);
}

/* Opening: the door swings round on its hinge. Opened: it stays folded back as a strip. */
.door.opening .leaf {
  transform: rotateY(-82deg);
}
.door.open .leaf {
  transition: none;
  transform: scaleX(0.09);
  background: linear-gradient(90deg, var(--door-edge), var(--door));
}
.door.open .leaf > * {
  display: none;
}
/* Locked (future) doors: flat and dim, so the ones you may open stand out. */
.door.locked .leaf {
  filter: saturate(0.45) brightness(0.72);
  box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.25);
}
.lock {
  position: absolute;
  bottom: 6px;
  right: 7px;
  font-size: 0.7rem;
  opacity: 0.75;
}
.door.locked {
  cursor: default;
}
.door.today .leaf {
  animation: glow 1.8s ease-in-out infinite;
}
@keyframes glow {
  50% {
    box-shadow:
      inset 0 0 0 1px rgba(0, 0, 0, 0.2),
      0 0 0 3px var(--gold),
      0 0 18px 2px var(--gold);
  }
}
.door.shake .leaf {
  animation: shake 0.45s;
}
@keyframes shake {
  20%,
  60% {
    transform: translateX(-4px);
  }
  40%,
  80% {
    transform: translateX(4px);
  }
}
.door.ready:hover .leaf,
.door.today:hover .leaf {
  transform: rotateY(-14deg);
}

.inside {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  padding: 7px 7px 7px 14%;
  overflow: hidden;
  border-radius: 8px;
}
.day {
  font-family: Georgia, serif;
  font-size: 0.75rem;
  font-weight: 700;
  color: var(--muted);
}
.star-mark {
  color: var(--gold);
  margin-left: 3px;
}
.name {
  flex: 1;
  font-size: 0.85rem;
  font-weight: 600;
  line-height: 1.2;
  margin-top: 2px;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
  max-height: 3.6em;
}
.grades {
  margin-top: auto;
  display: flex;
  flex-wrap: wrap;
  gap: 2px 10px;
  font-size: 1rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.g {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}
.empty {
  margin: auto;
  font-size: 1.6rem;
  opacity: 0.5;
}
.door.star .inside {
  box-shadow: inset 0 0 0 2px var(--gold);
}
@media (max-width: 640px) {
  .name {
    font-size: 0.72rem;
  }
  .grades {
    font-size: 0.8rem;
    gap: 0 5px;
  }
  .inside {
    padding: 5px 4px 5px 13%;
  }
}
@media (prefers-reduced-motion: reduce) {
  .leaf {
    transition: none;
  }
  .door.today .leaf,
  .door.shake .leaf {
    animation: none;
  }
}

/* --- below the calendar ----------------------------------------------------------------------- */
.notice-slot {
  min-height: 44px;
  display: flex;
  justify-content: center;
  align-items: center;
}
.notice {
  margin: 8px 0 0;
  padding: 6px 14px;
  border-radius: 999px;
  background: var(--ink);
  color: var(--surface);
  font-size: 0.9rem;
}
.source {
  text-align: center;
  font-size: 0.85rem;
  color: var(--ink-2);
}
.source a {
  color: var(--ink);
}
.source .linkish {
  margin-left: 8px;
}
.url-form {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  align-items: center;
  gap: 8px;
}
.url-form label {
  width: 100%;
}
.url-form input {
  font: inherit;
  width: min(420px, 100%);
  padding: 6px 10px;
  border: 1px solid var(--hairline);
  border-radius: 8px;
  background: var(--surface);
  color: var(--ink);
}
</style>
