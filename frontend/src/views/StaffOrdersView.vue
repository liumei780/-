<template>
  <div class="page staff-page">
    <div class="page-title">
      <div><h2>订单管理</h2><div class="sub">按等待时间处理待结算订单，核对收款后交付商品</div></div>
      <el-button @click="reloadAll">刷新</el-button>
    </div>
    <div class="stat-grid">
      <button class="stat-box" @click="router.push('/staff/orders/pending')"><span>待结算</span><b>{{ summary.pendingCount ?? '—' }}</b></button>
      <button class="stat-box" @click="router.push({ path: '/staff/orders/completed', query: { day: summary.todayDate } })"><span>今日完成</span><b>{{ summary.todayCompleted ?? '—' }}</b></button>
      <button class="stat-box" @click="router.push({ path: '/staff/orders/cancelled', query: { day: summary.todayDate } })"><span>今日取消</span><b>{{ summary.todayCancelled ?? '—' }}</b></button>
      <div class="stat-box clickable" @click="router.push({ path: '/staff/orders/receipts', query: { day: summary.todayDate } })"><span>今日实收</span><b>¥{{ Number(summary.todaySettled || 0).toFixed(2) }}</b></div>
    </div>
    <div class="toolbar">
      <el-input v-model="keywordInput" placeholder="输入完整订单号" clearable style="width:180px" @keyup.enter="applyFilters" @clear="clearKeywordAndApply" />
      <el-select v-model="filter.status" clearable placeholder="全部状态" style="width:140px" @change="applyFilters">
        <el-option label="待结算" value="PENDING" /><el-option label="已完成" value="COMPLETED" /><el-option label="已取消" value="CANCELLED" />
      </el-select>
      <el-date-picker v-model="filter.dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="下单开始" end-placeholder="下单结束" style="width:250px" @change="applyFilters" />
      <el-button @click="clearFilter">清空筛选</el-button>
      <div class="spacer" /><span class="muted">共 {{ total }} 笔订单</span>
    </div>
    <div class="staff-grid">
      <div class="card" v-loading="loading">
        <el-table ref="tableRef" :data="orders" row-key="id" highlight-current-row @row-click="selectOrder">
          <el-table-column label="订单号" width="105"><template #default="{ row }"><b class="order-no">{{ orderNo(row.id) }}</b></template></el-table-column>
          <el-table-column label="下单时间" min-width="140"><template #default="{ row }">{{ fmtShort(row.createdAt) }}</template></el-table-column>
          <el-table-column label="顾客" width="90"><template #default="{ row }">{{ displayName(row.buyerName) }}</template></el-table-column>
          <el-table-column label="应付" width="100"><template #default="{ row }"><span class="amount">¥{{ row.totalAmount }}</span></template></el-table-column>
          <el-table-column label="状态" width="100"><template #default="{ row }"><el-tag :type="statusType(row.status)" effect="plain">{{ statusLabel(row.status) }}</el-tag></template></el-table-column>
          <el-table-column label="操作" width="100"><template #default="{ row }"><el-button link type="primary" @click.stop="selectOrder(row)">查看订单</el-button></template></el-table-column>
        </el-table>
        <el-empty v-if="!loading && orders.length === 0" description="没有符合条件的订单" />
        <div v-if="total > size" class="pager-wrap">
          <el-pagination background layout="total, prev, pager, next" :total="total" :page-size="size" :current-page="page" @current-change="changePage" />
        </div>
      </div>
      <aside class="card detail-side" v-loading="detailLoading">
        <template v-if="detail">
          <div class="detail-head"><div><span class="muted">订单</span><h3>{{ orderNo(detail.id) }}</h3></div><el-tag :type="statusType(detail.status)" effect="plain">{{ statusLabel(detail.status) }}</el-tag></div>
          <div class="muted" style="margin-bottom:12px;">下单时间 {{ fmt(detail.createdAt) }} · 顾客 {{ displayName(detail.buyerName) }}</div>
          <div v-for="item in detail.items" :key="item.id" class="detail-item">
            <img v-if="item.imageUrl" :src="item.imageUrl" :alt="item.name" />
            <div class="item-info"><b>{{ item.name }}</b><span class="muted">{{ item.spec }} · {{ item.unit }}</span><span>¥{{ item.unitPrice }} × {{ item.qty }}</span></div>
            <b>¥{{ (Number(item.unitPrice) * item.qty).toFixed(2) }}</b>
          </div>
          <div class="detail-total">应收金额 <b>¥{{ detail.totalAmount }}</b></div>
          <div v-if="detail.status === 'CANCELLED'" class="muted">商品已返还库存</div>
          <div v-else class="muted">已扣减可售库存</div>
          <div class="section-label">处理记录</div>
          <el-timeline>
            <el-timeline-item v-for="(h, idx) in detail.history" :key="idx" :timestamp="fmt(h.createdAt)">
              {{ historyLabel(h.fromStatus, h.toStatus) }} <span class="muted">（{{ displayName(h.actorName) }}）</span>
            </el-timeline-item>
          </el-timeline>
          <el-button v-if="detail.status === 'PENDING'" class="primary-yellow" size="large" style="width:100%" :disabled="!detailCanSettle" @click="openSettle">确认收款并交付</el-button>
          <div v-else-if="detail.settledAt" class="muted">收款时间 {{ fmt(detail.settledAt) }} · 实收 ¥{{ detail.settledAmount }}</div>
        </template>
        <el-empty v-else description="选择左侧订单查看详情" />
      </aside>
    </div>
    <el-dialog v-model="settleDialog" title="确认收款并交付" width="440px" :close-on-click-modal="false">
      <template v-if="settleTarget">
        <p>收款目标已固定：订单 <b>{{ orderNo(settleTarget.id) }}</b> · 顾客 {{ displayName(settleTarget.buyerName) }} · 应收 <b>¥{{ settleTarget.totalAmount }}</b>。</p>
        <p v-if="!canSettle" class="race-tip">当前选中订单或状态已变化，收款已禁用，请重新选择待结算订单。</p>
      </template>
      <el-form label-position="top"><el-form-item label="实收金额"><el-input v-model="receivedAmount" placeholder="请输入实收金额" /></el-form-item></el-form>
      <template #footer><el-button @click="settleDialog = false">取消</el-button><el-button class="primary-yellow" :disabled="!canSettle" :loading="settling" @click="submitSettle">确认收款并交付</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../api'
