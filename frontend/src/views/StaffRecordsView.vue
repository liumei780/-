<template>
  <div class="page">
    <div class="page-title">
      <div>
        <div class="muted crumb">订单管理 / {{ title }}</div>
        <h2>{{ title }}</h2>
        <div class="sub">{{ subtitle }}</div>
      </div>
      <div class="page-actions">
        <el-date-picker v-if="scope !== 'pending'" v-model="day" type="date" value-format="YYYY-MM-DD" :clearable="false" class="day-picker" @change="changeDay" />
        <el-button @click="router.push('/staff/orders')">返回订单管理</el-button>
      </div>
    </div>

    <div v-if="scope === 'receipts'" class="receipt-head">
      <div>
        <div class="muted">当日实收合计（整日）</div>
        <div class="receipt-amount">¥{{ money(data.dayAmount) }}</div>
      </div>
      <div class="receipt-side">
        <div>已收款 {{ data.dayCount || 0 }} 笔</div>
        <div class="muted">{{ data.businessDate || day }}（北京时间）</div>
        <div v-if="activeKeyword" class="match-tip">筛选匹配 {{ data.matchedCount ?? data.totalCount ?? 0 }} 笔 · ¥{{ money(data.matchedAmount) }}（整日合计保持不变）</div>
      </div>
    </div>

    <div class="toolbar">
      <el-input v-model="keywordInput" placeholder="输入完整订单号" clearable class="keyword-input" @keyup.enter="search" @clear="search" />
      <el-button @click="search">查询</el-button>
      <el-button v-if="activeKeyword" text @click="clearKeyword">清空筛选</el-button>
      <div class="spacer" />
      <span v-if="scope === 'receipts' && data.missingReceiptCount" class="missing-tip">另有 {{ data.missingReceiptCount }} 笔已完成订单缺少收款记录，未计入实收</span>
      <span class="muted">共 {{ data.totalCount || 0 }} 笔</span>
    </div>

    <div class="card table-card" v-loading="loading">
      <div v-if="error" class="error-box">暂时无法获取记录 <el-button size="small" @click="load">重新加载</el-button></div>
      <el-empty v-else-if="!loading && !items.length" :description="emptyText">
        <el-button @click="router.push('/staff/orders')">返回订单管理</el-button>
      </el-empty>
      <template v-else>
        <div v-if="scope === 'receipts'" class="receipt-list">
          <div v-for="row in items" :key="row.id" class="receipt-row" @click="openDetail(row)">
            <div class="receipt-main">
              <b>订单 {{ orderNo(row.id) }}</b>
              <span class="muted">{{ fmt(row.settledAt) }} · {{ displayName(row.buyerName) }}</span>
              <span>{{ row.summary || '查看商品明细' }}</span>
            </div>
            <div class="receipt-right">
              <div class="amount">¥{{ row.settledAmount }}</div>
              <div class="muted">经办：{{ displayName(row.settledByName) }}</div>
            </div>
          </div>
        </div>
        <el-table v-else :data="items" row-key="id" @row-click="openDetail">
          <el-table-column label="订单号" width="110"><template #default="{ row }"><b>{{ orderNo(row.id) }}</b></template></el-table-column>
          <el-table-column :label="scope === 'pending' ? '下单时间' : '状态变更时间'" min-width="170"><template #default="{ row }">{{ fmt(row.eventTime) }}</template></el-table-column>
          <el-table-column label="顾客" width="95"><template #default="{ row }">{{ displayName(row.buyerName) }}</template></el-table-column>
          <el-table-column label="商品摘要" min-width="180"><template #default="{ row }">{{ row.summary }}</template></el-table-column>
          <el-table-column label="应付" width="100"><template #default="{ row }"><span class="amount">¥{{ row.totalAmount }}</span></template></el-table-column>
          <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="statusType(row.status)" effect="plain">{{ statusLabel(row.status) }}</el-tag></template></el-table-column>
        </el-table>
      </template>
      <div v-if="scope === 'receipts' && items.length" class="receipt-foot">
        当日整日实收合计 <b>¥{{ money(data.dayAmount) }}</b> · 共 {{ data.dayCount }} 笔
      </div>
      <div v-if="(data.totalCount || 0) > size" class="pager-wrap">
        <el-pagination background layout="total, prev, pager, next" :total="data.totalCount || 0" :page-size="size" :current-page="page" @current-change="changePage" />
      </div>
    </div>

    <el-drawer v-model="drawer" title="订单详情" :size="drawerSize">
      <template v-if="detail">
        <div class="detail-head"><h3>订单 {{ orderNo(detail.id) }}</h3><el-tag :type="statusType(detail.status)" effect="plain">{{ statusLabel(detail.status) }}</el-tag></div>
        <div class="muted" style="margin-bottom:12px;">下单 {{ fmt(detail.createdAt) }} · {{ displayName(detail.buyerName) }}</div>
        <div v-for="item in detail.items" :key="item.id" class="detail-item">
          <img v-if="item.imageUrl" :src="item.imageUrl" :alt="item.name" />
          <div><b>{{ item.name }}</b><div class="muted">{{ item.spec }} · {{ item.unit }} · ¥{{ item.unitPrice }} × {{ item.qty }}</div></div>
        </div>
        <div class="detail-total">应付 ¥{{ detail.totalAmount }}</div>
        <div v-if="detail.status === 'COMPLETED'" class="muted">{{ detail.settledAt ? `已收款 ¥${detail.settledAmount} · ${fmt(detail.settledAt)}` : '已完成 · 缺少收款记录' }}</div>
        <el-timeline style="margin-top:14px;">
          <el-timeline-item v-for="(h, i) in detail.history" :key="i" :timestamp="fmt(h.createdAt)">{{ historyLabel(h.fromStatus, h.toStatus) }}</el-timeline-item>
        </el-timeline>
        <el-button v-if="detail.status === 'PENDING'" class="primary-yellow" style="width:100%" @click="openSettle">确认收款并交付</el-button>
      </template>
    </el-drawer>

    <el-dialog v-model="settleDialog" title="确认收款并交付" width="420px">
      <p>订单 {{ detail ? orderNo(detail.id) : '' }} 应收 <b>¥{{ detail?.totalAmount }}</b></p>
      <el-input v-model="amount" placeholder="请输入实收金额" />
      <template #footer><el-button @click="settleDialog = false">取消</el-button><el-button class="primary-yellow" :loading="settling" @click="settle">确认收款并交付</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../api'
