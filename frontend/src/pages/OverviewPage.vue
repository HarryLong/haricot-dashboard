<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'

import { api } from '../api'
import AgpChart from '../components/AgpChart.vue'
import CurrentValue from '../components/CurrentValue.vue'
import GlucoseChart from '../components/GlucoseChart.vue'
import MetricTiles from '../components/MetricTiles.vue'
import TimeInRanges from '../components/TimeInRanges.vue'
import WindowSelector from '../components/WindowSelector.vue'
import { range, rangeKey } from '../window'

const metrics = useQuery({
  queryKey: computed(() => ['metrics', ...rangeKey(range.value)]),
  queryFn: () => api.metrics(range.value),
})
</script>

<template>
  <div class="stack">
    <CurrentValue />
    <WindowSelector />
    <div :class="{ refreshing: metrics.isPlaceholderData.value }">
      <MetricTiles :metrics="metrics.data.value" />
    </div>
    <div class="grid two">
      <TimeInRanges :metrics="metrics.data.value" />
      <AgpChart :range="range" />
    </div>
    <GlucoseChart :range="range" />
  </div>
</template>

<style scoped>
.two {
  grid-template-columns: minmax(280px, 1fr) minmax(0, 2fr);
}
@media (max-width: 900px) {
  .two {
    grid-template-columns: 1fr;
  }
}
.refreshing {
  opacity: 0.6;
  transition: opacity 0.2s;
}
</style>
