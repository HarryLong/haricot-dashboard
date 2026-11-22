<script setup lang="ts">
import { computed } from 'vue'

import type { Metrics } from '../api'
import { METRIC_INFO } from '../metricInfo'
import { fmtMmol, fmtPct } from '../units'
import InfoText from './InfoText.vue'
import InfoTip from './InfoTip.vue'

const props = defineProps<{ metrics: Metrics | undefined }>()

interface Tile {
  label: string
  value: string
  detail?: string
  target?: string
  /** true = meets target, false = misses it, undefined = no target */
  ok?: boolean
  miss?: string
}

const sum = (...values: (number | undefined)[]) => values.reduce<number>((a, v) => a + (v ?? 0), 0)

/** Kovatchev risk bands (see metricInfo.ts). */
const lbgiBand = (v: number) =>
  v < 1.1 ? 'minimal risk' : v < 2.5 ? 'low risk' : v <= 5 ? 'moderate risk' : 'high risk'
const hbgiBand = (v: number) => (v < 4.5 ? 'low risk' : v <= 9 ? 'moderate risk' : 'high risk')

const tiles = computed<Tile[]>(() => {
  const m = props.metrics
  if (!m || !m.readings) return []
  const below = sum(m.time_low_pct, m.time_very_low_pct)
  const above = sum(m.time_high_pct, m.time_very_high_pct)
  return [
    {
      label: 'Time in range',
      detail: '3.9–10.0 mmol/L',
      value: fmtPct(m.time_in_range_pct),
      target: '> 70%',
      ok: (m.time_in_range_pct ?? 0) > 70,
      miss: 'below target',
    },
    {
      label: 'Time in tight range',
      detail: '3.9–7.8 mmol/L',
      value: fmtPct(m.time_in_tight_range_pct),
      target: '> 50%',
      ok: (m.time_in_tight_range_pct ?? 0) > 50,
      miss: 'below target',
    },
    {
      label: 'Time below range',
      detail: '< 3.9 mmol/L',
      value: fmtPct(below),
      target: '< 4%',
      ok: below < 4,
      miss: 'above target',
    },
    {
      label: 'Time very low',
      detail: '< 3.0 mmol/L',
      value: fmtPct(m.time_very_low_pct),
      target: '< 1%',
      ok: (m.time_very_low_pct ?? 0) < 1,
      miss: 'above target',
    },
    {
      label: 'Time above range',
      detail: '> 10.0 mmol/L',
      value: fmtPct(above),
      target: '< 25%',
      ok: above < 25,
      miss: 'above target',
    },
    {
      label: 'Time very high',
      detail: '> 13.9 mmol/L',
      value: fmtPct(m.time_very_high_pct),
      target: '< 5%',
      ok: (m.time_very_high_pct ?? 0) < 5,
      miss: 'above target',
    },
    {
      label: 'Mean glucose',
      value: `${fmtMmol(m.mean_mgdl)} mmol/L`,
      detail: `SD ${fmtMmol(m.sd_mgdl)}`,
    },
    {
      label: 'GMI',
      detail: 'estimated HbA1c',
      value: `${m.gmi_pct?.toFixed(1)}%`,
      target: `< 7% · ${m.gmi_mmol_mol?.toFixed(0)} mmol/mol`,
      ok: (m.gmi_pct ?? 99) < 7,
      miss: 'above target',
    },
    {
      label: 'CV',
      detail: 'variability',
      value: fmtPct(m.cv_pct),
      target: '≤ 36%',
      ok: (m.cv_pct ?? 99) <= 36,
      miss: 'above target',
    },
    {
      label: 'GRI',
      detail: `low ${m.gri_hypo?.toFixed(1)} · high ${m.gri_hyper?.toFixed(1)}`,
      value: m.gri?.toFixed(0) ?? '–',
      target: 'lower is better',
    },
    {
      label: 'LBGI',
      detail: lbgiBand(m.lbgi ?? 0),
      value: m.lbgi?.toFixed(1) ?? '–',
      target: '< 2.5',
      ok: (m.lbgi ?? 99) < 2.5,
      miss: 'above target',
    },
    {
      label: 'HBGI',
      detail: hbgiBand(m.hbgi ?? 0),
      value: m.hbgi?.toFixed(1) ?? '–',
      target: '< 4.5',
      ok: (m.hbgi ?? 99) < 4.5,
      miss: 'above target',
    },
    {
      label: 'Low episodes',
      detail: '< 3.9 mmol/L for ≥ 15 min',
      value: String(m.low_episodes ?? '–'),
    },
    {
      label: 'High episodes',
      detail: '> 13.9 mmol/L for ≥ 15 min',
      value: String(m.high_episodes ?? '–'),
    },
    {
      label: 'Sensor coverage',
      detail: `${m.readings.toLocaleString()} readings`,
      value: fmtPct(m.coverage_pct, 0),
      target: '≥ 70%',
      ok: m.coverage_pct >= 70,
      miss: 'below target',
    },
  ]
})
</script>

<template>
  <div v-if="tiles.length" class="tiles">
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
  <div v-else-if="metrics" class="card muted">No readings in this window.</div>
</template>

<style scoped>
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
</style>
