<script setup lang="ts">
// Strava connection: connect, webhook for new activities, history import progress.
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useStravaActions, useStravaStatus } from '../strava'

const status = useStravaStatus()
const { backfill, webhook, disconnect } = useStravaActions()
const s = computed(() => status.data.value)

// Outcome of the OAuth round trip (?strava=… on the way back from Strava).
const route = useRoute()
const router = useRouter()
const OUTCOMES: Record<string, { ok: boolean; text: string }> = {
  connected: { ok: true, text: 'Strava connected. Your history is being imported.' },
  denied: { ok: false, text: 'Strava was not connected: access was declined.' },
  scope: {
    ok: false,
    text: 'Strava was not connected: please keep "View data about your private activities" ticked.',
  },
  failed: { ok: false, text: 'Strava was not connected: the token exchange failed. Try again.' },
}
const outcome = computed(() => OUTCOMES[String(route.query.strava ?? '')])
const dismiss = () => router.replace({ query: {} })

const confirmDisconnect = ref(false)
function onDisconnect() {
  if (!confirmDisconnect.value) {
    confirmDisconnect.value = true
    return
  }
  confirmDisconnect.value = false
  disconnect.mutate()
}

const date = (v: number | string | null | undefined) =>
  v == null ? '–' : new Date(v).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
const dateTime = (v: number | null | undefined) =>
  v == null
    ? '–'
    : new Date(v).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const time = (v: number) => new Date(v).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
const n = (v: number) => v.toLocaleString()

const importing = computed(() => {
  const st = s.value
  if (!st?.backfill) return false
  return st.backfill.finished_at == null || st.queue.waiting > 0
})
const progressPct = computed(() => {
  const a = s.value?.activities
  return a && a.total ? Math.round((100 * a.detailed) / a.total) : 0
})
const actionError = computed(
  () => backfill.error.value?.message ?? webhook.error.value?.message ?? disconnect.error.value?.message,
)
</script>

