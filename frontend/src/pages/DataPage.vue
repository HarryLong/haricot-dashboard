<script setup lang="ts">
// Data: Glooko import (drag & drop or pick a zip), import history, what data is stored up to
// when (with recent gaps in the glucose record), and the backup download.
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, ref } from 'vue'

import { api, BACKUP_DOWNLOAD_URL, type ImportRun, type Span } from '../api'
import { fmtDuration } from '../infusion'
import { fmtAge, fmtDateTime } from '../units'

const client = useQueryClient()
const runs = useQuery({ queryKey: ['import-runs'], queryFn: api.importRuns })
const summary = useQuery({ queryKey: ['data-summary'], queryFn: api.dataSummary, refetchInterval: 60_000 })

// --- upload ----------------------------------------------------------------------------------

const file = ref<File | null>(null)
const dragging = ref(false)
const input = ref<HTMLInputElement>()

const upload = useMutation({
  mutationFn: (f: File) => api.uploadGlooko(f),
  onSuccess: () => client.invalidateQueries(), // every chart and statistic may have changed
  onError: () => client.invalidateQueries({ queryKey: ['import-runs'] }),
})

function choose(f: File | undefined | null) {
  if (!f) return
  upload.reset()
  file.value = f
}
function onDrop(e: DragEvent) {
  dragging.value = false
  choose(e.dataTransfer?.files?.[0])
}
function start() {
  if (file.value) upload.mutate(file.value)
}
const notZip = computed(() => !!file.value && !file.value.name.toLowerCase().endsWith('.zip'))

// --- formatting ------------------------------------------------------------------------------

const n = (v: number | undefined) => (v ?? 0).toLocaleString()

/** One-line result of an import run. */
function describe(run: ImportRun): string {
  if (run.error) return run.error
  const c = run.counts ?? {}
  if (!c.glucose) return '–'
  return [
    `${n(c.glucose.new)} new readings` + (c.glucose.skipped_near_gdh ? ` (${n(c.glucose.skipped_near_gdh)} already from GDH)` : ''),
    `${n(c.bolus?.new)} new boluses`,
    `${n(c.basal?.new)} new basal segments`,
    `${n(c.daily_totals?.new)} new daily totals`,
  ].join(' · ')
}

const resultRows = computed(() => {
  const c = upload.data.value?.counts
  if (!c) return []
  const row = (label: string, x?: { rows?: number; new?: number; updated?: number; skipped_near_gdh?: number }) => ({
    label,
    rows: x?.rows ?? 0,
    new: x?.new ?? 0,
    updated: x?.updated ?? 0,
    skipped: x?.skipped_near_gdh,
  })
  return [
    row('Glucose readings', c.glucose),
    row('Boluses (with carbs)', c.bolus),
    row('Basal segments', c.basal),
    row('Daily totals', c.daily_totals),
    row('Pump alarms', c.pump_events),
  ]
})

const dateFmt = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const fmtDate = (ms: number | null) => (ms == null ? '–' : dateFmt.format(ms))
const fmtLocalDate = (iso: string | null) => (iso ? dateFmt.format(new Date(`${iso}T12:00:00`)) : '–')
const spanText = (s: Span | undefined) =>
  !s || !s.count ? 'none' : `${fmtDate(s.first)} – ${fmtDate(s.last)}`

// --- backup ----------------------------------------------------------------------------------

/** Remind to download (and put in Proton Drive) once the last download is this old. */
const DOWNLOAD_REMIND_DAYS = 30