import { displayName, fmt, fmtShort, statusLabel, statusType, orderNo, historyLabel, beijingDayRangeIso } from '../format'

const route = useRoute(); const router = useRouter()
const loading = ref(false)
const orders = ref([])
const total = ref(0)
const page = ref(1)
const size = 20
let requestSeq = 0
let ready = false
const summary = ref({})
const detail = ref(null)
const detailLoading = ref(false)
const settleDialog = ref(false)
const settling = ref(false)
const receivedAmount = ref('')
const filter = reactive({ keyword: '', status: '', dates: [] })
const selectedId = ref(null)
const tableRef = ref(null)
const keywordInput = ref(route.query.keyword || '')
const cursor = ref(route.query.cursor || '')
const nextCursor = ref(null)
let detailSeq = 0
const settleTarget = ref(null)
const detailCanSettle = computed(() => !!(detail.value && selectedId.value && String(detail.value.id) === String(selectedId.value)
  && detail.value.status === 'PENDING' && orders.value.some(o => String(o.id) === String(selectedId.value) && o.status === 'PENDING')))
const canSettle = computed(() => {
  const t = settleTarget.value
  return !!(t && detail.value && selectedId.value && String(selectedId.value) === String(t.id)
    && String(detail.value.id) === String(t.id) && detail.value.status === 'PENDING'
    && orders.value.some(o => String(o.id) === String(t.id) && o.status === 'PENDING'))
})
function clearSelection() {
  detailSeq++
  selectedId.value = null
  tableRef.value?.setCurrentRow?.(null)
  detail.value = null
  detailLoading.value = false
  settleDialog.value = false
  settleTarget.value = null
}
function applyRoute() {
  page.value = Math.max(1, Number.parseInt(route.query.page || '1', 10) || 1)
  cursor.value = route.query.cursor || ''
  filter.keyword = route.query.keyword || ''
  keywordInput.value = filter.keyword
  filter.status = route.query.status || ''
  filter.dates = route.query.fromDate && route.query.toDate ? [route.query.fromDate, route.query.toDate] : []
}
onMounted(async () => { applyRoute(); ready = true; await Promise.all([load(), loadSummary()]) })
watch(() => route.fullPath, async () => { if (!ready) return; applyRoute(); clearSelection(); await load() })
async function loadSummary() {
  try { const res = await http.get('/staff/orders/summary'); summary.value = res.data || {} } catch { /* handled */ }
}
function buildQuery(overrides = {}) {
  const q = {}
  const keyword = filter.keyword.trim()
  if (keyword) q.keyword = keyword
  if (filter.status) q.status = filter.status
  if (filter.dates && filter.dates.length === 2) { q.fromDate = filter.dates[0]; q.toDate = filter.dates[1] }
  const p = overrides.page ?? page.value
  if (p > 1) q.page = String(p)
  if (overrides.cursor) q.cursor = overrides.cursor
  return q
}
function draftChanged() { return keywordInput.value.trim() !== String(filter.keyword || '').trim() }
function syncDraft() { filter.keyword = keywordInput.value.trim() }
function navigate(overrides = {}) {
  clearSelection()
  const q = buildQuery(overrides)
  const target = { path: route.path, query: q }
  if (router.resolve(target).fullPath === route.fullPath) { applyRoute(); load() }
  else router.replace(target)
}
function applyFilters() { syncDraft(); navigate({ page: 1 }) }
function clearKeywordAndApply() { keywordInput.value = ''; syncDraft(); navigate({ page: 1 }) }
function changePage(p) {
  if (draftChanged()) { syncDraft(); navigate({ page: 1 }); return }
  if (p === page.value + 1 && nextCursor.value) navigate({ page: p, cursor: nextCursor.value })
  else navigate({ page: p })
}
function clearFilter() { keywordInput.value = ''; filter.keyword = ''; filter.status = ''; filter.dates = []; navigate({ page: 1 }) }
async function reloadAll() { if (draftChanged()) { applyFilters(); return } await Promise.all([load(), loadSummary()]) }
async function load() {
  const mySeq = ++requestSeq
  loading.value = true
  try {
    const range = beijingDayRangeIso(filter.dates)
    const res = await http.get('/staff/orders', { params: {
      status: filter.status || undefined, keyword: filter.keyword.trim() || undefined,
      from: range.from, to: range.to,
      page: cursor.value ? 0 : page.value - 1, limit: size,
      cursor: cursor.value || undefined
    } })
    if (mySeq !== requestSeq) return
    orders.value = res.data?.items || []
    total.value = res.data?.totalCount || 0
    nextCursor.value = res.data?.nextCursor || null
    if (selectedId.value) {
      const row = orders.value.find(o => String(o.id) === String(selectedId.value))
      if (row) await selectOrder(row)
      else clearSelection()
    }
  } catch { /* handled */ } finally { if (mySeq === requestSeq) loading.value = false }
}
async function selectOrder(row) {
  if (!row || row.id == null) return
  const id = row.id
  if (String(selectedId.value) === String(id) && (detailLoading.value && detail.value == null)) return
  const listVersion = requestSeq
  tableRef.value?.setCurrentRow?.(row)
  selectedId.value = id
  detail.value = null
  settleDialog.value = false
  settleTarget.value = null
  const seq = ++detailSeq
  detailLoading.value = true
  try {
    const res = await http.get(`/staff/orders/${id}`)
    if (seq !== detailSeq || String(selectedId.value) !== String(id) || listVersion !== requestSeq) return
    if (!orders.value.some(o => String(o.id) === String(id))) return
    detail.value = res.data
  } catch {
    if (seq === detailSeq && String(selectedId.value) === String(id)) {
      detail.value = null
      ElMessage.error('订单详情加载失败，请重新选择订单')
    }
  } finally {
    if (seq === detailSeq) detailLoading.value = false
  }
}
function openSettle() {
  if (!detail.value || String(detail.value.id) !== String(selectedId.value) || detail.value.status !== 'PENDING') return
  if (!orders.value.some(o => String(o.id) === String(selectedId.value) && o.status === 'PENDING')) return
  settleTarget.value = { id: detail.value.id, buyerName: detail.value.buyerName, totalAmount: detail.value.totalAmount, status: detail.value.status }
  receivedAmount.value = detail.value.totalAmount || ''
  settleDialog.value = true
}
async function submitSettle() {
  const target = settleTarget.value
  if (!canSettle.value || !target || String(target.id) !== String(selectedId.value) || String(detail.value?.id) !== String(target.id)) {
    ElMessage.warning('选中订单已变化，请重新核对后再收款')
    settleDialog.value = false
    return
  }
  if (!/^\d+(\.\d{1,2})?$/.test(String(receivedAmount.value).trim())) { ElMessage.warning('请输入正确的实收金额'); return }
  settling.value = true
  try {
    await http.post(`/staff/orders/${target.id}/complete`, { receivedAmount: Number(receivedAmount.value) }, { skip409: true })
    ElMessage.success('已确认收款并交付'); settleDialog.value = false; settleTarget.value = null
    await reloadAll()
  } catch (err) {
    ElMessage.error(err.status === 409 ? '订单状态已更新，请查看最新进度' : (err.message || '操作失败，请重试'))
    settleDialog.value = false; settleTarget.value = null; await reloadAll()
  } finally { settling.value = false }
}
</script>

