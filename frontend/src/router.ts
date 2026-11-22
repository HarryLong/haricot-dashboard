import { createRouter, createWebHistory } from 'vue-router'

import EntriesPage from './pages/EntriesPage.vue'
import OverviewPage from './pages/OverviewPage.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: OverviewPage, meta: { title: 'Dashboard' } },
    { path: '/entries', component: EntriesPage, meta: { title: 'Entries' } },
    // Older paths
    { path: '/insulin', redirect: '/' },
    { path: '/infusion-sets', redirect: '/entries' },
  ],
})
