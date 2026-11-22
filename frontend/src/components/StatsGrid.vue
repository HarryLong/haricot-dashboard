<script setup lang="ts">
// All statistics in one grid. The type filter buttons (Glucose, Insulin, Infusion sets) show
// or hide individual tiles; nothing else on the page depends on them.
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'

import { api } from '../api'
import { METRIC_INFO } from '../metricInfo'
import { SECTIONS, shownSections } from '../sections'
import { glucoseTiles, infusionTiles, insulinTiles } from '../stats'
import { range, rangeKey } from '../window'
import InfoText from './InfoText.vue'
import InfoTip from './InfoTip.vue'

// Same query keys as the charts, so the data is fetched once and shared.
const metrics = useQuery({
  queryKey: computed(() => ['metrics', ...rangeKey(range.value)]),
  queryFn: () => api.metrics(range.value),
})
const insulin = useQuery({
  queryKey: computed(() => ['insulin', ...rangeKey(range.value)]),
  queryFn: () => api.insulin(range.value),
})
const infusion = useQuery({
  queryKey: computed(() => ['infusion-history', ...rangeKey(range.value)]),
  queryFn: () => api.infusionHistory(range.value),
})

const all = computed(() => [
  ...glucoseTiles(metrics.data.value),
  ...insulinTiles(insulin.data.value?.days),
  ...infusionTiles(infusion.data.value),
])
const tiles = computed(() => all.value.filter((t) => shownSections[t.type]))
const refreshing = computed(
  () =>
    metrics.isPlaceholderData.value || insulin.isPlaceholderData.value || infusion.isPlaceholderData.value,
)
const countByType = computed(() => {
  const counts: Record<string, number> = {}
  for (const t of all.value) counts[t.type] = (counts[t.type] ?? 0) + 1
  return counts
})
</script>

<template>
  <section aria-labelledby="stats-title">
    <div class="head">
      <h2 id="stats-title" class="title">Statistics</h2>
      <div class="filter" role="group" aria-label="Show statistics for">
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

    <div v-if="tiles.length" class="tiles" :class="{ refreshing }">
      <div v-for="tile in tiles" :key="tile.label" class="card tile">
        <div class="label">
          {{ tile.label }}
          <InfoTip v-if="METRIC_INFO[tile.label]" :label="`About ${tile.label}`">
            <InfoText :info="METRIC_INFO[tile.label]!" />
          </InfoTip>
        </div>
        <div class="value">{{ tile.value }}</div>
        <div v-if="tile.detail" class="detail muted">{{ tile.detail }}</div>
        <div v-if="tile.target" class="target">
          <span v-if="tile.ok === true" class="ok">✓ on target</span>
          <span v-else-if="tile.ok === false" class="miss">▲ {{ tile.miss }}</span>
          <span class="muted">{{ tile.target }}</span>
        </div>
      </div>
    </div>
    <p v-else-if="metrics.data.value" class="card muted">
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
  font-size: 1.05rem;
  font-weight: 600;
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
.tile {
  padding: 12px 14px;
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
</style>