import { displayName, fmt, orderNo, statusLabel, statusType, historyLabel } from '../format'

const route = useRoute(); const router = useRouter()
const scope = computed(() => route.params.scope)
const day = ref(route.query.day || '')
const keywordInput = ref(route.query.keyword || '')
const activeKeyword = computed(() => (route.query.keyword || '').trim())
const page = ref(Math.max(1, Number.parseInt(route.query.page || '1', 10) || 1))
const size = 20
const todayDate = ref('')
const data = ref({ items: [], totalCount: 0, dayCount: 0, dayAmount: 0, matchedAmount: 0 })
const loading = ref(false); const error = ref(false); const drawer = ref(false); const detail = ref(null)
const settleDialog = ref(false); const amount = ref(''); const settling = ref(false)
const drawerSize = ref('480px')
let requestSeq = 0
const items = computed(() => data.value.items || [])
const title = computed(() => {
  const isToday = !day.value || day.value === todayDate.value
  if (scope.value === 'pending') return '待结算订单'
  if (scope.value === 'completed') return isToday ? '今日完成订单' : `${day.value} 完成订单`
  if (scope.value === 'cancelled') return isToday ? '今日取消订单' : `${day.value} 取消订单`
  return isToday ? '今日实收明细' : `${day.value} 实收明细`
})
const subtitle = computed(() => scope.value === 'pending'
  ? '全部仍待结算的订单，按下单时间从早到晚'
  : `${day.value || todayDate.value || '—'}（北京时间），筛选条件与页码已同步到地址栏`)
const emptyText = computed(() => scope.value === 'receipts' ? '这一天没有符合条件的收款记录' : '这一天没有符合条件的订单')

function money(v) { return Number(v || 0).toFixed(2) }
function syncFromRoute() {
  day.value = route.query.day || ''
  keywordInput.value = route.query.keyword || ''
  page.value = Math.max(1, Number.parseInt(route.query.page || '1', 10) || 1)
}
function updateQuery(patch) {
  const q = { ...route.query, ...patch }
  for (const k of Object.keys(q)) {
    if (q[k] === '' || q[k] === undefined || q[k] === null) delete q[k]
  }
  const target = { path: route.path, query: q }
  if (router.resolve(target).fullPath === route.fullPath) { syncFromRoute(); load() }
  else router.replace(target)
}
function changeDay(v) { updateQuery({ day: v || '', page: 1 }) }
function changePage(p) { updateQuery({ page: p > 1 ? String(p) : '' }) }
function search() { updateQuery({ keyword: keywordInput.value.trim(), page: 1 }) }
function clearKeyword() { keywordInput.value = ''; updateQuery({ keyword: '', page: 1 }) }

async function ensureDay() {
  if (scope.value === 'pending' || day.value) return
  try {
    const res = await http.get('/staff/orders/summary')
    todayDate.value = res.data?.todayDate || ''
    if (todayDate.value) updateQuery({ day: todayDate.value, page: 1 })
  } catch { /* handled by load */ }
}

