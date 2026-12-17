<script setup lang="ts">
// Every cheese of every year: filter (year, grade, origin, text), sort (together, Alex,
// Harry, disagreement, date, name). Filters live in the URL so a view can be bookmarked.
// Above the list: Alex vs Harry scatter and the per-year averages.
import type { EChartsOption } from 'echarts'
import { computed, ref } from 'vue'
import { type LocationQueryValue, useRoute, useRouter } from 'vue-router'

import {
  type Cheese,
  cheeseChartColors,
  disagreement,
  fmtGrade,
  mean,
  summarise,
  together,
  useCheeses,
} from '../cheese'
import CheeseSheet from '../components/CheeseSheet.vue'
import { VChart } from '../echarts'
import { escapeHtml } from '../notes'

const route = useRoute()
const router = useRouter()
const { query, cheeses } = useCheeses()

// --- filters in the URL -----------------------------------------------------------------------
const first = (v: LocationQueryValue | LocationQueryValue[] | undefined) =>
  (Array.isArray(v) ? v[0] : v) ?? undefined

function param(key: string, fallback: string) {
  return computed<string>({
    get: () => first(route.query[key]) ?? fallback,
    set: (value) =>
      router.replace({ query: { ...route.query, [key]: value === fallback ? undefined : value } }),
  })
}

const search = param('q', '')
const yearsParam = param('years', '')
const basis = param('by', 'together') // whose grade the grade filter looks at
const minGrade = param('min', '0')
const maxGrade = param('max', '10')
const origin = param('origin', '')
const sortBy = param('sort', 'together')
const sortDir = param('dir', 'desc')

const allYears = computed(() => [...new Set(cheeses.value.map((c) => c.year))].sort((a, b) => a - b))
const selectedYears = computed(() => new Set(yearsParam.value.split(',').filter(Boolean).map(Number)))
function toggleYear(y: number) {
  const next = new Set(selectedYears.value)
  if (next.has(y)) next.delete(y)
  else next.add(y)
  yearsParam.value = [...next].sort().join(',')
}
const origins = computed(() =>
  [...new Set(cheeses.value.map((c) => c.origin).filter((o): o is string => !!o))].sort(),
)
const GRADE_STEPS = Array.from({ length: 21 }, (_, i) => i / 2)

const BASES = [
  { value: 'together', label: 'Together' },
  { value: 'alex', label: 'Alex' },
  { value: 'harry', label: 'Harry' },
] as const
const SORTS = [
  { value: 'together', label: 'Grade together' },
  { value: 'alex', label: "Alex's grade" },
  { value: 'harry', label: "Harry's grade" },
  { value: 'disagreement', label: 'Disagreement' },
  { value: 'date', label: 'Date' },
  { value: 'name', label: 'Name' },
] as const

function score(c: Cheese, key: string): number | null {
  if (key === 'alex') return c.grade_alex
  if (key === 'harry') return c.grade_harry
  if (key === 'disagreement') return disagreement(c)
  return together(c)
}

/** Picked on the scatter: only cheeses with exactly these two grades. */
const point = ref<[number, number] | null>(null)

const filtersActive = computed(
  () =>
    !!search.value ||
    selectedYears.value.size > 0 ||
    minGrade.value !== '0' ||
    maxGrade.value !== '10' ||
    !!origin.value,
)
function clearFilters() {
  router.replace({ query: { sort: route.query.sort, dir: route.query.dir } })
  point.value = null
}

/** Year, grade, origin and text filters (not the scatter point: the scatter shows these). */
const filtered = computed(() => {
  const q = search.value.trim().toLocaleLowerCase()
  const lo = Number(minGrade.value)
  const hi = Number(maxGrade.value)
  const gradeFilter = lo > 0 || hi < 10
  return cheeses.value.filter((c) => {
    if (selectedYears.value.size && !selectedYears.value.has(c.year)) return false
    if (origin.value && c.origin !== origin.value) return false
    if (q && !`${c.name} ${c.comment ?? ''} ${c.origin ?? ''}`.toLocaleLowerCase().includes(q)) return false
    if (gradeFilter) {
      const g = score(c, basis.value)
      if (g == null || g < lo || g > hi) return false
    }
    return true
  })
})

