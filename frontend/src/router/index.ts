import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import FundReviewView from '@/views/FundReviewView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/fund-review', name: 'fund-review', component: FundReviewView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
