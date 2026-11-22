<script setup lang="ts">
// Glucose history with insulin context in one plot, for any time range (shared with the
// fitness dashboard later). Each layer can be switched on and off.
//
// Avoiding the dual-axis trap: boluses get no y-scale of their own. Each pump entry (carbs
// entered + the bolus delivered for them) is one ▼ marker placed just below the glucose line at
// its time (size grows with the dose), so it lines up with glucose by time only. Basal
// (U/h) is the one layer with its own scale: a translucent band confined to the bottom
// quarter of the plot, with a small right-hand axis.
import { useQuery } from '@tanstack/vue-query'
import { computed, reactive, ref, watch } from 'vue'

import { api, type Insulin, type Range } from '../api'
import { VChart } from '../echarts'
import { palette } from '../theme'
import { fmtDateTime, fmtTime, TARGET_MMOL, toMmol } from '../units'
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
const setChanges = useQuery({
  queryKey: computed(() => ['infusion-chart', ...rangeKey(props.range)]),
  queryFn: () => api.infusionHistory(props.range),
})

// --- layer toggles (remembered per browser) ------------------------------------------------

type Layer = 'glucose' | 'bolus' | 'basal' | 'sets' | 'events'
const LAYERS: { key: Layer; label: string }[] = [
  { key: 'glucose', label: 'Glucose' },
  { key: 'bolus', label: 'Bolus & carbs' },
  { key: 'basal', label: 'Basal' },
  { key: 'sets', label: 'Set changes' },
  { key: 'events', label: 'Pump alarms' },
]
const STORAGE_KEY = 'glucose.chart.layers'

function loadLayers(): Record<Layer, boolean> {
  const all: Record<Layer, boolean> = {
    glucose: true,
    bolus: true,
    basal: true,
    sets: true,
    events: true,
  }
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}')
    for (const key of Object.keys(all) as Layer[]) {
      if (typeof saved[key] === 'boolean') all[key] = saved[key]
    }
  } catch {
    /* storage unavailable: defaults */
  }
  return all
}
const shown = reactive(loadLayers())
watch(shown, (v) => {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(v))
  } catch {
    /* storage unavailable */
  }
})

// --- data preparation ----------------------------------------------------------------------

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

/** Glucose (mmol/L) at a time: nearest reading within 15 min, else null. */
function glucoseAt(t: number): number | null {
  const pts = glucosePoints.value
  let lo = 0
  let hi = pts.length - 1
  if (hi < 0) return null
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (pts[mid]![0] < t) lo = mid + 1
    else hi = mid
  }
  let best: Point | null = null
  for (const i of [lo - 1, lo]) {
    const p = pts[i]
    if (p && p[1] != null && (!best || Math.abs(p[0] - t) < Math.abs(best[0] - t))) best = p
  }
  return best && Math.abs(best[0] - t) <= 15 * 60_000 ? best[1] : null
}

/** One pump entry: carbs entered and the bolus delivered for them (either may be absent). */
interface BolusEvent {
  t: number
  units: number
  carbs: number | null
  y: number
}
const MARKER_OFFSET = 0.9 // mmol/L between the line and a marker
const FALLBACK_Y = 3 // where markers sit when there is no glucose reading at that time

const events = computed<BolusEvent[]>(() => {
  const b = insulin.data.value?.boluses
  if (!b) return []
  return b.ts.map((t, i) => ({
    t,
    units: b.units[i] ?? 0,
    carbs: b.carbs_g[i] ?? null,
    y: Math.max(2.2, (glucoseAt(t) ?? FALLBACK_Y) - MARKER_OFFSET),
  }))
})

/** "20 g · 2 U", "2 U" (correction) or "15 g" (carbs only). */
function describe(e: BolusEvent): string {
  const parts = []
  if (e.carbs) parts.push(`${Math.round(e.carbs)} g`)
  if (e.units > 0) parts.push(fmtUnits(e.units))
  return parts.join(' · ')
}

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

function basalAt(t: number): number | null {
  const b = insulin.data.value?.basal
  if (!b) return null
  for (let i = b.ts.length - 1; i >= 0; i--) {
    if (b.ts[i]! <= t) return t < b.ts[i]! + b.duration_min[i]! * 60_000 ? b.rate_u_per_h[i]! : null
  }
  return null
}

// Amount labels only when zoomed in far enough to read them.
const LABEL_MAX_SPAN = 2 * 86_400_000
const zoom = ref<{ start: number; end: number }>({ start: 0, end: 100 })
watch(
  () => rangeKey(props.range).join(),
  () => (zoom.value = { start: 0, end: 100 }),
)
interface ZoomPayload {
  start?: number
  end?: number
  batch?: { start?: number; end?: number }[]
}
function onZoom(payload: unknown) {
  const e = payload as ZoomPayload
  const z = e.batch?.[0] ?? e
  if (z.start !== undefined && z.end !== undefined) zoom.value = { start: z.start, end: z.end }
}
/** Milliseconds currently visible (window narrowed by the zoom). */
function visibleSpan(): number {
  const span = props.range.to.getTime() - props.range.from.getTime()
  return (span * (zoom.value.end - zoom.value.start)) / 100
}
const showLabels = computed(() => visibleSpan() <= LABEL_MAX_SPAN)