const listed = computed(() => {
  const rows = point.value
    ? filtered.value.filter((c) => c.grade_alex === point.value![0] && c.grade_harry === point.value![1])
    : [...filtered.value]
  const dir = sortDir.value === 'asc' ? 1 : -1
  const chrono = (a: Cheese, b: Cheese) => a.year - b.year || a.day - b.day
  if (sortBy.value === 'date') return rows.sort((a, b) => dir * chrono(a, b))
  if (sortBy.value === 'name') return rows.sort((a, b) => dir * a.name.localeCompare(b.name))
  return rows.sort((a, b) => {
    const sa = score(a, sortBy.value)
    const sb = score(b, sortBy.value)
    if (sa == null || sb == null) return sa == null ? (sb == null ? chrono(a, b) : 1) : -1 // ungraded last
    return dir * (sa - sb) || chrono(a, b)
  })
})

const stats = computed(() => {
  const rows = filtered.value
  const both = rows.filter((c) => disagreement(c) != null)
  return {
    count: rows.length,
    alex: mean(rows.map((c) => c.grade_alex)),
    harry: mean(rows.map((c) => c.grade_harry)),
    together: mean(rows.map(together)),
    agreePct: both.length ? (100 * both.filter((c) => disagreement(c)! <= 1).length) / both.length : null,
  }
})

const yearRows = computed(() =>
  allYears.value.map((y) => summarise(y, cheeses.value.filter((c) => c.year === y))),
)

// --- scatter: Alex (x) vs Harry (y) ---------------------------------------------------------------
interface Point {
  value: [number, number]
  names: Cheese[]
  symbolSize: number
}
const points = computed<Point[]>(() => {
  const groups = new Map<string, Point>()
  for (const c of filtered.value) {
    if (c.grade_alex == null || c.grade_harry == null) continue
    const key = `${c.grade_alex}|${c.grade_harry}`
    const p = groups.get(key) ?? { value: [c.grade_alex, c.grade_harry], names: [], symbolSize: 0 }
    p.names.push(c)
    groups.set(key, p)
  }
  // Area grows with the number of cheeses on the same pair of grades.
  for (const p of groups.values()) p.symbolSize = Math.max(10, 9 * Math.sqrt(p.names.length))
  return [...groups.values()]
})

const chartOption = computed<EChartsOption>(() => {
  const col = cheeseChartColors.value
  const axis = (name: string) => ({
    type: 'value' as const,
    min: 0,
    max: 10,
    interval: 2,
    name,
    nameLocation: 'middle' as const,
    nameGap: 26,
    nameTextStyle: { color: col.ink2, fontWeight: 600 as const },
    axisLabel: { color: col.muted },
    axisLine: { show: false },
    axisTick: { show: false },
    splitLine: { lineStyle: { color: col.grid } },
  })
  return {
    animationDuration: 300,
    grid: { left: 44, right: 14, top: 12, bottom: 40 },
    xAxis: axis('Alex'),
    yAxis: axis('Harry'),
    tooltip: {
      trigger: 'item',
      backgroundColor: col.surface,
      borderColor: col.grid,
      textStyle: { color: col.ink },
      formatter: (p: unknown) => {
        const pt = (p as { data: Point }).data
        const [a, h] = pt.value
        const names = pt.names
          .slice(0, 8)
          .map((c) => `${escapeHtml(c.name)} <span style="color:${col.muted}">${c.year}</span>`)
        if (pt.names.length > 8) names.push(`+ ${pt.names.length - 8} more`)
        return `<b>Alex ${fmtGrade(a)} · Harry ${fmtGrade(h)}</b><br/>${names.join('<br/>')}`
      },
    },
    series: [
      {
        type: 'scatter',
        data: points.value,
        itemStyle: { color: col.dot, opacity: 0.85, borderColor: col.surface, borderWidth: 2 },
        emphasis: { scale: 1.2 },
        cursor: 'pointer',
        markLine: {
          silent: true,
          symbol: 'none',
          label: { show: false },
          lineStyle: { color: col.muted, type: 'dashed', width: 1 },
          data: [[{ coord: [0, 0] }, { coord: [10, 10] }]],
        },
      },
    ],
  }
})

