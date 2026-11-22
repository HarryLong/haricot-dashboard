<script setup lang="ts">
// Dashboard section "Insulin": daily dose and carbs for the selected window. Glooko's daily
// totals sometimes disagree with the individual boluses and basal segments; such days are
// flagged rather than silently trusted.
import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { api, type InsulinDay } from '../api'
import { VChart } from '../echarts'
import { METRIC_INFO } from '../metricInfo'
import { palette } from '../theme'
import { range, rangeKey } from '../window'
import InfoText from './InfoText.vue'
import InfoTip from './InfoTip.vue'

const insulin = useQuery({
  queryKey: computed(() => ['insulin', ...rangeKey(range.value)]),
  queryFn: () => api.insulin(range.value),
})

const showTable = ref(false)
const days = computed<InsulinDay[]>(() => insulin.data.value?.days ?? [])
const withTotals = computed(() => days.value.filter((d) => d.total_u != null))
const consistent = computed(() => withTotals.value.filter((d) => d.consistent === true))
const flagged = computed(() => days.value.filter((d) => d.consistent === false))

const avg = (values: number[]) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null)

const summary = computed(() => {
  const c = consistent.value
  const tdd = avg(c.map((d) => d.total_u!))
  const basal = avg(c.map((d) => d.basal_u!))
  const bolusDays = days.value.filter((d) => d.bolus_count > 0)
  return {
    days: c.length,
    tdd,
    basal,
    bolus: avg(c.map((d) => d.bolus_u!)),
    basalShare: tdd && basal != null ? (100 * basal) / tdd : null,
    carbs: avg(bolusDays.map((d) => d.carbs_g)),
    boluses: avg(bolusDays.map((d) => d.bolus_count)),
  }
})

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
        const lines = [
          `<b>${dayLabel(day.date)}</b>`,
          `Basal: ${day.basal_u?.toFixed(1)} U`,
          `Bolus: ${day.bolus_u?.toFixed(1)} U`,
          `Total: ${day.total_u?.toFixed(1)} U`,
        ]
        if (day.consistent === false) {
          lines.push(
            `▲ Glooko daily row disagrees with details:`,
            `boluses listed ${day.bolus_from_rows_u.toFixed(1)} U, basal segments ${day.basal_from_segments_u.toFixed(1)} U`,
          )
        }
        return lines.join('<br>')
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
        data: d.map((x) => ({
          value: x.bolus_u,
          label:
            x.consistent === false
              ? { show: true, position: 'top', formatter: '▲', color: p.critical, fontWeight: 'bold' }
              : { show: false },
        })),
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
  <div class="stack">
    <p v-if="insulin.data.value && days.length === 0" class="card muted">
      No insulin data in this window. Insulin and carbs come from Glooko exports.
    </p>

    <template v-else-if="insulin.data.value">
      <div class="tiles">
        <div class="card tile">
          <div class="label">
            Total daily dose
            <InfoTip label="About total daily dose"><InfoText :info="METRIC_INFO['Total daily dose']!" /></InfoTip>
          </div>
          <div class="value">{{ fmt(summary.tdd) }} U</div>
          <div class="muted small">average of {{ summary.days }} days</div>
        </div>
        <div class="card tile">
          <div class="label">
            Basal / bolus
            <InfoTip label="About basal and bolus"><InfoText :info="METRIC_INFO['Basal / bolus']!" /></InfoTip>
          </div>
          <div class="value">{{ fmt(summary.basal) }} / {{ fmt(summary.bolus) }} U</div>
          <div class="muted small">basal {{ fmt(summary.basalShare, 0) }}% of total</div>
        </div>
        <div class="card tile">
          <div class="label">
            Carbs
            <InfoTip label="About carbs"><InfoText :info="METRIC_INFO['Carbs']!" /></InfoTip>
          </div>
          <div class="value">{{ fmt(summary.carbs, 0) }} g/day</div>
          <div class="muted small">entered with boluses</div>
        </div>
        <div class="card tile">
          <div class="label">
            Boluses
            <InfoTip label="About boluses"><InfoText :info="METRIC_INFO['Boluses']!" /></InfoTip>
          </div>
          <div class="value">{{ fmt(summary.boluses) }} /day</div>
        </div>
      </div>

      <div v-if="flagged.length" class="card notice" role="note">
        <strong class="warn">▲ {{ flagged.length }} day{{ flagged.length > 1 ? 's' : '' }} with inconsistent Glooko totals</strong>
        <span class="muted">
          ({{ flagged.map((d) => dayLabel(d.date)).join(', ') }}). The daily row disagrees with the
          listed boluses or basal segments; these days are left out of the averages.
        </span>
      </div>

      <div class="charts" :class="{ refreshing: insulin.isPlaceholderData.value }">
        <section class="card">
          <h2>Insulin per day</h2>
          <VChart :option="totalsOption" autoresize style="height: 260px" />
        </section>
        <section class="card">
          <h2>Carbs per day</h2>
          <VChart :option="carbsOption" autoresize style="height: 260px" />
        </section>
      </div>

      <section class="card">
        <h2>
          Daily values
          <button type="button" class="link" @click="showTable = !showTable">
            {{ showTable ? 'hide' : 'show' }}
          </button>
        </h2>
        <div v-if="showTable" class="table-scroll">
          <table class="data">
            <thead>
              <tr>
                <th>Day</th>
                <th>Basal U</th>
                <th>Bolus U</th>
                <th>Total U</th>
                <th>Boluses listed U</th>
                <th>Basal segments U</th>
                <th>Carbs g</th>
                <th>Boluses</th>
                <th>Check</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="d in [...days].reverse()" :key="d.date">
                <td>{{ dayLabel(d.date) }}</td>
                <td>{{ fmt(d.basal_u) }}</td>
                <td>{{ fmt(d.bolus_u) }}</td>
                <td>{{ fmt(d.total_u) }}</td>
                <td>{{ fmt(d.bolus_from_rows_u) }}</td>
                <td>{{ fmt(d.basal_from_segments_u) }}</td>
                <td>{{ fmt(d.carbs_g, 0) }}</td>
                <td>{{ d.bolus_count }}</td>
                <td>
                  <span v-if="d.consistent === true" class="ok">✓</span>
                  <span v-else-if="d.consistent === false" class="warn">▲ mismatch</span>
                  <span v-else class="muted">no daily total</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>

<style scoped>
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 12px;
}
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
.notice {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  font-size: 0.9rem;
}
.warn {
  color: var(--critical);
  font-weight: 600;
}
.ok {
  color: var(--good);
  font-weight: 600;
}
.refreshing {
  opacity: 0.6;
  transition: opacity 0.2s;
}
</style>
