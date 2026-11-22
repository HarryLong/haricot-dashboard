<script setup lang="ts">
// Glucose history with insulin context, for any time range (shared with the fitness
// dashboard later). Four strips share one time axis, zoom and crosshair: glucose (mmol/L),
// bolus (U), carbs (g), basal (U/h). Separate strips instead of extra y-axes, since the
// units differ. Pump events are marked on the glucose strip.
import { useQuery } from '@tanstack/vue-query'
import { computed } from 'vue'

import { api, type Insulin, type Range } from '../api'
import { VChart } from '../echarts'
import { palette } from '../theme'
import { fmtDateTime, TARGET_MMOL, toMmol } from '../units'
import { rangeKey } from '../window'

const props = defineProps<{ range: Range }>()

const glucose = useQuery({
  queryKey: computed(() => ['glucose', ...rangeKey(props.range)]),
  queryFn: () => api.glucose(props.range),
})
const insulin = useQuery({
  queryKey: computed(() => ['insulin', ...rangeKey(props.range)]),
  queryFn: () => api.insulin(props.range),
})

type Point = [number, number | null]

/** Glucose points in mmol/L, with a break wherever readings are missing. */
const glucosePoints = computed<Point[]>(() => {
  const g = glucose.data.value
  if (!g) return []
  const maxGap = Math.max(15, 2 * g.bucket_minutes) * 60_000
  const out: Point[] = []
  g.ts.forEach((t, i) => {
    const prev = g.ts[i - 1]
    if (prev !== undefined && t - prev > maxGap) out.push([prev + 60_000, null])
    out.push([t, Math.round(toMmol(g.mgdl[i]!) * 10) / 10])
  })
  return out
})

/** Basal segments as a stepped line that drops out where there is no data. */
function basalPoints(b: Insulin['basal']): Point[] {
  const out: Point[] = []
  let prevEnd: number | null = null
  b.ts.forEach((start, i) => {
    const end = start + b.duration_min[i]! * 60_000
    if (prevEnd !== null && start > prevEnd + 60_000) out.push([prevEnd, null])
    out.push([start, b.rate_u_per_h[i]!], [end, b.rate_u_per_h[i]!])
    prevEnd = end
  })
  return out
}

const GRID = { left: 64, right: 20 }
const STRIP = 54
const TOPS = { glucose: 16, bolus: 352, carbs: 426, basal: 500 }
const GLUCOSE_HEIGHT = 300
const HEIGHT = 620