function onPointClick(e: { data?: unknown }) {
  const pt = e.data as Point | undefined
  if (!pt) return
  const same = point.value && point.value[0] === pt.value[0] && point.value[1] === pt.value[1]
  point.value = same ? null : pt.value
}

// --- editing ----------------------------------------------------------------------------------------
const sheet = ref<InstanceType<typeof CheeseSheet>>()
const edit = (c: Cheese) => sheet.value?.open(c.year, c.day, c)
const pct = (g: number | null) => `${((g ?? 0) / 10) * 100}%`
</script>

<template>
  <div class="cheeses-page">
    <h1>All cheeses</h1>

    <div class="filters" role="search">
      <input v-model="search" type="search" class="search" placeholder="Search name, comment…" aria-label="Search" />

      <div class="group" role="group" aria-label="Years">
        <button type="button" class="chip" :aria-pressed="selectedYears.size === 0" @click="yearsParam = ''">
          All years
        </button>
        <button
          v-for="y in allYears"
          :key="y"
          type="button"
          class="chip"
          :aria-pressed="selectedYears.has(y)"
          @click="toggleYear(y)"
        >
          {{ y }}
        </button>
      </div>

      <div class="group">
        <label for="basis">Grade</label>
        <select id="basis" v-model="basis">
          <option v-for="b in BASES" :key="b.value" :value="b.value">{{ b.label }}</option>
        </select>
        <select v-model="minGrade" aria-label="Lowest grade">
          <option v-for="g in GRADE_STEPS" :key="g" :value="String(g)">{{ g }}</option>
        </select>
        <span class="muted">to</span>
        <select v-model="maxGrade" aria-label="Highest grade">
          <option v-for="g in GRADE_STEPS" :key="g" :value="String(g)">{{ g }}</option>
        </select>
      </div>

      <div v-if="origins.length" class="group">
        <label for="origin">Origin</label>
        <select id="origin" v-model="origin">
          <option value="">All</option>
          <option v-for="o in origins" :key="o" :value="o">{{ o }}</option>
        </select>
      </div>

      <div class="group">
        <label for="sort">Sort</label>
        <select id="sort" v-model="sortBy">
          <option v-for="s in SORTS" :key="s.value" :value="s.value">{{ s.label }}</option>
        </select>
        <button
          type="button"
          class="chip dir"
          :aria-label="sortDir === 'desc' ? 'Highest first (click for lowest first)' : 'Lowest first (click for highest first)'"
          @click="sortDir = sortDir === 'desc' ? 'asc' : 'desc'"
        >
          {{ sortDir === 'desc' ? '↓ High first' : '↑ Low first' }}
        </button>
      </div>

      <button v-if="filtersActive || point" type="button" class="linkish" @click="clearFilters">Clear filters</button>
    </div>

    <p v-if="query.isError.value" class="muted">Could not load the cheeses: {{ query.error.value?.message }}</p>

    <dl class="stats">
      <div>
        <dt>Cheeses</dt>
        <dd>{{ stats.count }}</dd>
      </div>
      <div>
        <dt><span class="person-dot alex" aria-hidden="true" /> Alex ⌀</dt>
        <dd>{{ fmtGrade(stats.alex) }}</dd>
      </div>
      <div>
        <dt><span class="person-dot harry" aria-hidden="true" /> Harry ⌀</dt>
        <dd>{{ fmtGrade(stats.harry) }}</dd>
      </div>
      <div>
        <dt>Together ⌀</dt>
        <dd>{{ fmtGrade(stats.together) }}</dd>
      </div>
      <div v-if="stats.agreePct != null">
        <dt>Agree within 1 point</dt>
        <dd>{{ Math.round(stats.agreePct) }} %</dd>
      </div>
    </dl>

    <div class="overview">
      <section class="card scatter">
        <h2>Alex vs Harry</h2>
        <p class="hint">
          One dot per pair of grades (bigger = more cheeses). On the dashed line you agree. Tap a dot to list
          those cheeses.
        </p>
        <div class="chart-wrap">
          <VChart :option="chartOption" autoresize class="chart" @click="onPointClick" />
          <span class="corner tl">Harry liked it more</span>
          <span class="corner br">Alex liked it more</span>
        </div>
      </section>

      <section class="card years">
        <h2>By year</h2>
        <table class="data">
          <thead>
            <tr>
              <th>Year</th>
              <th>Cheeses</th>
              <th><span class="person-dot alex" aria-hidden="true" /> Alex</th>
              <th><span class="person-dot harry" aria-hidden="true" /> Harry</th>
              <th>Together</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in yearRows" :key="r.year">
              <td><RouterLink :to="`/${r.year}`">{{ r.year }}</RouterLink></td>
              <td>{{ r.count }}</td>
              <td>{{ fmtGrade(r.alex) }}</td>
              <td>{{ fmtGrade(r.harry) }}</td>
              <td>
                <strong>{{ fmtGrade(r.together) }}</strong>
              </td>
            </tr>
          </tbody>
        </table>
        <ul class="bests">
          <li v-for="r in yearRows.filter((r) => r.best)" :key="r.year">
            <span class="muted">{{ r.year }}</span> ★ {{ r.best!.name }}
            <span class="muted">({{ fmtGrade(together(r.best!)) }})</span>
          </li>
        </ul>
      </section>
    </div>

    <p v-if="point" class="point-filter">
      Showing cheeses with Alex {{ fmtGrade(point[0]) }} · Harry {{ fmtGrade(point[1]) }}
      <button type="button" class="linkish" @click="point = null">Show all</button>
    </p>

    <ol class="list">
      <li v-for="(c, i) in listed" :key="`${c.year}-${c.day}`">
        <button type="button" class="row" :aria-label="`Edit ${c.name}`" @click="edit(c)">
          <span class="rank">{{ i + 1 }}</span>
          <span class="main">
            <span class="title">
              <strong class="name">{{ c.name }}</strong>
              <span v-if="c.origin" class="origin">{{ c.origin }}</span>
            </span>
            <span class="when">{{ c.year }} · day {{ c.day }}</span>
            <span v-if="c.comment" class="comment">“{{ c.comment }}”</span>
          </span>
          <span class="bars">
            <span class="bar-row">
              <span class="who">Alex</span>
              <span class="track"><span class="fill alex" :style="{ width: pct(c.grade_alex) }" /></span>
              <span class="val">{{ fmtGrade(c.grade_alex) }}</span>
            </span>
            <span class="bar-row">
              <span class="who">Harry</span>
              <span class="track"><span class="fill harry" :style="{ width: pct(c.grade_harry) }" /></span>
              <span class="val">{{ fmtGrade(c.grade_harry) }}</span>
            </span>
          </span>
          <span class="avg" :title="'Together'">{{ fmtGrade(together(c)) }}</span>
        </button>
      </li>
    </ol>
    <p v-if="!listed.length && !query.isPending.value" class="muted empty">No cheese matches these filters.</p>

    <CheeseSheet ref="sheet" :origins="origins" />
  </div>
