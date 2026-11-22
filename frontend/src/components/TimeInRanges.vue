<script setup lang="ts">
// Stacked 100% bar of the five consensus ranges. Every segment is named and valued in the
// list below the bar, so colour never carries meaning alone (doubles as the table view).
import { computed } from 'vue'

import type { Metrics } from '../api'
import { METRIC_INFO } from '../metricInfo'
import { palette } from '../theme'
import { useCollapsed } from '../collapse'
import InfoText from './InfoText.vue'
import InfoTip from './InfoTip.vue'
import SectionToggle from './SectionToggle.vue'

const props = defineProps<{ metrics: Metrics | undefined }>()
const collapsed = useCollapsed('tir')

const rows = computed(() => {
  const m = props.metrics
  if (!m || !m.readings) return []
  const b = palette.value.bands
  return [
    { key: 'veryHigh', label: 'Very high', range: '> 13.9', pct: m.time_very_high_pct ?? 0, color: b.veryHigh },
    { key: 'high', label: 'High', range: '10.1–13.9', pct: m.time_high_pct ?? 0, color: b.high },
    { key: 'inRange', label: 'In range', range: '3.9–10.0', pct: m.time_in_range_pct ?? 0, color: b.inRange },
    { key: 'low', label: 'Low', range: '3.0–3.8', pct: m.time_low_pct ?? 0, color: b.low },
    { key: 'veryLow', label: 'Very low', range: '< 3.0', pct: m.time_very_low_pct ?? 0, color: b.veryLow },
  ]
})

/** Left-to-right order on the bar: low to high. */
const segments = computed(() => [...rows.value].reverse().filter((r) => r.pct > 0))

function perDay(pct: number): string {
  const minutes = Math.round((pct / 100) * 24 * 60)
  const h = Math.floor(minutes / 60)
  return h ? `${h} h ${minutes % 60} min` : `${minutes} min`
}
</script>

<template>
  <section class="card">
    <h2 :class="{ closed: collapsed }">
      <SectionToggle id="tir" title="Time in ranges" />
      <InfoTip label="About time in ranges"><InfoText :info="METRIC_INFO['Time in ranges']!" /></InfoTip>
    </h2>
    <template v-if="collapsed" />
    <div v-else-if="rows.length" id="tir-body">
      <div class="bar" role="img" :aria-label="rows.map((r) => `${r.label} ${r.pct.toFixed(1)}%`).join(', ')">
        <div
          v-for="s in segments"
          :key="s.key"
          class="segment"
          :style="{ flexGrow: s.pct, background: s.color }"
          :title="`${s.label}: ${s.pct.toFixed(1)}%`"
        />
      </div>
      <table class="data legend">
        <thead>
          <tr>
            <th>Range (mmol/L)</th>
            <th>Time</th>
            <th>Per day</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in rows" :key="r.key">
            <td>
              <span class="swatch" :style="{ background: r.color }" />{{ r.label }}
              <span class="muted">{{ r.range }}</span>
            </td>
            <td>{{ r.pct.toFixed(1) }}%</td>
            <td class="muted">{{ perDay(r.pct) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else id="tir-body" class="muted">No readings in this window.</p>
  </section>
</template>

<style scoped>
.bar {
  display: flex;
  gap: 2px;
  height: 28px;
  margin-bottom: 12px;
}
.segment {
  min-width: 3px;
  border-radius: 4px;
}
.swatch {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 3px;
  margin-right: 8px;
}
.legend td .muted {
  margin-left: 6px;
  font-size: 0.8rem;
}
</style>
