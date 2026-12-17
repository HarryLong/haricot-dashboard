<script setup lang="ts">
import { computed, ref, watchEffect } from 'vue'
import { useRoute } from 'vue-router'

import InfusionReminder from './components/InfusionReminder.vue'
import SettingsDialog from './components/SettingsDialog.vue'
import { useInfusionStatus } from './infusion'
import { sessionExpired } from './session'
import { isCheeseSite, isFitnessSite, otherSiteUrl, SITE_NAME } from './site'

const reload = () => window.location.reload()
const settings = ref<InstanceType<typeof SettingsDialog>>()

// Reminder banner on diabetes pages that don't already show the infusion card.
const route = useRoute()
// The cheese side has nothing to do with infusion sets: no status query there.
const { state } = isCheeseSite ? { state: computed(() => 'none') } : useInfusionStatus()
const showBanner = computed(
  () =>
    !isFitnessSite &&
    !isCheeseSite &&
    !['/', '/entries'].includes(route.path) &&
    (state.value === 'soon' || state.value === 'overdue'),
)

// Flag the browser tab while a set change is overdue.
watchEffect(() => {
  document.title = state.value === 'overdue' ? `▲ Set change overdue · ${SITE_NAME}` : SITE_NAME
})
</script>

<template>
  <header class="topbar">
    <div class="page topbar-inner">
      <strong class="brand">{{ SITE_NAME }}</strong>
      <nav v-if="isCheeseSite">
        <RouterLink to="/" :class="{ 'router-link-exact-active': route.name === 'calendar' }">
          Calendar
        </RouterLink>
        <RouterLink to="/cheeses">Cheeses</RouterLink>
      </nav>
      <nav v-else-if="isFitnessSite">
        <a :href="otherSiteUrl()">Diabetes dashboard</a>
      </nav>
      <nav v-else>
        <RouterLink to="/">Dashboard</RouterLink>
        <RouterLink to="/entries">Entries</RouterLink>
        <RouterLink to="/data">Data</RouterLink>
      </nav>
      <button type="button" class="gear" aria-label="Settings" title="Settings" @click="settings?.open()">
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
          <path
            fill="currentColor"
            d="M19.4 13a7.6 7.6 0 0 0 0-2l2.1-1.6-2-3.5-2.5 1a7.4 7.4 0 0 0-1.7-1L15 3.3h-4l-.4 2.6a7.4 7.4 0 0 0-1.7 1l-2.5-1-2 3.5L6.6 11a7.6 7.6 0 0 0 0 2l-2.1 1.6 2 3.5 2.5-1a7.4 7.4 0 0 0 1.7 1l.4 2.6h4l.4-2.6a7.4 7.4 0 0 0 1.7-1l2.5 1 2-3.5zM13 15.5a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7z"
            transform="translate(-1 0)"
          />
        </svg>
      </button>
    </div>
  </header>

  <div v-if="sessionExpired" class="page">
    <div class="card session" role="alert">
      Your login session has expired.
      <button type="button" class="link" @click="reload">Reload to log in again</button>
    </div>
  </div>

  <div v-if="showBanner" class="page banner">
    <InfusionReminder variant="banner" />
  </div>

  <main class="page">
    <section v-if="isFitnessSite" class="card coming">
      <h2>Fitness dashboard</h2>
      <p>
        Coming soon: your Strava activities with glucose, insulin and notes overlaid, year-to-date
        totals and comparisons with last year.
      </p>
      <p><a :href="otherSiteUrl()">Go to the diabetes dashboard</a></p>
    </section>
    <RouterView v-else />
  </main>

  <SettingsDialog ref="settings" />
</template>

<style scoped>
.topbar {
  border-bottom: 1px solid var(--hairline);
  background: var(--surface);
  margin-bottom: 16px;
}
.topbar-inner {
  display: flex;
  align-items: center;
  gap: 24px;
  padding-top: 10px;
  padding-bottom: 10px;
}
.brand {
  font-size: 1.05rem;
}
nav {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
}
nav a {
  color: var(--ink-2);
  text-decoration: none;
  padding: 4px 0;
  border-bottom: 2px solid transparent;
}
nav a.router-link-exact-active {
  color: var(--ink);
  border-bottom-color: currentColor;
}
.gear {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
}
.gear:hover {
  border-color: var(--hairline);
  color: var(--ink);
}
.gear:focus-visible {
  outline: 2px solid var(--ink-2);
  outline-offset: 2px;
}
.coming p {
  margin: 0 0 10px;
}
.coming a {
  color: var(--ink);
}
.session {
  margin-bottom: 16px;
  display: flex;
  gap: 12px;
  align-items: center;
}
.banner {
  margin-bottom: 16px;
}
</style>
