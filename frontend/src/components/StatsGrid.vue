<script setup lang="ts">
// All statistics in one grid. The type filter buttons (Glucose, Insulin, Infusion sets) show
// or hide individual tiles; nothing else on the page depends on them.
// Compare mode: each tile shows period A, period B and the difference A − B.
import { useQuery } from '@tanstack/vue-query'
import { computed, type ComputedRef } from 'vue'

import { api, type Range } from '../api'
import { METRIC_INFO } from '../metricInfo'
import { SECTIONS, shownSections } from '../sections'
import { diff, glucoseTiles, infusionTiles, insulinTiles, type Tile } from '../stats'
import { range, rangeB, rangeKey, windowState } from '../window'
import { useCollapsed } from '../collapse'
import InfoText from './InfoText.vue'
import InfoTip from './InfoTip.vue'
import SectionToggle from './SectionToggle.vue'

const collapsed = useCollapsed('stats')

/** All tiles for one period. Same query keys as the charts, so data is fetched once. */
function useTiles(r: ComputedRef<Range>, enabled: ComputedRef<boolean>) {
  const metrics = useQuery({
    queryKey: computed(() => ['metrics', ...rangeKey(r.value)]),
    queryFn: () => api.metrics(r.value),
    enabled,
  })
  const insulin = useQuery({
    queryKey: computed(() => ['insulin', ...rangeKey(r.value)]),
    queryFn: () => api.insulin(r.value),
    enabled,
  })
  const infusion = useQuery({
    queryKey: computed(() => ['infusion-history', ...rangeKey(r.value)]),
    queryFn: () => api.infusionHistory(r.value),
    enabled,
  })
  const tiles = computed<Tile[]>(() => [
    ...glucoseTiles(metrics.data.value),
    ...insulinTiles(insulin.data.value?.days),
    ...infusionTiles(infusion.data.value),
  ])
  const refreshing = computed(
    () =>
      metrics.isPlaceholderData.value ||
      insulin.isPlaceholderData.value ||
      infusion.isPlaceholderData.value,
  )
  return { tiles, refreshing, metrics }
}

const compare = computed(() => windowState.compare)
const a = useTiles(range, computed(() => true))
const b = useTiles(rangeB, compare)
const metrics = a.metrics

const all = a.tiles
const tiles = computed(() => all.value.filter((t) => shownSections[t.type]))
const tilesB = computed(() => new Map(b.tiles.value.map((t) => [t.label, t])))
const refreshing = computed(() => a.refreshing.value || (compare.value && b.refreshing.value))

const dateFmt = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short' })
const fmtRange = (r: Range) => `${dateFmt.format(r.from)} – ${dateFmt.format(new Date(r.to.getTime() - 1))}`
const countByType = computed(() => {
  const counts: Record<string, number> = {}
  for (const t of all.value) counts[t.type] = (counts[t.type] ?? 0) + 1
  return counts
})
</script>

