import { createRouter, createWebHistory } from 'vue-router'

import DataPage from './pages/DataPage.vue'
import EntriesPage from './pages/EntriesPage.vue'
import OverviewPage from './pages/OverviewPage.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: OverviewPage, meta: { title: 'Dashboard' } },
    { path: '/entries', component: EntriesPage, meta: { title: 'Entries' } },
    { path: '/data', component: DataPage, meta: { title: 'Data' } },
    // Older paths
    { path: '/insulin', redirect: '/' },
    { path: '/infusion-sets', redirect: '/entries' },
  ],
})