</template>

<style scoped>
.cheeses-page {
  max-width: 1080px;
  margin: 0 auto;
}
h1 {
  font-family: Georgia, 'Times New Roman', serif;
  font-size: clamp(1.6rem, 4vw, 2.2rem);
  margin: 4px 0 14px;
}
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 18px;
  margin-bottom: 16px;
}
.group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.group label {
  font-size: 0.85rem;
  color: var(--ink-2);
  font-weight: 600;
}
.search,
select {
  font: inherit;
  font-size: 0.9rem;
  padding: 5px 8px;
  border: 1px solid var(--hairline);
  border-radius: 8px;
  background: var(--surface);
  color: var(--ink);
}
.search {
  width: min(240px, 100%);
}
.search:focus-visible,
select:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.linkish {
  font: inherit;
  font-size: 0.85rem;
  background: none;
  border: none;
  padding: 0;
  color: var(--ink-2);
  text-decoration: underline;
  cursor: pointer;
}

.stats {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 28px;
  margin: 0 0 16px;
}
.stats div {
  display: flex;
  flex-direction: column;
}
.stats dt {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 0.75rem;
  color: var(--muted);
  text-transform: uppercase;
  letter-spacing: 0.05em;
}
.stats dd {
  margin: 0;
  font-size: 1.25rem;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

.overview {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
  gap: 16px;
  margin-bottom: 18px;
}
@media (max-width: 760px) {
  .overview {
    grid-template-columns: minmax(0, 1fr);
  }
}
.hint {
  margin: -4px 0 6px;
  font-size: 0.8rem;
  color: var(--muted);
}
.chart-wrap {
  position: relative;
}
.chart {
  height: 300px;
}
.corner {
  position: absolute;
  font-size: 0.75rem;
  color: var(--muted);
  pointer-events: none;
}
.corner.tl {
  left: 54px;
  top: 16px;
}
.corner.br {
  right: 18px;
  bottom: 48px;
}
.years table th,
.years table td {
  white-space: nowrap;
}
.years th .person-dot {
  margin-right: 3px;
}
.years a {
  color: var(--ink);
}
.bests {
  list-style: none;
  padding: 0;
  margin: 12px 0 0;
  font-size: 0.85rem;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.point-filter {
  font-size: 0.9rem;
  margin: 0 0 10px;
}

/* --- ranked list ------------------------------------------------------------------------------- */
.list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.row {
  width: 100%;
  display: grid;
  grid-template-columns: 2.2em minmax(0, 1fr) minmax(150px, 230px) 3em;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  font: inherit;
  text-align: left;
  color: var(--ink);
  background: var(--surface);
  border: 1px solid var(--hairline);
  border-radius: 12px;
  cursor: pointer;
}
.row:hover {
  border-color: var(--muted);
}
.row:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}
.rank {
  font-family: Georgia, serif;
  font-weight: 700;
  color: var(--muted);
  text-align: right;
  font-variant-numeric: tabular-nums;
}
.main {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.title {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.name {
  overflow-wrap: anywhere;
}
.origin {
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  padding: 0 5px;
  border-radius: 4px;
  border: 1px solid var(--hairline);
  color: var(--ink-2);
}
.when {
  font-size: 0.8rem;
  color: var(--muted);
}
.comment {
  font-size: 0.85rem;
  font-style: italic;
  color: var(--ink-2);
  margin-top: 2px;
}
.bars {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.bar-row {
  display: grid;
  grid-template-columns: 3em minmax(0, 1fr) 2.2em;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
}
.who {
  color: var(--muted);
}
.track {
  height: 8px;
  border-radius: 4px;
  background: var(--hairline);
  overflow: hidden;
}
.fill {
  display: block;
  height: 100%;
  border-radius: 0 4px 4px 0;
}
.fill.alex {
  background: var(--alex);
}
.fill.harry {
  background: var(--harry);
}
.val {
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  text-align: right;
}
.avg {
  font-size: 1.3rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  text-align: right;
}
@media (max-width: 600px) {
  .row {
    grid-template-columns: 1.6em minmax(0, 1fr) 2.4em;
    gap: 6px 10px;
    padding: 10px;
  }
  .bars {
    grid-column: 2 / 4;
    grid-row: 2;
  }
  .avg {
    grid-row: 1;
    grid-column: 3;
  }
}
.empty {
  text-align: center;
  padding: 24px 0;
}
</style>
