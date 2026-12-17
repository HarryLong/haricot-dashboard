<script setup lang="ts">
// Fitness side start page. Milestone 6: the Strava connection; the dashboard (activities,
// year-to-date totals, records, glucose overlay) comes with milestone 7.
import StravaCard from '../components/StravaCard.vue'
import { otherSiteUrl } from '../site'
</script>

<template>
  <div class="stack">
    <StravaCard />
    <section class="card">
      <h2>Fitness dashboard</h2>
      <p class="muted">
        Coming next: your activities with glucose, insulin and notes overlaid, year-to-date totals, comparisons with
        last year and personal records.
      </p>
      <p><a :href="otherSiteUrl()">Go to the diabetes dashboard</a></p>
    </section>
  </div>
</template>