const fmtUnits = (u: number) => `${u % 1 === 0 ? u.toFixed(0) : u.toFixed(1)} U`

// --- chart -----------------------------------------------------------------------------------

const HEIGHT = 460

const option = computed(() => {
  const p = palette.value
  const ins = insulin.data.value
  const from = props.range.from.getTime()
  const to = props.range.to.getTime()

  // Even maximum so the 2-mmol gridlines end on a labelled line.
  const peak = Math.max(0, ...glucosePoints.value.map(([, v]) => v ?? 0))
  const maxMmol = Math.max(16, 2 * Math.ceil((peak + 0.5) / 2))

  // Basal axis scaled so the band fills only the bottom quarter of the plot.
  const basal = ins ? basalPoints(ins.basal) : []
  const basalPeak = Math.max(0.5, ...basal.map(([, v]) => v ?? 0))
  const basalTop = Math.ceil(basalPeak)

  const series: object[] = []
  // Target band and lines always shown (context, not data); carried by an invisible series
  // so they stay when the glucose layer is off.
  series.push({
    name: 'Target',
    type: 'line',
    data: [],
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
      data: [
        { yAxis: TARGET_MMOL.low },
        { yAxis: TARGET_MMOL.high },
        ...(shown.sets
          ? (setChanges.data.value?.changes ?? []).map((c) => ({
              xAxis: c.ts,
              lineStyle: { color: p.setChange, width: 1.5, type: 'solid' },
              label: {
                show: true,
                formatter: 'Set change',
                color: p.ink2,
                fontSize: 11,
                position: 'insideEndTop',
              },
            }))
          : []),
        ...(shown.events
          ? (ins?.pump_events ?? []).map((e) => ({
              xAxis: e.ts,
              lineStyle: { color: p.critical, width: 1, type: 'solid' },
              label: {
                show: true,
                formatter: e.type,
                color: p.ink2,
                fontSize: 11,
                position: 'insideEndTop',
              },
            }))
          : []),
      ],
    },
  })
  if (shown.basal) {
    series.push({
      name: 'Basal',
      type: 'line',
      yAxisIndex: 1,
      data: basal,
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 1, color: p.basal },
      areaStyle: { color: p.basal, opacity: 0.22 },
      z: 1,
    })
  }
  if (shown.glucose) {
    series.push({
      name: 'Glucose',
      type: 'line',
      data: glucosePoints.value,
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 2, color: p.glucose },
      z: 3,
    })
  }
  if (shown.bolus) {
    series.push({
      name: 'Bolus & carbs',
      type: 'scatter',
      data: events.value.map((e) => [e.t, e.y]),
      symbol: 'triangle',
      symbolRotate: 180,
      // Marker area grows with the insulin dose; carbs-only entries get the smallest size.
      symbolSize: (_: unknown, params: { dataIndex: number }) =>
        8 + 4 * Math.sqrt(events.value[params.dataIndex]!.units),
      itemStyle: { color: p.bolus, borderColor: p.surface, borderWidth: 2 },
      label: {
        show: showLabels.value,
        position: 'bottom',
        distance: 4,
        color: p.ink2,
        fontSize: 11,
        formatter: (params: { dataIndex: number }) => describe(events.value[params.dataIndex]!),
      },
      labelLayout: { hideOverlap: true },
      z: 4,
    })
  }

  return {
    backgroundColor: 'transparent',
    animation: false,
    textStyle: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
    grid: { left: 52, right: 52, top: 16, bottom: 72 },
    xAxis: {
      type: 'time',
      min: from,
      max: to,
      axisLabel: { color: p.muted, hideOverlap: true },
      axisLine: { lineStyle: { color: p.axis } },
      axisTick: { show: false },
      splitLine: { show: true, lineStyle: { color: p.grid } },
    },
    yAxis: [
      {
        type: 'value',
        min: 2,
        max: maxMmol,
        interval: 2,
        name: 'mmol/L',
        nameTextStyle: { color: p.ink2, align: 'right' },
        axisLabel: { color: p.muted },
        splitLine: { lineStyle: { color: p.grid } },
      },
      {
        type: 'value',
        min: 0,
        max: basalTop * 4,
        interval: basalTop,
        position: 'right',
        show: shown.basal,
        name: 'Basal U/h',
        nameLocation: 'start',
        nameGap: 8,
        nameTextStyle: { color: p.ink2, align: 'left', verticalAlign: 'top' },
        axisLabel: {
          color: p.muted,
          formatter: (v: number) => (v <= basalTop ? String(v) : ''),
        },
        splitLine: { show: false },
      },
    ],
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'line', lineStyle: { color: p.muted, type: 'solid' } },
      backgroundColor: p.surface,
      borderColor: p.axis,
      textStyle: { color: p.ink },
      formatter: (params: { axisValue: number }[]) => {
        const t = params[0]?.axisValue
        if (t === undefined) return ''
        const lines = [`<b>${fmtDateTime(t)}</b>`]
        const g = glucoseAt(t)
        if (shown.glucose && g != null) lines.push(`Glucose: <b>${g.toFixed(1)}</b> mmol/L`)
        if (shown.bolus) {
          // Hover tolerance ~1% of the visible width (≈ 10 px), at least 5 min, so a
          // marker doesn't have to be hit pixel-exactly.
          const tolerance = Math.max(5 * 60_000, visibleSpan() / 100)
          const nearby = events.value
            .filter((e) => Math.abs(e.t - t) <= tolerance)
            .sort((a, b) => Math.abs(a.t - t) - Math.abs(b.t - t))
            .slice(0, 3)
          for (const e of nearby) {
            const what =
              e.carbs && e.units > 0
                ? `<b>${fmtUnits(e.units)}</b> for <b>${Math.round(e.carbs)} g</b> carbs`
                : e.carbs
                  ? `<b>${Math.round(e.carbs)} g</b> carbs, no insulin`
                  : `<b>${fmtUnits(e.units)}</b> correction`
            lines.push(`Bolus: ${what} at ${fmtTime(e.t)}`)
          }
        }
        const r = basalAt(t)
        if (shown.basal && r != null) lines.push(`Basal: ${r} U/h`)
        if (shown.sets) {
          const tol = Math.max(5 * 60_000, visibleSpan() / 100)
          for (const c of setChanges.data.value?.changes ?? []) {
            if (Math.abs(c.ts - t) <= tol) lines.push(`Infusion set changed at ${fmtTime(c.ts)}`)
          }
        }
        return lines.join('<br>')
      },
    },
    dataZoom: [
      { type: 'inside', filterMode: 'none' },
      {
        type: 'slider',
        filterMode: 'none',
        bottom: 10,
        height: 22,
        borderColor: p.axis,
        textStyle: { color: p.muted },
        labelFormatter: (v: number) => fmtDateTime(v),
      },
    ],
    series,
  }
})

