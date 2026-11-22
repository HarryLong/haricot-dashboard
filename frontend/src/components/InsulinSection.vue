<script setup lang="ts">
// "Insulin" section: insulin and carbs per day for the selected window (two charts + daily
// table), collapsible. The averages are tiles in the statistics grid.
import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { api, type InsulinDay } from '../api'
import { useCollapsed } from '../collapse'
import { VChart } from '../echarts'
import { palette } from '../theme'
import { range, rangeKey } from '../window'
import SectionToggle from './SectionToggle.vue'

const collapsed = useCollapsed('insulin')
const insulin = useQuery({
  queryKey: computed(() => ['insulin', ...rangeKey(range.value)]),
  queryFn: () => api.insulin(range.value),
})

const showTable = ref(false)
const days = computed<InsulinDay[]>(() => insulin.data.value?.days ?? [])
const withTotals = computed(() => days.value.filter((d) => d.total_u != null))

const dayLabel = (iso: string) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })

const totalsOption = computed(() => {
  const p = palette.value
  const d = withTotals.value
  const axisCommon = {
    axisLabel: { color: p.muted, hideOverlap: true },
    axisLine: { lineStyle: { color: p.axis } },
    axisTick: { show: false },
  }
  return {
    backgroundColor: 'transparent',
    animation: false,
    textStyle: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
    grid: { left: 48, right: 16, top: 36, bottom: 28 },
    legend: { top: 0, right: 0, textStyle: { color: p.ink2 }, itemWidth: 12, itemHeight: 12 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: p.surface,
      borderColor: p.axis,
      textStyle: { color: p.ink },
      formatter: (params: { dataIndex: number }[]) => {
        const day = d[params[0]?.dataIndex ?? -1]
        if (!day) return ''
        return [
          `<b>${dayLabel(day.date)}</b>`,
          `Basal: ${day.basal_u?.toFixed(1)} U`,
          `Bolus: ${day.bolus_u?.toFixed(1)} U`,
          `Total: ${day.total_u?.toFixed(1)} U`,
        ].join('<br>')
      },
    },
    xAxis: { type: 'category', data: d.map((x) => dayLabel(x.date)), ...axisCommon },
    yAxis: {
      type: 'value',
      name: 'U/day',
      nameTextStyle: { color: p.ink2 },
      axisLabel: { color: p.muted },
      splitLine: { lineStyle: { color: p.grid } },
    },
    series: [
      {
        name: 'Basal',
        type: 'bar',
        stack: 'tdd',
        data: d.map((x) => x.basal_u),
        itemStyle: { color: p.basal, borderColor: p.surface, borderWidth: 1 },
        barMaxWidth: 18,
      },
      {
        name: 'Bolus',
        type: 'bar',
        stack: 'tdd',
        data: d.map((x) => x.bolus_u),
        itemStyle: { color: p.bolus, borderRadius: [4, 4, 0, 0], borderColor: p.surface, borderWidth: 1 },
        barMaxWidth: 18,
      },
    ],
  }
})

const carbsOption = computed(() => {
  const p = palette.value
  const d = days.value.filter((x) => x.bolus_count > 0 || x.carbs_g > 0)
  return {
    backgroundColor: 'transparent',
    animation: false,
    textStyle: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
    grid: { left: 48, right: 16, top: 16, bottom: 28 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: p.surface,
      borderColor: p.axis,
      textStyle: { color: p.ink },
      valueFormatter: (v: unknown) => `${v} g`,
    },
    xAxis: {
      type: 'category',
      data: d.map((x) => dayLabel(x.date)),
      axisLabel: { color: p.muted, hideOverlap: true },
      axisLine: { lineStyle: { color: p.axis } },
      axisTick: { show: false },
    },
    yAxis: {
      type: 'value',
      name: 'g/day',
      nameTextStyle: { color: p.ink2 },
      axisLabel: { color: p.muted },
      splitLine: { lineStyle: { color: p.grid } },
    },
    series: [
      {
        name: 'Carbs',
        type: 'bar',
        data: d.map((x) => x.carbs_g),
        itemStyle: { color: p.carbs, borderRadius: [4, 4, 0, 0] },
        barMaxWidth: 18,
      },
    ],
  }
})

const fmt = (v: number | null | undefined, digits = 1) => (v == null ? '–' : v.toFixed(digits))
</script>

<template>
  <section class="card">
    <h2><SectionToggle id="insulin" title="Insulin" /></h2>

    <template v-if="collapsed" />
    <p v-else-if="insulin.data.value && days.length === 0" id="insulin-body" class="muted">
      No insulin data in this window. Insulin and carbs come from Glooko exports.
    </p>
    <div v-else-if="insulin.data.value" id="insulin-body">
      <div class="charts" :class="{ refreshing: insulin.isPlaceholderData.value }">
        <div>
          <h3>Insulin per day</h3>
          <VChart :option="totalsOption" autoresize style="height: 260px" />
        </div>
        <div>
          <h3>Carbs per day</h3>
          <VChart :option="carbsOption" autoresize style="height: 260px" />
        </div>
      </div>

      <h3 class="table-head">
        Daily values
        <button type="button" class="link" @click="showTable = !showTable">
          {{ showTable ? 'hide' : 'show' }}
        </button>
      </h3>
      <div v-if="showTable" class="table-scroll">
        <table class="data">
          <thead>
            <tr>
              <th>Day</th>
              <th>Basal U</th>
              <th>Bolus U</th>
              <th>Total U</th>
              <th>Carbs g</th>
              <th>Boluses</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="d in [...days].reverse()" :key="d.date">
              <td>{{ dayLabel(d.date) }}</td>
              <td>{{ fmt(d.basal_u) }}</td>
              <td>{{ fmt(d.bolus_u) }}</td>
              <td>{{ fmt(d.total_u) }}</td>
              <td>{{ fmt(d.carbs_g, 0) }}</td>
              <td>{{ d.bolus_count }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
    <p v-else id="insulin-body" class="muted">Loading…</p>
  </section>
</template>

<style scoped>
.charts {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 16px;
}
@media (max-width: 900px) {
  .charts {
    grid-template-columns: 1fr;
  }
}
h3 {
  margin: 4px 0 6px;
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--ink-2);
}
.table-head {
  margin-top: 16px;
}
.refreshing {
  opacity: 0.6;
  transition: opacity 0.2s;
}
</style>
