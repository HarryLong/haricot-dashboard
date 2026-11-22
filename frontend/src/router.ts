import { createRouter, createWebHistory } from 'vue-router'

import InfusionPage from './pages/InfusionPage.vue'
import OverviewPage from './pages/OverviewPage.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: OverviewPage, meta: { title: 'Dashboard' } },
    { path: '/infusion-sets', component: InfusionPage, meta: { title: 'Infusion sets' } },
    // The Insulin page was merged into the dashboard.
    { path: '/insulin', redirect: '/' },
  ],
})