function resizeDrawer() { drawerSize.value = window.innerWidth <= 680 ? '100%' : '480px' }
onBeforeUnmount(() => window.removeEventListener('resize', resizeDrawer))
onMounted(async () => {
  resizeDrawer(); window.addEventListener('resize', resizeDrawer)
  try { const s = await http.get('/staff/orders/summary'); todayDate.value = s.data?.todayDate || '' } catch { /* ignore */ }
  await ensureDay()
  syncFromRoute()
  await load()
})

watch(() => route.fullPath, async () => {
  syncFromRoute()
  await load()
})

async function load() {
  if (scope.value !== 'pending' && !day.value) return
  const mySeq = ++requestSeq
  loading.value = true; error.value = false
  try {
    const url = scope.value === 'receipts' ? '/staff/orders/receipts' : '/staff/orders/records'
    const res = await http.get(url, {
      params: {
        scope: scope.value === 'receipts' ? undefined : scope.value,
        day: day.value || undefined,
        keyword: activeKeyword.value || undefined,
        page: page.value - 1,
        limit: size
      }
    })
    if (mySeq !== requestSeq) return
    data.value = res.data || { items: [], totalCount: 0 }
    if (data.value.businessDate) day.value = data.value.businessDate
  } catch {
    if (mySeq !== requestSeq) return
    error.value = true
    data.value = { items: [], totalCount: 0 }
  } finally {
    if (mySeq === requestSeq) loading.value = false
  }
}
async function openDetail(row) {
  drawer.value = true; detail.value = null
  try { const res = await http.get(`/staff/orders/${row.id}`); detail.value = res.data } catch { /* handled */ }
}
function openSettle() { amount.value = detail.value?.totalAmount || ''; settleDialog.value = true }
async function settle() {
  if (!/^\d+(\.\d{1,2})?$/.test(String(amount.value).trim())) { ElMessage.warning('请输入正确的实收金额'); return }
  settling.value = true
  try {
    await http.post(`/staff/orders/${detail.value.id}/complete`, { receivedAmount: Number(amount.value) }, { skip409: true })
    ElMessage.success('已确认收款并交付'); settleDialog.value = false; drawer.value = false; await load()
  } catch (e) {
    ElMessage.error(e.status === 409 ? '订单状态已更新，请查看最新进度' : (e.message || '操作失败'))
    settleDialog.value = false; await load()
  } finally { settling.value = false }
}
</script>

<style scoped>
.crumb { font-size: 13px; margin-bottom: 4px; }
.page-actions { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
.day-picker { width: 160px; max-width: 100%; }
.receipt-head { display: flex; justify-content: space-between; align-items: end; gap: 16px; background: var(--yellow-soft); border-radius: 16px; padding: 20px 24px; margin-bottom: 16px; }
.receipt-amount { font-size: 36px; font-weight: 900; color: var(--charcoal); font-variant-numeric: tabular-nums; }
.receipt-side { text-align: right; display: flex; flex-direction: column; gap: 4px; }
.match-tip { color: #8A5A00; font-size: 13px; }
.keyword-input { width: 190px; max-width: 100%; }
.table-card { overflow-x: auto; }
.receipt-list { display: flex; flex-direction: column; }
.receipt-row { display: flex; justify-content: space-between; gap: 16px; padding: 14px 4px; border-bottom: 1px solid var(--line); cursor: pointer; }
.receipt-main { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.receipt-right { text-align: right; flex-shrink: 0; }
.receipt-foot { display: flex; justify-content: flex-end; gap: 10px; align-items: baseline; padding-top: 16px; font-weight: 700; }
.pager-wrap { display: flex; justify-content: flex-end; padding-top: 14px; }
.missing-tip { color: #A96A00; font-size: 13px; margin-right: 12px; }
.error-box { padding: 30px; text-align: center; }
.detail-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.detail-item { display: flex; gap: 10px; padding: 10px 0; border-bottom: 1px solid var(--line); }
.detail-item img { width: 52px; height: 52px; border-radius: 8px; object-fit: cover; }
.detail-total { font-weight: 800; margin: 14px 0 6px; }
.primary-yellow { background: var(--yellow); border-color: var(--yellow); color: var(--charcoal); font-weight: 800; }
@media (max-width: 680px) {
  .receipt-head { flex-direction: column; align-items: flex-start; padding: 16px; }
  .receipt-side { text-align: left; }
  .receipt-row { flex-direction: column; }
  .receipt-right { text-align: left; }
  .receipt-foot { justify-content: flex-start; flex-wrap: wrap; }
  .pager-wrap { justify-content: center; overflow-x: auto; }
}
</style>