<template>
  <section class="card strava">
    <h2>Strava</h2>

    <div v-if="outcome" class="result" :class="outcome.ok ? 'ok' : 'error'" role="status">
      <strong>{{ outcome.ok ? '✓' : '▲' }}</strong> {{ outcome.text }}
      <button type="button" class="link" @click="dismiss">Dismiss</button>
    </div>

    <p v-if="status.isPending.value" class="muted">Loading…</p>
    <p v-else-if="status.isError.value" class="result error">▲ {{ status.error.value?.message }}</p>

    <template v-else-if="s && !s.configured">
      <p class="muted">
        Strava isn't set up on this server yet: <code>STRAVA_CLIENT_ID</code>, <code>STRAVA_CLIENT_SECRET</code>
        and <code>APP_ENCRYPTION_KEY</code> must be in <code>.env</code>.
      </p>
    </template>

    <template v-else-if="s && !s.connected">
      <p class="muted">
        Connect your Strava account to import your activities. The dashboard only reads them; your data stays on
        this server and is shown only to you.
      </p>
      <a class="connect" href="/strava/connect">Connect with Strava</a>
      <p v-if="s.activities.total" class="muted small">
        {{ n(s.activities.total) }} activities from an earlier connection are still stored.
      </p>
    </template>

    <template v-else-if="s">
      <dl>
        <dt>Account</dt>
        <dd>
          {{ s.athlete_name ?? 'Connected' }}
          <span class="muted">· since {{ date(s.connected_at) }}</span>
        </dd>

        <dt>New activities</dt>
        <dd>
          <template v-if="s.webhook.active">
            <span class="good">✓</span> arrive automatically
            <span class="muted">(Strava webhook since {{ date(s.webhook.since) }})</span>
          </template>
          <template v-else-if="s.webhook.possible">
            <span class="bad">▲</span> Strava doesn't notify us yet.
            <button type="button" class="secondary" :disabled="webhook.isPending.value" @click="webhook.mutate()">
              {{ webhook.isPending.value ? 'Setting up…' : 'Set up' }}
            </button>
          </template>
          <span v-else class="muted">
            Only on the public site; here, use "Import history" to pick up new activities.
          </span>
        </dd>

        <dt>Activities</dt>
        <dd>
          {{ n(s.activities.total) }}
          <span v-if="s.activities.total" class="muted">
            · {{ date(s.activities.first) }} – {{ date(s.activities.last) }} · last sync
            {{ dateTime(s.activities.last_sync) }}
          </span>
        </dd>

        <dt>History import</dt>
        <dd>
          <template v-if="!s.backfill"><span class="muted">Not started.</span></template>
          <template v-else-if="importing">
            <template v-if="s.backfill.finished_at == null">
              Listing your activities… {{ n(s.backfill.counts?.listed ?? 0) }} so far
            </template>
            <template v-else>
              Fetching details: {{ n(s.activities.detailed) }} of {{ n(s.activities.total) }}
            </template>
            <div
              class="bar"
              role="progressbar"
              :aria-valuenow="progressPct"
              aria-valuemin="0"
              aria-valuemax="100"
              aria-label="Activities fetched in full"
            >
              <span :style="{ width: `${progressPct}%` }" />
            </div>
            <p class="muted small">
              Strava's limits allow about 400 activities a day, so a long history takes a few days. It carries on by itself;
              new activities always go first.
            </p>
          </template>
          <template v-else>
            <span class="good">✓</span> Done {{ date(s.backfill.finished_at) }}
            <span class="muted">({{ n(s.backfill.counts?.listed ?? 0) }} activities listed)</span>
          </template>
          <p v-if="s.paused_until" class="muted small">
            ⏸ Waiting for Strava's rate limit until {{ time(s.paused_until) }}.
          </p>
          <p v-if="s.queue.failed" class="bad small">
            ▲ {{ s.queue.failed }} {{ s.queue.failed === 1 ? 'activity' : 'activities' }} could not be fetched (see the
            worker log).
          </p>
        </dd>
      </dl>

      <div class="actions">
        <button
          type="button"
          class="secondary"
          :disabled="importing || backfill.isPending.value"
          @click="backfill.mutate()"
        >
          Import history again
        </button>
        <button type="button" class="secondary danger" :disabled="disconnect.isPending.value" @click="onDisconnect">
          {{ confirmDisconnect ? 'Click again to disconnect' : 'Disconnect' }}
        </button>
        <span v-if="confirmDisconnect" class="muted small">Stored activities stay.</span>
      </div>
      <p v-if="actionError" class="result error" role="alert">▲ {{ actionError }}</p>
    </template>
  </section>
</template>

<style scoped>
dl {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 8px 18px;
  margin: 0;
  font-size: 0.9rem;
}
dt {
  color: var(--ink-2);
  font-weight: 600;
}
dd {
  margin: 0;
}
@media (max-width: 560px) {
  dl {
    grid-template-columns: 1fr;
    gap: 2px;
  }
  dd {
    margin-bottom: 8px;
  }
}
.connect {
  display: inline-block;
  background: #fc5200; /* Strava's brand orange, as their "Connect with Strava" button */
  color: #fff;
  font-weight: 700;
  text-decoration: none;
  border-radius: 6px;
  padding: 9px 18px;
}
.connect:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
}
.good {
  color: var(--good);
}
.bad {
  color: var(--critical);
}
.small {
  font-size: 0.85rem;
}
.bar {
  height: 6px;
  max-width: 320px;
  margin: 6px 0 4px;
  border-radius: 3px;
  background: var(--hairline);
  overflow: hidden;
}
.bar span {
  display: block;
  height: 100%;
  border-radius: 3px;
  background: var(--ink-2);
}
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-top: 14px;
}
button.secondary {
  font: inherit;
  font-size: 0.875rem;
  border-radius: 8px;
  padding: 4px 12px;
  cursor: pointer;
  background: transparent;
  color: var(--ink);
  border: 1px solid var(--hairline);
}
button.danger {
  color: var(--critical);
}
button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.result {
  margin: 0 0 12px;
  padding: 10px 12px;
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
code {
  font-size: 0.85em;
}
</style>
