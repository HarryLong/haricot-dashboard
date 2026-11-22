<script setup lang="ts">
// The dashboard: current state at the top, one time window, all statistics in one grid
// (tile type filter), then the charts.
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'

import { api } from '../api'
import AgpChart from '../components/AgpChart.vue'
import CurrentValue from '../components/CurrentValue.vue'
import GlucoseChart from '../components/GlucoseChart.vue'
import InfusionReminder from '../components/InfusionReminder.vue'
import InsulinSection from '../components/InsulinSection.vue'
import StatsGrid from '../components/StatsGrid.vue'
import TimeInRanges from '../components/TimeInRanges.vue'
import WindowSelector from '../components/WindowSelector.vue'
import { range, rangeKey, windowState } from '../window'

const metrics = useQuery({
  queryKey: computed(() => ['metrics', ...rangeKey(range.value)]),
  queryFn: () => api.metrics(range.value),
})
</script>

<template>
  <div class="stack">
    <div class="grid top">
      <CurrentValue />
      <InfusionReminder variant="card" />
    </div>

    <WindowSelector />

    <StatsGrid />

    <!-- Charts show one period; while comparing two periods they are hidden. -->
    <p v-if="windowState.compare" class="muted compare-note">
      Charts are hidden while comparing two periods. Switch off Compare to see them.
    </p>
    <template v-else>
      <GlucoseChart :range="range" />

      <div class="grid two">
        <TimeInRanges :metrics="metrics.data.value" />
        <AgpChart :range="range" />
      </div>

      <InsulinSection />
    </template>
  </div>
</template>

<style scoped>
.compare-note {
  margin: 0;
  font-size: 0.875rem;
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
</style>