<template>
  <section class="card" aria-labelledby="stats-title">
    <div class="head">
      <h2 id="stats-title" class="title">
        <SectionToggle id="stats" title="Statistics" />
        <span v-if="compare && !collapsed" class="legend muted">
          <span class="tag">A</span> {{ fmtRange(range) }} vs <span class="tag b">B</span>
          {{ fmtRange(rangeB) }} · Δ = A − B
        </span>
      </h2>
      <div v-if="!collapsed" class="filter" role="group" aria-label="Show statistics for">
        <button
          v-for="s in SECTIONS"
          :key="s.key"
          type="button"
          :aria-pressed="shownSections[s.key]"
          :class="{ on: shownSections[s.key] }"
          @click="shownSections[s.key] = !shownSections[s.key]"
        >
          <span class="check" aria-hidden="true">{{ shownSections[s.key] ? '✓' : '' }}</span>
          {{ s.label }}
          <span v-if="!countByType[s.key]" class="muted none">(no data)</span>
        </button>
      </div>
    </div>

    <div v-if="collapsed" id="stats-body" hidden />
    <div v-else-if="tiles.length" id="stats-body" class="tiles" :class="{ refreshing }">
      <div v-for="tile in tiles" :key="tile.label" class="card tile">
        <div class="label">
          {{ tile.label }}
          <InfoTip v-if="METRIC_INFO[tile.label]" :label="`About ${tile.label}`">
            <InfoText :info="METRIC_INFO[tile.label]!" />
          </InfoTip>
        </div>
        <template v-if="compare">
          <div class="value"><span class="tag">A</span>{{ tile.value }}</div>
          <div class="value-b"><span class="tag b">B</span>{{ tilesB.get(tile.label)?.value ?? '–' }}</div>
          <div
            v-for="d in [diff(tile, tilesB.get(tile.label))]"
            :key="tile.label + 'd'"
            class="delta"
            :class="d?.verdict"
          >
            <template v-if="d">
              Δ {{ d.text }}
              <span v-if="d.verdict === 'better'" class="verdict">✓ better</span>
              <span v-else-if="d.verdict === 'worse'" class="verdict">▲ worse</span>
            </template>
          </div>
        </template>
        <template v-else>
          <div class="value">{{ tile.value }}</div>
          <div v-if="tile.detail" class="detail muted">{{ tile.detail }}</div>
          <div v-if="tile.target" class="target">
            <span v-if="tile.ok === true" class="ok">✓ on target</span>
            <span v-else-if="tile.ok === false" class="miss">▲ {{ tile.miss }}</span>
            <span class="muted">{{ tile.target }}</span>
          </div>
        </template>
      </div>
    </div>
    <p v-else-if="metrics.data.value" class="muted">
      No statistics to show: switch on a type above, or pick a window with data.
    </p>
  </section>
</template>

<style scoped>
.head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  margin-bottom: 10px;
}
.title {
  margin: 0;
}
.filter {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.filter button {
  font: inherit;
  font-size: 0.875rem;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 12px 4px 8px;
  border-radius: 999px;
  border: 1px solid var(--hairline);
  background: transparent;
  color: var(--muted);
  cursor: pointer;
}
.filter button.on {
  color: var(--ink);
  background: var(--surface);
  border-color: var(--ink-2);
  font-weight: 600;
}
.filter button:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
}
.check {
  display: inline-block;
  width: 1em;
  text-align: center;
}
.none {
  font-weight: 400;
  font-size: 0.8rem;
}
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 12px;
}
/* Tiles inside the Statistics card: page-coloured, so they read as tiles within the card. */
.tile {
  padding: 12px 14px;
  background: var(--page);
}
.label {
  font-size: 0.85rem;
  color: var(--ink-2);
  font-weight: 600;
}
.value {
  font-size: 1.5rem;
  font-weight: 600;
  margin: 2px 0;
}
.detail,
.target {
  font-size: 0.8rem;
}
.target {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 8px;
  margin-top: 4px;
}
.ok {
  color: var(--good);
  font-weight: 600;
}
.miss {
  color: var(--critical);
  font-weight: 600;
}
.refreshing {
  opacity: 0.6;
  transition: opacity 0.2s;
}
.legend {
  font-size: 0.85rem;
  font-weight: 400;
  margin-left: 12px;
}
.tag {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  margin-right: 6px;
  border-radius: 4px;
  border: 1px solid var(--ink-2);
  color: var(--ink);
  font-size: 0.7rem;
  font-weight: 700;
  vertical-align: middle;
}
.tag.b {
  background: var(--hairline);
}
.value-b {
  font-size: 1.1rem;
  font-weight: 500;
  color: var(--ink-2);
  margin-bottom: 4px;
}
.delta {
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--ink-2);
}
.delta.better {
  color: var(--good);
}
.delta.worse {
  color: var(--critical);
}
.verdict {
  margin-left: 4px;
}
</style>
