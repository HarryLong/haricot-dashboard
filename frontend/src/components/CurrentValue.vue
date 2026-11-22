<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'

import { api } from '../api'
import { fmtAge, fmtMmol, fmtTime, toMmol, TREND_ARROWS, TREND_LABELS } from '../units'

const STALE_AFTER_S = 15 * 60

const latest = useQuery({ queryKey: ['latest'], queryFn: api.latest, refetchInterval: 60_000 })

const data = computed(() => latest.data.value)
const stale = computed(() => (data.value?.age_s ?? Infinity) > STALE_AFTER_S)
const delta = computed(() => {
  const d = data.value?.delta_5min_mgdl
  if (d == null) return null
  const mmol = toMmol(d)
  return `${mmol >= 0 ? '+' : '−'}${Math.abs(mmol).toFixed(1)} mmol/L per 5 min`
})
</script>

<template>
  <section class="card current" aria-live="polite">
    <template v-if="data && data.mgdl != null">
      <div class="value" :class="{ stale }">
        <span class="number">{{ fmtMmol(data.mgdl) }}</span>
        <span class="unit">mmol/L</span>
        <span
          v-if="data.trend && TREND_ARROWS[data.trend]"
          class="arrow"
          :title="TREND_LABELS[data.trend]"
          :aria-label="TREND_LABELS[data.trend]"
          >{{ TREND_ARROWS[data.trend] }}</span
        >
      </div>
      <div class="meta">
        <span v-if="stale" class="warn">▲ No new reading for {{ fmtAge(data.age_s ?? 0).replace(' ago', '') }}</span>
        <span v-else>{{ fmtAge(data.age_s ?? 0) }} · {{ fmtTime(data.ts!) }}</span>
        <span v-if="delta && !stale" class="muted">{{ delta }}</span>
        <span v-if="data.trend && TREND_LABELS[data.trend] && !stale" class="muted">{{ TREND_LABELS[data.trend] }}</span>
      </div>
    </template>
    <div v-else-if="latest.isPending.value" class="muted">Loading…</div>
    <div v-else class="muted">No readings yet.</div>
  </section>
</template>

<style scoped>
.current {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px 24px;
}
.value {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.number {
  font-size: 3rem;
  font-weight: 600;
  line-height: 1;
}
.unit {
  color: var(--ink-2);
}
.arrow {
  font-size: 2rem;
  line-height: 1;
}
.stale .number,
.stale .arrow {
  color: var(--muted);
}
.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  font-size: 0.9rem;
}
.warn {
  color: var(--critical);
  font-weight: 600;
}
</style>