const backups = useQuery({ queryKey: ['backups'], queryFn: api.backups, refetchInterval: 300_000 })
const backupStale = computed(() => {
  const b = backups.data.value
  return !!b && (b.latest == null || b.latest.age_s > b.stale_after_s)
})
const downloadDays = computed(() => {
  const d = backups.data.value?.last_download
  return d ? Math.floor(d.age_s / 86_400) : null
})
const downloadDue = computed(
  () => !!backups.data.value?.latest && (downloadDays.value == null || downloadDays.value >= DOWNLOAD_REMIND_DAYS),
)
const fmtSize = (bytes: number) =>
  bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`
function onDownload() {
  // The browser handles the download; refresh "last downloaded" once the request has gone out.
  setTimeout(() => client.invalidateQueries({ queryKey: ['backups'] }), 1500)
}

/** How many days of insulin data are missing since the last Glooko data (to prompt an export). */
const glookoBehindDays = computed(() => {
  const last = summary.data.value?.boluses.last
  return last ? Math.floor((Date.now() - last) / 86_400_000) : null
})
</script>

<template>
  <div class="stack">
    <section class="card">
      <h2>Import a Glooko export</h2>
      <p class="muted hint">
        In Glooko, export your data (it downloads a <strong>.zip</strong>), then drop that file here.
        Importing the same period again is safe: existing entries are updated, never duplicated, and
        readings that GDH already delivered are kept from GDH.
      </p>

      <div
        class="drop"
        :class="{ dragging }"
        @dragover.prevent="dragging = true"
        @dragleave.prevent="dragging = false"
        @drop.prevent="onDrop"
      >
        <template v-if="file">
          <strong>{{ file.name }}</strong>
          <span class="muted">{{ (file.size / 1024 / 1024).toFixed(1) }} MB</span>
        </template>
        <span v-else class="muted">Drop the Glooko .zip here, or</span>
        <button type="button" class="secondary" @click="input?.click()">
          {{ file ? 'Choose another file' : 'Choose file…' }}
        </button>
        <input
          ref="input"
          type="file"
          accept=".zip,application/zip"
          class="sr-only"
          aria-label="Glooko export zip"
          @change="choose(($event.target as HTMLInputElement).files?.[0])"
        />
      </div>
      <p v-if="notZip" class="warn small">That doesn't look like a .zip file; the import will probably fail.</p>

      <div class="actions">
        <button type="button" class="primary" :disabled="!file || upload.isPending.value" @click="start">
          {{ upload.isPending.value ? 'Importing…' : 'Import' }}
        </button>
        <span v-if="upload.isPending.value" class="muted small">This takes a few seconds for 90 days of data.</span>
      </div>

      <div v-if="upload.isError.value" class="result error" role="alert">
        <strong>▲ Import failed.</strong> {{ upload.error.value?.message }} Nothing was changed.
      </div>
      <div v-else-if="upload.data.value" class="result ok" role="status">
        <strong>✓ Imported {{ upload.data.value.counts?.file ?? '' }}</strong>
        <table class="data">
          <thead>
            <tr>
              <th>Data</th>
              <th>In file</th>
              <th>New</th>
              <th>Updated</th>
              <th>Skipped (GDH had it)</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in resultRows" :key="r.label">
              <td>{{ r.label }}</td>
              <td>{{ n(r.rows) }}</td>
              <td>{{ n(r.new) }}</td>
              <td>{{ n(r.updated) }}</td>
              <td>{{ r.skipped == null ? '' : n(r.skipped) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="card">
      <h2>Data status</h2>
      <template v-if="summary.data.value">
        <table class="data status">
          <thead>
            <tr>
              <th>Source</th>
              <th>Entries</th>
              <th>Covers</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>
                Glucose, live (GDH)
                <div class="muted small">
                  last reading
                  {{ summary.data.value.last_reading_age_s == null ? '–' : fmtAge(summary.data.value.last_reading_age_s) }}
                </div>
              </td>
              <td>{{ n(summary.data.value.glucose_gdh.count) }}</td>
              <td>{{ spanText(summary.data.value.glucose_gdh) }}</td>
            </tr>
            <tr>
              <td>Glucose history (Glooko)</td>
              <td>{{ n(summary.data.value.glucose_glooko.count) }}</td>
              <td>{{ spanText(summary.data.value.glucose_glooko) }}</td>
            </tr>
            <tr>
              <td>Boluses and carbs (Glooko)</td>
              <td>{{ n(summary.data.value.boluses.count) }}</td>
              <td>{{ spanText(summary.data.value.boluses) }}</td>
            </tr>
            <tr>
              <td>Basal (Glooko)</td>
              <td>{{ n(summary.data.value.basal.count) }}</td>
              <td>{{ spanText(summary.data.value.basal) }}</td>
            </tr>
            <tr>
              <td>Daily insulin totals (Glooko)</td>
              <td>{{ n(summary.data.value.daily_totals.count) }}</td>
              <td>
                {{ fmtLocalDate(summary.data.value.daily_totals.first) }} –
                {{ fmtLocalDate(summary.data.value.daily_totals.last) }}
              </td>
            </tr>
            <tr>
              <td>Pump alarms (Glooko)</td>
              <td>{{ n(summary.data.value.pump_events.count) }}</td>
              <td>{{ spanText(summary.data.value.pump_events) }}</td>
            </tr>
          </tbody>
        </table>
        <p v-if="glookoBehindDays != null && glookoBehindDays >= 2" class="small behind">
          ● Insulin and carbs end {{ glookoBehindDays }} days ago: import a new Glooko export to fill
          them in (glucose keeps arriving live from GDH).
        </p>

        <h3>Gaps in glucose, last 7 days <span class="muted">(over 30 min)</span></h3>
        <ul v-if="summary.data.value.gaps_7d.length" class="gaps">
          <li v-for="g in summary.data.value.gaps_7d" :key="g.from">
            <span :class="{ warn: g.to == null }">
              {{ fmtDateTime(g.from) }} – {{ g.to == null ? 'now' : fmtDateTime(g.to) }}
            </span>
            <span class="muted">{{ fmtDuration(g.minutes * 60) }}{{ g.to == null ? ', ongoing' : '' }}</span>
          </li>
        </ul>
        <p v-else class="muted small">None.</p>
      </template>
      <p v-else class="muted">Loading…</p>
    </section>

    <section class="card">
      <h2>Backup</h2>
      <template v-if="backups.data.value">
        <p class="muted hint">
          The database is backed up every night at 03:30; the last {{ backups.data.value.daily_keep }} days
          and one backup per month for {{ backups.data.value.monthly_keep }} months stay on the server.
          For a copy elsewhere, download the latest backup now and then and put it in Proton Drive.
        </p>
        <p v-if="backups.data.value.latest" class="small">
          Latest backup: <strong>{{ fmtDateTime(backups.data.value.latest.ts) }}</strong>
          <span class="muted">
            · {{ fmtSize(backups.data.value.latest.bytes) }} · {{ backups.data.value.daily_count }} daily,
            {{ backups.data.value.monthly_count }} monthly kept</span>
        </p>
        <p v-if="backupStale" class="warn small" role="alert">
          ▲
          {{
            backups.data.value.latest
              ? `The newest backup is from ${fmtAge(backups.data.value.latest.age_s)}: the nightly backup is not running.`
              : 'No backup yet: the nightly backup has not run.'
          }}
          Check the worker log.
        </p>
        <div class="actions">
          <a
            v-if="backups.data.value.latest"
            class="button primary"
            :href="BACKUP_DOWNLOAD_URL"
            :download="backups.data.value.latest.file"
            @click="onDownload"
            >Download latest backup</a
          >
          <span v-if="backups.data.value.last_download" class="muted small">
            Last downloaded {{ fmtAge(backups.data.value.last_download.age_s) }}
          </span>
        </div>
        <p v-if="downloadDue" class="small behind">
          ●
          {{
            downloadDays == null
              ? 'No backup has been downloaded yet'
              : `The last download was ${downloadDays} days ago`
          }}: download the latest backup and put it in Proton Drive.
        </p>
      </template>
      <p v-else class="muted">Loading…</p>
    </section>

    <section class="card">
      <h2>Import history</h2>
      <div v-if="runs.data.value?.length" class="table-scroll">
        <table class="data history">
          <thead>
            <tr>
              <th>When</th>
              <th>File</th>
              <th>Result</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in runs.data.value" :key="r.id">
              <td>{{ fmtDateTime(r.started_at) }}</td>
              <td>{{ r.counts?.file ?? '(command line)' }}</td>
              <td :class="{ warn: r.error }">{{ r.error ? '▲ ' : '' }}{{ describe(r) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="muted">No imports yet.</p>
    </section>
  </div>
</template>

<style scoped>
.hint {
  font-size: 0.875rem;
  margin: 0 0 12px;
}
.drop {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 10px 14px;
  padding: 28px 16px;
  border: 2px dashed var(--hairline);
  border-radius: 12px;
  text-align: center;
}
.drop.dragging {
  border-color: var(--ink-2);
  background: var(--page);
}
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-top: 12px;
}
button,
a.button {
  font: inherit;
  font-size: 0.875rem;
  border-radius: 8px;
  padding: 6px 14px;
  cursor: pointer;
}
a.button {
  display: inline-block;
  text-decoration: none;
}
button.primary,
a.button.primary {
  background: var(--ink);
  color: var(--surface);
  border: 1px solid var(--ink);
  font-weight: 600;
}
button.secondary {
  background: transparent;
  color: var(--ink);
  border: 1px solid var(--hairline);
}
button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
button:focus-visible,
a.button:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
}
.result {
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid var(--hairline);
}
.result.ok strong {
  color: var(--good);
}
.result.error {
  border-color: var(--critical);
  color: var(--critical);
}
.result table {
  margin-top: 8px;
}
.small {
  font-size: 0.85rem;
}
.warn {
  color: var(--critical);
  font-weight: 600;
}
.behind {
  margin: 10px 0 0;
  color: var(--ink);
}
h3 {
  margin: 18px 0 6px;
  font-size: 0.9rem;
  font-weight: 600;
}
.gaps {
  margin: 0;
  padding-left: 18px;
  font-size: 0.875rem;
}
.gaps li {
  display: flex;
  flex-wrap: wrap;
  gap: 0 10px;
}
table.status td:nth-child(1),
table.status th:nth-child(1),
table.history td:nth-child(3),
table.history th:nth-child(3),
table.history td:nth-child(2),
table.history th:nth-child(2) {
  text-align: left;
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
}
</style>