const swatches = computed(() => {
  const p = palette.value
  return { glucose: p.glucose, bolus: p.bolus, basal: p.basal, sets: p.setChange, events: p.critical }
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
    <div class="head">
      <h2>Glucose, insulin and carbs</h2>
      <div class="toggles" role="group" aria-label="Chart layers">
        <label v-for="l in LAYERS" :key="l.key" class="toggle" :class="{ off: !shown[l.key] }">
          <input v-model="shown[l.key]" type="checkbox" />
          <span class="mark" :class="l.key" :style="{ '--c': swatches[l.key] }" />
          {{ l.label }}
        </label>
      </div>
    </div>
    <div :class="{ refreshing: glucose.isPlaceholderData.value }">
      <VChart :option="option" autoresize :style="{ height: `${HEIGHT}px` }" @datazoom="onZoom" />
    </div>
    <p class="muted note">
      Grey band: target 3.9–10.0 mmol/L. Each bolus ▼ sits on the glucose line at the time it was
      entered; bigger marker = more insulin. Carbs and units appear when zoomed to 2 days or less,
      and in the tooltip. Basal (U/h) is the band along the bottom, with its own scale on the
      right. Drag or scroll to zoom.
      <template v-if="glucose.data.value?.bucket_minutes">
        Long window: glucose shown as {{ glucose.data.value.bucket_minutes }}-minute averages.
      </template>
      <template v-if="noInsulin">No insulin data in this window (comes from Glooko imports).</template>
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
  margin-bottom: 4px;
}
.head h2 {
  margin: 0;
}
.toggles {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.85rem;
  padding: 3px 10px;
  border: 1px solid var(--hairline);
  border-radius: 999px;
  cursor: pointer;
  user-select: none;
}
.toggle input {
  position: absolute;
  opacity: 0;
  pointer-events: none;
}
.toggle:has(input:focus-visible) {
  outline: 2px solid var(--ink-2);
  outline-offset: 1px;
}
.toggle.off {
  color: var(--muted);
}
.toggle.off .mark {
  opacity: 0.25;
}
.mark {
  display: inline-block;
  background: var(--c);
}
.mark.glucose {
  width: 14px;
  height: 2px;
}
.mark.bolus {
  width: 0;
  height: 0;
  background: none;
  border-left: 6px solid transparent;
  border-right: 6px solid transparent;
  border-top: 9px solid var(--c);
}
.mark.basal {
  width: 12px;
  height: 10px;
  border-radius: 2px;
  opacity: 0.6;
}
.mark.sets {
  width: 3px;
  height: 12px;
}
.mark.events {
  width: 2px;
  height: 12px;
}
.refreshing {
  opacity: 0.6;
  transition: opacity 0.2s;
}
.note {
  font-size: 0.8rem;
  margin: 4px 0 0;
}
</style>
