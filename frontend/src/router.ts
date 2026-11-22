import { createRouter, createWebHistory } from 'vue-router'

import InfusionPage from './pages/InfusionPage.vue'
import InsulinPage from './pages/InsulinPage.vue'
import OverviewPage from './pages/OverviewPage.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: OverviewPage, meta: { title: 'Overview' } },
    { path: '/insulin', component: InsulinPage, meta: { title: 'Insulin' } },
    { path: '/infusion-sets', component: InfusionPage, meta: { title: 'Infusion sets' } },
  ],
})