const option = computed(() => {
  const p = palette.value
  const ins = insulin.data.value
  const from = props.range.from.getTime()
  const to = props.range.to.getTime()
  // Even maximum so the 2-mmol gridlines end on a labelled line.
  const peak = Math.max(0, ...glucosePoints.value.map(([, v]) => v ?? 0))
  const maxMmol = Math.max(16, 2 * Math.ceil((peak + 0.5) / 2))

  const xAxis = (gridIndex: number, showLabels: boolean) => ({
    type: 'time' as const,
    gridIndex,
    min: from,
    max: to,
    axisLabel: { show: showLabels, color: p.muted, hideOverlap: true },
    axisLine: { lineStyle: { color: p.axis } },
    axisTick: { show: false },
    splitLine: { show: true, lineStyle: { color: p.grid } },
  })
  const yAxis = (gridIndex: number, name: string, extra: object = {}) => ({
    type: 'value' as const,
    gridIndex,
    name,
    nameLocation: 'middle' as const,
    nameGap: 44,
    nameTextStyle: { color: p.ink2 },
    axisLabel: { color: p.muted },
    splitLine: { lineStyle: { color: p.grid } },
    ...extra,
  })
  const unit = (suffix: string) => ({
    valueFormatter: (v: unknown) => (v == null ? '–' : `${v} ${suffix}`),
  })

  const pumpEvents = (ins?.pump_events ?? []).map((e) => ({
    xAxis: e.ts,
    lineStyle: { color: p.critical, width: 1, type: 'solid' as const },
    label: { show: true, formatter: e.type, color: p.ink2, fontSize: 11, position: 'insideEndTop' as const },
  }))

  return {
    backgroundColor: 'transparent',
    animation: false,
    textStyle: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
    grid: [
      { ...GRID, top: TOPS.glucose, height: GLUCOSE_HEIGHT },
      { ...GRID, top: TOPS.bolus, height: STRIP },
      { ...GRID, top: TOPS.carbs, height: STRIP },
      { ...GRID, top: TOPS.basal, height: STRIP },
    ],
    xAxis: [xAxis(0, false), xAxis(1, false), xAxis(2, false), xAxis(3, true)],
    yAxis: [
      yAxis(0, 'mmol/L', { min: 2, max: maxMmol, interval: 2 }),
      yAxis(1, 'Bolus (U)', { splitNumber: 2, minInterval: 1 }),
      yAxis(2, 'Carbs (g)', { splitNumber: 2, minInterval: 10 }),
      yAxis(3, 'Basal (U/h)', { splitNumber: 2 }),
    ],
    axisPointer: { link: [{ xAxisIndex: 'all' }], label: { backgroundColor: p.ink2 } },
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'line', lineStyle: { color: p.muted } },
      backgroundColor: p.surface,
      borderColor: p.axis,
      textStyle: { color: p.ink },
      formatter: (params: { axisValue: number; marker: string; seriesName: string; value: Point }[]) => {
        if (!params.length) return ''
        const lines = params
          .filter((s) => s.value[1] != null)
          .map((s) => `${s.marker} ${s.seriesName}: <b>${s.value[1]}</b>`)
        return [fmtDateTime(params[0]!.axisValue), ...lines].join('<br>')
      },
    },
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1, 2, 3] },
      {
        type: 'slider',
        xAxisIndex: [0, 1, 2, 3],
        bottom: 8,
        height: 22,
        borderColor: p.axis,
        textStyle: { color: p.muted },
        labelFormatter: (v: number) => fmtDateTime(v),
      },
    ],
    series: [
      {
        name: 'Glucose (mmol/L)',
        type: 'line',
        xAxisIndex: 0,
        yAxisIndex: 0,
        data: glucosePoints.value,
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 2, color: p.glucose },
        itemStyle: { color: p.glucose },
        tooltip: unit('mmol/L'),
        markArea: {
          silent: true,
          itemStyle: { color: p.targetFill },
          data: [[{ yAxis: TARGET_MMOL.low }, { yAxis: TARGET_MMOL.high }]],
        },
        markLine: {
          silent: true,
          symbol: 'none',
          label: { show: false },
          lineStyle: { color: p.axis, width: 1, type: 'solid' },
          data: [{ yAxis: TARGET_MMOL.low }, { yAxis: TARGET_MMOL.high }, ...pumpEvents],
        },
      },
      {
        name: 'Bolus (U)',
        type: 'bar',
        xAxisIndex: 1,
        yAxisIndex: 1,
        barWidth: 3,
        data: ins ? ins.boluses.ts.map((t, i) => [t, ins.boluses.units[i]]).filter((d) => d[1]) : [],
        itemStyle: { color: p.bolus, borderRadius: [2, 2, 0, 0] },
      },
      {
        name: 'Carbs (g)',
        type: 'bar',
        xAxisIndex: 2,
        yAxisIndex: 2,
        barWidth: 3,
        data: ins ? ins.boluses.ts.map((t, i) => [t, ins.boluses.carbs_g[i]]).filter((d) => d[1]) : [],
        itemStyle: { color: p.carbs, borderRadius: [2, 2, 0, 0] },
      },
      {
        name: 'Basal (U/h)',
        type: 'line',
        xAxisIndex: 3,
        yAxisIndex: 3,
        data: ins ? basalPoints(ins.basal) : [],
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 1.5, color: p.basal },
        itemStyle: { color: p.basal },
        areaStyle: { color: p.basal, opacity: 0.25 },
      },
    ],
  }
})

const noInsulin = computed(() => {
  const ins = insulin.data.value
  if (!ins) return false
  const from = props.range.from.getTime()
  const basalInWindow = ins.basal.ts.some((t, i) => t + ins.basal.duration_min[i]! * 60_000 > from)
  return ins.boluses.ts.length === 0 && !basalInWindow
})
</script>

<template>
  <section class="card">
    <h2>Glucose, insulin and carbs</h2>
    <div :class="{ refreshing: glucose.isPlaceholderData.value }">
      <VChart :option="option" autoresize :style="{ height: `${HEIGHT}px` }" />
    </div>
    <p class="muted note">
      Grey band: target 3.9–10.0 mmol/L. Drag or scroll to zoom.
      <template v-if="glucose.data.value?.bucket_minutes">
        Long window: glucose shown as {{ glucose.data.value.bucket_minutes }}-minute averages.
      </template>
      <template v-if="noInsulin">No insulin data in this window (comes from Glooko imports).</template>
    </p>
  </section>
</template>

<style scoped>
.refreshing {
  opacity: 0.6;
  transition: opacity 0.2s;
}
.note {
  font-size: 0.8rem;
  margin: 4px 0 0;
}
</style>
