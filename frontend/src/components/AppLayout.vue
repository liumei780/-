<template>
  <div>
    <header class="app-header" :class="{ admin: auth.role !== 'BUYER' }">
      <div class="header-inner">
        <div class="brand" @click="goHome">
          <div class="brand-mark">日</div>
          <div class="brand-name">日常优选</div>
        </div>
        <el-menu mode="horizontal" :default-active="activeMenu" router class="nav" :ellipsis="false">
          <el-menu-item v-for="item in menus" :key="item.path" :index="item.path">{{ item.label }}</el-menu-item>
        </el-menu>
        <div class="user-area">
          <el-dropdown @command="onCommand">
            <span class="user-name">{{ auth.role === 'OPS' ? '数据分析员' : displayName(auth.loginName) }} <el-icon><ArrowDown /></el-icon></span>
            <template #dropdown>
              <el-dropdown-menu><el-dropdown-item command="logout">退出登录</el-dropdown-item></el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </div>
    </header>
    <main class="app-main"><slot /></main>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { displayName } from '../format'
import { auth, clearAuth, homeForRole } from '../auth'

const route = useRoute()
const router = useRouter()
const roleText = computed(() => ({ BUYER: '顾客', CLERK: '店员', OPS: '数据分析员' }[auth.role] || ''))
const menus = computed(() => {
  if (auth.role === 'BUYER') return [
    { path: '/shop', label: '选购商品' },
    { path: '/cart', label: '购物车' },
    { path: '/orders', label: '我的订单' }
  ]
  if (auth.role === 'CLERK') return [
    { path: '/staff/orders', label: '订单管理' },
    { path: '/staff/stock', label: '库存管理' }
  ]
  return [{ path: '/ops', label: '数据分析中心' }]
})
const activeMenu = computed(() => {
  if (route.path.startsWith('/staff/orders')) return '/staff/orders'
  if (route.path.startsWith('/staff/stock')) return '/staff/stock'
  if (route.path.startsWith('/ops')) return '/ops'
  return route.path
})
function goHome() { router.push(homeForRole(auth.role)) }
function onCommand(c) { if (c === 'logout') { clearAuth(); router.push('/login') } }
</script>

<style scoped>
.app-header { background: #fff; border-bottom: 1px solid var(--line); position: sticky; top: 0; z-index: 30; }
.app-header.admin { background: var(--charcoal); border-bottom-color: var(--charcoal); }
.header-inner { max-width: 1240px; margin: 0 auto; padding: 0 24px; height: 64px; display: flex; align-items: center; gap: 26px; }
.brand { display: flex; align-items: center; gap: 10px; cursor: pointer; }
.brand-mark { width: 36px; height: 36px; border-radius: 10px; background: var(--yellow); color: var(--charcoal); display: grid; place-items: center; font-weight: 900; font-size: 18px; }
.brand-name { font-weight: 900; font-size: 18px; letter-spacing: 1px; color: var(--charcoal); }
.admin .brand-name { color: #fff; }
.nav { flex: 1; border-bottom: none !important; background: transparent !important; }
.nav :deep(.el-menu-item) { font-weight: 700; font-size: 15px; color: var(--charcoal); border-bottom-color: var(--yellow) !important; }
.admin .nav :deep(.el-menu-item) { color: #E8E6E1; }
.admin .nav :deep(.el-menu-item.is-active) { color: var(--yellow) !important; background: transparent !important; border-bottom: 3px solid var(--yellow) !important; }
.admin .nav :deep(.el-menu-item:hover), .admin .nav :deep(.el-menu-item:focus) { color: var(--yellow) !important; background: transparent !important; }
.admin .nav :deep(.el-menu-item), .nav :deep(.el-menu-item) { background: transparent !important; }
.user-name { cursor: pointer; display: flex; align-items: center; gap: 4px; font-weight: 600; color: var(--charcoal); }
.admin .user-name { color: #fff; }
.app-main { min-height: calc(100vh - 64px); }
@media (max-width: 760px) {
  .header-inner { gap: 8px; padding: 0 12px; }
  .brand-name { display: none; }
  .nav :deep(.el-menu-item) { padding: 0 10px; font-size: 14px; }
  .user-name { font-size: 12px; }
}
</style>
