<script setup lang="ts">
// Ambulatory glucose profile: percentiles per 15-min slot of the local day.
// One hue, light to dark: 5–95% band, 25–75% band, median line.
import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { api, type Range } from '../api'
import { VChart } from '../echarts'
import { METRIC_INFO } from '../metricInfo'
import { palette } from '../theme'
import { TARGET_MMOL, toMmol } from '../units'
import { rangeKey } from '../window'
import InfoText from './InfoText.vue'
import InfoTip from './InfoTip.vue'
import SectionToggle from './SectionToggle.vue'
import { useCollapsed } from '../collapse'

const collapsed = useCollapsed('agp')

const props = defineProps<{ range: Range }>()

const agp = useQuery({
  queryKey: computed(() => ['agp', ...rangeKey(props.range)]),
  queryFn: () => api.agp(props.range),
  enabled: computed(() => props.range.to.getTime() - props.range.from.getTime() >= 7 * 86_400_000),
})

const showTable = ref(false)

/** An AGP needs many days to mean anything (consensus: 14); below 7 it isn't drawn. */
const MIN_DAYS = 7
const tooShort = computed(
  () => props.range.to.getTime() - props.range.from.getTime() < MIN_DAYS * 86_400_000,
)

const mmol = (v: number | null | undefined) => (v == null ? null : Math.round(toMmol(v) * 10) / 10)
const hhmm = (minutes: number) =>
  `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`

const option = computed(() => {
  const p = palette.value
  const a = agp.data.value
  const at = (key: 'p5' | 'p25' | 'p50' | 'p75' | 'p95', i: number) => mmol(a?.[key][i])
  const minutes = a?.minutes ?? []
  // Stacked areas draw the bands: an invisible lower edge plus the band height on top.
  const lower = (key: 'p5' | 'p25') => minutes.map((m, i) => [m, at(key, i)])
  const height = (lo: 'p5' | 'p25', hi: 'p75' | 'p95') =>
    minutes.map((m, i) => {
      const l = at(lo, i)
      const h = at(hi, i)
      return [m, l == null || h == null ? null : Math.round((h - l) * 10) / 10]
    })
  const band = (name: string, stack: string, color: string, data: (number | null)[][]) => ({
    name,
    type: 'line',
    stack,
    data,
    showSymbol: false,
    lineStyle: { opacity: 0 },
    areaStyle: { color, opacity: 1 },
    tooltip: { show: false },
  })
  const edge = (stack: string, data: (number | null)[][]) => ({
    type: 'line',
    stack,
    data,
    showSymbol: false,
    lineStyle: { opacity: 0 },
    tooltip: { show: false },
  })

  return {
    backgroundColor: 'transparent',
    animation: false,
    textStyle: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
    grid: { left: 48, right: 16, top: 12, bottom: 28 },
    xAxis: {
      type: 'value',
      min: 0,
      max: 1440,
      interval: 180,
      axisLabel: { color: p.muted, formatter: (v: number) => hhmm(v) },
      axisLine: { lineStyle: { color: p.axis } },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: p.grid } },
    },
    yAxis: {
      type: 'value',
      min: 2,
      max: (v: { max: number }) => Math.max(16, 2 * Math.ceil((v.max + 0.5) / 2)),
      interval: 2,
      name: 'mmol/L',
      nameTextStyle: { color: p.ink2 },
      axisLabel: { color: p.muted },
      splitLine: { lineStyle: { color: p.grid } },
    },
    tooltip: {
      trigger: 'axis',
      backgroundColor: p.surface,
      borderColor: p.axis,
      textStyle: { color: p.ink },
      axisPointer: { type: 'line', lineStyle: { color: p.muted, type: 'solid' } },
      formatter: (params: { dataIndex: number }[]) => {
        const i = params[0]?.dataIndex
        if (i === undefined || !a) return ''
        const fmt = (k: 'p5' | 'p25' | 'p50' | 'p75' | 'p95') => at(k, i)?.toFixed(1) ?? '–'
        return [
          `<b>${hhmm(minutes[i]!)}–${hhmm(minutes[i]! + 15)}</b>`,
          `95%: ${fmt('p95')}`,
          `75%: ${fmt('p75')}`,
          `<b>Median: ${fmt('p50')}</b>`,
          `25%: ${fmt('p25')}`,
          `5%: ${fmt('p5')}`,
        ].join('<br>')
      },
    },
    series: [
      edge('outer', lower('p5')),
      band('5–95%', 'outer', p.agp.outer, height('p5', 'p95')),
      edge('inner', lower('p25')),
      band('25–75%', 'inner', p.agp.inner, height('p25', 'p75')),
      {
        name: 'Median',
        type: 'line',
        data: minutes.map((m, i) => [m, at('p50', i)]),
        showSymbol: false,
        smooth: 0.3,
        lineStyle: { width: 2, color: p.agp.median },
        itemStyle: { color: p.agp.median },
        markLine: {
          silent: true,
          symbol: 'none',
          label: { show: false },
          lineStyle: { color: p.axis, width: 1, type: 'solid' },
          data: [{ yAxis: TARGET_MMOL.low }, { yAxis: TARGET_MMOL.high }],
        },
      },
    ],
  }
})

