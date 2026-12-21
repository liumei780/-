import { createRouter, createWebHistory } from 'vue-router'
import { auth, isLoggedIn, homeForRole } from './auth'

const routes = [
  { path: '/login', component: () => import('./views/LoginView.vue'), meta: { plain: true } },
  { path: '/', redirect: '/login' },
  { path: '/shop', component: () => import('./views/ShopView.vue'), meta: { role: 'BUYER' } },
  { path: '/cart', component: () => import('./views/CartView.vue'), meta: { role: 'BUYER' } },
  { path: '/orders', component: () => import('./views/OrdersView.vue'), meta: { role: 'BUYER' } },
  { path: '/staff/orders', component: () => import('./views/StaffOrdersView.vue'), meta: { role: 'CLERK' } },
  { path: '/staff/orders/:scope(pending|completed|cancelled|receipts)', component: () => import('./views/StaffRecordsView.vue'), meta: { role: 'CLERK' } },
  { path: '/staff/stock', component: () => import('./views/StaffStockView.vue'), meta: { role: 'CLERK' } },
  { path: '/ops', component: () => import('./views/OpsView.vue'), meta: { role: 'OPS' } },
  { path: '/:pathMatch(.*)*', redirect: '/login' }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach((to) => {
  if (to.meta.plain) {
    if (isLoggedIn() && to.path === '/login') return homeForRole(auth.role)
    return true
  }
  if (!isLoggedIn()) return '/login'
  if (to.meta.role && to.meta.role !== auth.role) {
    return homeForRole(auth.role)
  }
  if (to.path === '/') return homeForRole(auth.role)
  return true
})

export default router
