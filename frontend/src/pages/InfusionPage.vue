<script setup lang="ts">
// Infusion set changes: statistics for the window, days worn per set, history with delete,
// and a form for changes that weren't recorded at the time.
import { useQuery } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { api } from '../api'
import InfoText from '../components/InfoText.vue'
import InfoTip from '../components/InfoTip.vue'
import InfusionReminder from '../components/InfusionReminder.vue'
import WindowSelector from '../components/WindowSelector.vue'
import { VChart } from '../echarts'
import { fmtDays, useRecordChange } from '../infusion'
import { METRIC_INFO } from '../metricInfo'
import { palette } from '../theme'
import { fmtDateTime } from '../units'
import { range, rangeKey } from '../window'

const history = useQuery({
  queryKey: computed(() => ['infusion-history', ...rangeKey(range.value)]),
  queryFn: () => api.infusionHistory(range.value),
})
const { record, remove } = useRecordChange()

const data = computed(() => history.data.value)
const stats = computed(() => data.value?.stats)
const withInterval = computed(() => (data.value?.changes ?? []).filter((c) => c.interval_days != null))

const tiles = computed(() => {
  const s = stats.value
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
      ok: s.late === 0,
    },
  ]
})

const option = computed(() => {
  const p = palette.value
  const rows = withInterval.value
  const days = data.value?.interval_days ?? 3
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
        const late = r.interval_days! * 86_400_000 > days * 86_400_000 + 3_600_000
        return [
          `<b>Changed ${fmtDateTime(r.ts)}</b>`,
          `Previous set worn ${r.interval_days!.toFixed(1)} days${late ? ' ▲ late' : ''}`,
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
        data: rows.map((r) => {
          const late = r.interval_days! > days + 1 / 24
          return {
            value: Math.round(r.interval_days! * 10) / 10,
            label: late
              ? { show: true, position: 'top', formatter: '▲', color: p.critical, fontWeight: 'bold' }
              : { show: false },
          }
        }),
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

// Backdated entry
const pad = (n: number) => String(n).padStart(2, '0')
const toLocalInput = (d: Date) =>
  `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
const when = ref(toLocalInput(new Date()))
const note = ref('')
const maxWhen = computed(() => toLocalInput(new Date()))

function addPast() {
  if (!when.value) return
  record.mutate(
    { ts: new Date(when.value).toISOString(), note: note.value || undefined },
    { onSuccess: () => (note.value = '') },
  )
}
</script>

<template>
  <div class="stack">
    <InfusionReminder variant="card" />
    <WindowSelector />

    <div class="tiles">
      <div v-for="t in tiles" :key="t.label" class="card tile">
        <div class="label">
          {{ t.label }}
          <InfoTip v-if="METRIC_INFO[t.label]" :label="`About ${t.label}`">
            <InfoText :info="METRIC_INFO[t.label]!" />
          </InfoTip>
        </div>
        <div class="value">{{ t.value }}</div>
        <div class="muted small">
          {{ t.detail }}
          <template v-if="t.ok === true"> · <span class="ok">✓ none late</span></template>
          <template v-else-if="t.ok === false"> · <span class="warn">▲ some late</span></template>
        </div>
      </div>
    </div>

    <section class="card">
      <h2>Days each set was worn</h2>
      <VChart v-if="withInterval.length" :option="option" autoresize style="height: 260px" />
      <p v-else class="muted">
        Needs at least two recorded changes in this window. Record changes with the button above,
        or add past ones below.
      </p>
    </section>

    <section class="card">
      <h2>Add a change you didn't record at the time</h2>
      <form class="add" @submit.prevent="addPast">
        <label>
          Changed at
          <input v-model="when" type="datetime-local" :max="maxWhen" required />
        </label>
        <label class="grow">
          Note (optional)
          <input v-model="note" type="text" maxlength="200" placeholder="e.g. site: left abdomen" />
        </label>
        <button type="submit" :disabled="record.isPending.value">Add</button>
      </form>
      <p v-if="record.isError.value" class="warn small">Could not save: {{ record.error.value?.message }}</p>
    </section>

    <section class="card">
      <h2>History</h2>
      <div v-if="data?.changes.length" class="table-scroll">
        <table class="data">
          <thead>
            <tr>
              <th>Changed</th>
              <th>Previous set worn</th>
              <th>Note</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="c in [...data.changes].reverse()" :key="c.id">
              <td>{{ fmtDateTime(c.ts) }}</td>
              <td>
                {{ fmtDays(c.interval_days) }}
                <span v-if="c.interval_days != null && c.interval_days > data.interval_days + 1 / 24" class="warn">
                  ▲ late
                </span>
              </td>
              <td class="note">{{ c.note ?? '' }}</td>
              <td>
                <button
                  type="button"
                  class="link"
                  :aria-label="`Delete change of ${fmtDateTime(c.ts)}`"
                  :disabled="remove.isPending.value"
                  @click="remove.mutate(c.id)"
                >
                  Delete
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="muted">No changes recorded in this window.</p>
    </section>
  </div>
</template>

<style scoped>
.tiles {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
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
.ok {
  color: var(--good);
  font-weight: 600;
}
.warn {
  color: var(--critical);
  font-weight: 600;
}
.add {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
}
.add label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 0.85rem;
  color: var(--ink-2);
}
.add .grow {
  flex: 1 1 220px;
}
.add input {
  font: inherit;
  color: var(--ink);
  background: var(--page);
  border: 1px solid var(--hairline);
  border-radius: 6px;
  padding: 5px 8px;
}
.add button {
  font: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  border-radius: 8px;
  padding: 6px 14px;
  background: var(--ink);
  color: var(--surface);
  border: 1px solid var(--ink);
  cursor: pointer;
}
.add input:focus-visible,
.add button:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
}
td.note {
  text-align: left;
  color: var(--ink-2);
}
</style>
