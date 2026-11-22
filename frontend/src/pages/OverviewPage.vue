<script setup lang="ts">
// The dashboard: current state at the top, one time window, statistics groups that the
// type filter switches on/off, and the glucose history chart.
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'

import { api } from '../api'
import AgpChart from '../components/AgpChart.vue'
import CurrentValue from '../components/CurrentValue.vue'
import GlucoseChart from '../components/GlucoseChart.vue'
import InfusionReminder from '../components/InfusionReminder.vue'
import InfusionStatsSection from '../components/InfusionStatsSection.vue'
import InsulinSection from '../components/InsulinSection.vue'
import MetricTiles from '../components/MetricTiles.vue'
import SectionFilter from '../components/SectionFilter.vue'
import TimeInRanges from '../components/TimeInRanges.vue'
import WindowSelector from '../components/WindowSelector.vue'
import { shownSections } from '../sections'
import { range, rangeKey } from '../window'

const metrics = useQuery({
  queryKey: computed(() => ['metrics', ...rangeKey(range.value)]),
  queryFn: () => api.metrics(range.value),
  enabled: computed(() => shownSections.glucose),
})
</script>

<template>
  <div class="stack">
    <div class="grid top">
      <CurrentValue />
      <InfusionReminder variant="card" />
    </div>

    <div class="filters">
      <WindowSelector />
      <SectionFilter />
    </div>

    <section v-if="shownSections.glucose" class="group" aria-labelledby="g-glucose">
      <h2 id="g-glucose" class="group-title">Glucose</h2>
      <div class="stack">
        <div :class="{ refreshing: metrics.isPlaceholderData.value }">
          <MetricTiles :metrics="metrics.data.value" />
        </div>
        <div class="grid two">
          <TimeInRanges :metrics="metrics.data.value" />
          <AgpChart :range="range" />
        </div>
      </div>
    </section>

    <section v-if="shownSections.insulin" class="group" aria-labelledby="g-insulin">
      <h2 id="g-insulin" class="group-title">Insulin</h2>
      <InsulinSection />
    </section>

    <section v-if="shownSections.infusion" class="group" aria-labelledby="g-infusion">
      <h2 id="g-infusion" class="group-title">Infusion sets</h2>
      <InfusionStatsSection />
    </section>

    <GlucoseChart :range="range" />
  </div>
</template>

<style scoped>
.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 24px;
}
.group-title {
  margin: 8px 0 10px;
  font-size: 1.05rem;
  font-weight: 600;
  color: var(--ink);
}
.two {
  grid-template-columns: minmax(280px, 1fr) minmax(0, 2fr);
}
.top {
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  align-items: stretch;
}
@media (max-width: 900px) {
  .two,
  .top {
    grid-template-columns: 1fr;
  }
}
.refreshing {
  opacity: 0.6;
  transition: opacity 0.2s;
}
</style>