<style scoped>
.stat-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; margin-bottom: 18px; }
.stat-box { text-align: left; border: 1px solid var(--line); background: #fff; border-radius: 14px; padding: 16px 18px; cursor: pointer; display: flex; flex-direction: column; gap: 8px; }
.stat-box span { color: var(--muted); font-size: 14px; }
.stat-box b { font-size: 26px; color: var(--charcoal); }
.stat-box.on { border-color: var(--yellow-deep); background: var(--yellow-soft); }
.stat-box.clickable { cursor: pointer; }
.staff-grid { display: grid; grid-template-columns: 1.35fr .9fr; gap: 18px; align-items: start; }
.order-no { color: var(--charcoal); }
.pager-wrap { display: flex; justify-content: flex-end; padding-top: 12px; overflow-x: auto; }
.detail-side { position: sticky; top: 80px; max-height: calc(100vh - 100px); overflow-y: auto; }
.detail-head { display: flex; justify-content: space-between; align-items: flex-start; }
.detail-head h3 { margin: 2px 0 0; font-size: 24px; }
.detail-item { display: grid; grid-template-columns: 56px 1fr auto; gap: 12px; align-items: center; padding: 10px 0; border-bottom: 1px solid var(--line); }
.detail-item img { width: 56px; height: 56px; object-fit: cover; border-radius: 10px; }
.item-info { display: flex; flex-direction: column; gap: 2px; font-size: 13px; }
.detail-total { display: flex; justify-content: space-between; align-items: baseline; margin: 14px 0 6px; font-weight: 700; }
.detail-total b { font-size: 24px; }
.section-label { margin: 18px 0 10px; font-weight: 800; }
.primary-yellow { background: var(--yellow); border-color: var(--yellow); color: var(--charcoal); font-weight: 800; }
.race-tip { color: #A33A2B; font-weight: 700; }
@media (max-width: 960px) { .staff-grid { grid-template-columns: 1fr; } .detail-side { position: static; max-height: none; } .stat-grid { grid-template-columns: repeat(2, 1fr); } }
</style>