const tableRows = computed(() => {
  const a = agp.data.value
  if (!a) return []
  return a.minutes
    .map((m, i) => ({ m, i }))
    .filter(({ m }) => m % 60 === 0)
    .map(({ m, i }) => ({
      time: hhmm(m),
      p5: mmol(a.p5[i]),
      p25: mmol(a.p25[i]),
      p50: mmol(a.p50[i]),
      p75: mmol(a.p75[i]),
      p95: mmol(a.p95[i]),
    }))
})
</script>

<template>
  <section class="card">
    <h2>
      <SectionToggle id="agp" title="Daily pattern (AGP)" />
      <InfoTip label="About the daily pattern"><InfoText :info="METRIC_INFO['Daily pattern (AGP)']!" /></InfoTip>
    </h2>
    <template v-if="collapsed" />
    <p v-else-if="tooShort" id="agp-body" class="muted">
      The daily pattern needs at least {{ MIN_DAYS }} days of data (14 recommended). Choose a
      longer window.
    </p>
    <div v-else-if="agp.data.value && agp.data.value.days > 0" id="agp-body">
      <div :class="{ refreshing: agp.isPlaceholderData.value }">
        <VChart :option="option" autoresize style="height: 300px" />
      </div>
      <div class="legend">
        <span><i class="line" :style="{ background: palette.agp.median }" />Median</span>
        <span><i class="box" :style="{ background: palette.agp.inner }" />25–75%</span>
        <span><i class="box" :style="{ background: palette.agp.outer }" />5–95%</span>
        <span class="muted">Lines at 3.9 and 10.0 · {{ agp.data.value.days }} days</span>
        <button type="button" class="link" @click="showTable = !showTable">
          {{ showTable ? 'Hide table' : 'Show as table' }}
        </button>
      </div>
      <div v-if="showTable" class="table-scroll">
        <table class="data">
          <thead>
            <tr>
              <th>Time</th>
              <th>5%</th>
              <th>25%</th>
              <th>Median</th>
              <th>75%</th>
              <th>95%</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in tableRows" :key="r.time">
              <td>{{ r.time }}</td>
              <td>{{ r.p5?.toFixed(1) ?? '–' }}</td>
              <td>{{ r.p25?.toFixed(1) ?? '–' }}</td>
              <td>
                <b>{{ r.p50?.toFixed(1) ?? '–' }}</b>
              </td>
              <td>{{ r.p75?.toFixed(1) ?? '–' }}</td>
              <td>{{ r.p95?.toFixed(1) ?? '–' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    <p v-else-if="agp.isPending.value" id="agp-body" class="muted">Loading…</p>
    <p v-else id="agp-body" class="muted">No readings in this window.</p>
  </section>
</template>

<style scoped>
.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  align-items: center;
  font-size: 0.85rem;
  margin-top: 4px;
}
.legend i {
  display: inline-block;
  margin-right: 6px;
  vertical-align: middle;
}
.line {
  width: 16px;
  height: 2px;
}
.box {
  width: 12px;
  height: 12px;
  border-radius: 3px;
}
.refreshing {
  opacity: 0.6;
  transition: opacity 0.2s;
}
</style>
