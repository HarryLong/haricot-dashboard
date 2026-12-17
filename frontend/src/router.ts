import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import CalendarPage from './pages/CalendarPage.vue'
import CheesesPage from './pages/CheesesPage.vue'
import DataPage from './pages/DataPage.vue'
import EntriesPage from './pages/EntriesPage.vue'
import FitnessHomePage from './pages/FitnessHomePage.vue'
import OverviewPage from './pages/OverviewPage.vue'
import { isCheeseSite, isFitnessSite } from './site'

const diabetesRoutes: RouteRecordRaw[] = [
  { path: '/', component: OverviewPage, meta: { title: 'Dashboard' } },
  { path: '/entries', component: EntriesPage, meta: { title: 'Entries' } },
  { path: '/data', component: DataPage, meta: { title: 'Data' } },
  // Older paths
  { path: '/insulin', redirect: '/' },
  { path: '/infusion-sets', redirect: '/entries' },
]

const cheeseRoutes: RouteRecordRaw[] = [
  // `/` picks the season to show; `/2025` shows that year's calendar.
  { path: '/:year(\\d{4})?', name: 'calendar', component: CalendarPage, meta: { title: 'Calendar' } },
  { path: '/cheeses', component: CheesesPage, meta: { title: 'Cheeses' } },
  { path: '/:rest(.*)*', redirect: '/' },
]

const fitnessRoutes: RouteRecordRaw[] = [
  { path: '/', component: FitnessHomePage, meta: { title: 'Fitness' } },
  { path: '/:rest(.*)*', redirect: '/' },
]

export const router = createRouter({
  history: createWebHistory(),
  routes: isCheeseSite ? cheeseRoutes : isFitnessSite ? fitnessRoutes : diabetesRoutes,
})
