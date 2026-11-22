<script setup lang="ts">
// Dashboard section "Infusion sets": wear-time statistics and the days each set was worn,
// for the selected window. Entries are managed on the Infusion sets page.
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'

import { api } from '../api'
import { VChart } from '../echarts'
import { fmtDays } from '../infusion'
import { METRIC_INFO } from '../metricInfo'
import { palette } from '../theme'
import { fmtDateTime } from '../units'
import { range, rangeKey } from '../window'
import InfoText from './InfoText.vue'
import InfoTip from './InfoTip.vue'

const history = useQuery({
  queryKey: computed(() => ['infusion-history', ...rangeKey(range.value)]),
  queryFn: () => api.infusionHistory(range.value),
})

const data = computed(() => history.data.value)
const withInterval = computed(() => (data.value?.changes ?? []).filter((c) => c.interval_days != null))

const tiles = computed(() => {
  const s = data.value?.stats
  const days = data.value?.interval_days ?? 3
  if (!s) return []
  return [
    { label: 'Set changes', value: String(s.count), detail: 'in this window' },
    { label: 'Average wear time', value: fmtDays(s.mean_days), detail: `median ${fmtDays(s.median_days)}` },
    {
      label: 'Shortest / longest',
      value: `${fmtDays(s.min_days)} / ${fmtDays(s.max_days)}`,
      detail: `configured: every ${days} days`,
    },
    {
      label: 'Late changes',
      value: s.intervals ? `${s.late} of ${s.intervals}` : '–',
      detail: `worn more than ${days} days + 1 h`,
      ok: s.intervals ? s.late === 0 : undefined,
    },
  ]
})

const option = computed(() => {
  const p = palette.value
  const rows = withInterval.value
  const days = data.value?.interval_days ?? 3
  const isLate = (interval: number) => interval > days + 1 / 24
  return {
    backgroundColor: 'transparent',
    animation: false,
    textStyle: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
    grid: { left: 48, right: 16, top: 24, bottom: 28 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: p.surface,
      borderColor: p.axis,
      textStyle: { color: p.ink },
      formatter: (params: { dataIndex: number }[]) => {
        const r = rows[params[0]?.dataIndex ?? -1]
        if (!r) return ''
        return [
          `<b>Changed ${fmtDateTime(r.ts)}</b>`,
          `Previous set worn ${r.interval_days!.toFixed(1)} days${isLate(r.interval_days!) ? ' ▲ late' : ''}`,
          r.note ? `Note: ${r.note}` : '',
        ]
          .filter(Boolean)
          .join('<br>')
      },
    },
    xAxis: {
      type: 'category',
      data: rows.map((r) => new Date(r.ts).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })),
      axisLabel: { color: p.muted, hideOverlap: true },
      axisLine: { lineStyle: { color: p.axis } },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      name: 'days worn',
      min: 0,
      // Headroom above the interval line and the longest bar.
      max: (v: { max: number }) => Math.ceil(Math.max(v.max, days) + 0.5),
      nameTextStyle: { color: p.ink2 },
      axisLabel: { color: p.muted },
      splitLine: { lineStyle: { color: p.grid } },
    },
    series: [
      {
        name: 'Days worn',
        type: 'bar',
        barMaxWidth: 22,
        data: rows.map((r) => ({
          value: Math.round(r.interval_days! * 10) / 10,
          label: isLate(r.interval_days!)
            ? { show: true, position: 'top', formatter: '▲', color: p.critical, fontWeight: 'bold' }
            : { show: false },
        })),
        itemStyle: { color: p.setChange, borderRadius: [4, 4, 0, 0] },
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { color: p.ink2, width: 1, type: 'solid' },
          label: { formatter: `every ${days} d`, color: p.ink2, position: 'insideEndTop' },
          data: [{ yAxis: days }],
        },
      },
    ],
  }
})
</script>

<template>
  <div class="stack" :class="{ refreshing: history.isPlaceholderData.value }">
    <div class="tiles">
      <div v-for="t in tiles" :key="t.label" class="card tile">
        <div class="label">
          {{ t.label }}
          <InfoTip v-if="METRIC_INFO[t.label]" :label="`About ${t.label}`">
            <InfoText :info="METRIC_INFO[t.label]!" />
          </InfoTip>
        </div>
        <div class="value">{{ t.value }}</div>
        <div class="muted small">{{ t.detail }}</div>
        <div v-if="t.ok !== undefined" class="small">
          <span v-if="t.ok" class="good">✓ none late</span>
          <span v-else class="warn">▲ some late</span>
        </div>
      </div>
    </div>

    <section class="card">
      <h2>Days each set was worn</h2>
      <VChart v-if="withInterval.length" :option="option" autoresize style="height: 240px" />
      <p v-else class="muted">
        Needs at least two recorded set changes. Record them with the button at the top, or add
        past ones on the Infusion sets page.
      </p>
    </section>
  </div>
</template>

<style scoped>
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 12px;
}
.label {
  font-size: 0.85rem;
  color: var(--ink-2);
  font-weight: 600;
}
.value {
  font-size: 1.5rem;
  font-weight: 600;
}
.small {
  font-size: 0.8rem;
}
.good {
  color: var(--good);
  font-weight: 600;
}
.warn {
  color: var(--critical);
  font-weight: 600;
}
.refreshing {
  opacity: 0.6;
  transition: opacity 0.2s;
}
</style>
