<template>
  <div class="page">
    <div class="page-title">
      <div>
        <h2>我的订单</h2>
        <div class="sub">共 {{ total }} 笔订单，按时间与编号稳定排序</div>
      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>

    <div class="card" v-loading="loading">
      <el-table :data="orders" row-key="id" @expand-change="onExpand">
        <el-table-column type="expand">
          <template #default="{ row }">
            <div style="padding:8px 20px 18px;" v-loading="detailLoading[row.id]">
              <template v-if="details[row.id]">
                <div style="display:flex;gap:16px;align-items:center;margin-bottom:10px;">
                  <b>商品清单</b>
                  <span class="muted">共 {{ details[row.id].items.length }} 种</span>
                  <el-tag size="small" effect="plain">{{ statusLabel(details[row.id].status) }}</el-tag>
                </div>
                <el-table :data="details[row.id].items" size="small" border>
                  <el-table-column label="商品" min-width="220">
                    <template #default="{ row: item }">
                      <div style="display:flex;align-items:center;gap:10px;">
                        <img v-if="item.imageUrl" :src="item.imageUrl" :alt="item.name" style="width:46px;height:46px;object-fit:cover;border-radius:8px;" />
                        <div><div style="font-weight:700;">{{ item.name }}</div><div class="muted">{{ item.spec }} · {{ item.unit }}</div></div>
                      </div>
                    </template>
                  </el-table-column>
                  <el-table-column label="成交单价" width="110"><template #default="{ row: item }"><span class="amount">¥{{ item.unitPrice }}</span></template></el-table-column>
                  <el-table-column prop="qty" label="数量" width="80" />
                </el-table>
                <div v-if="details[row.id].settledAt" class="muted" style="margin-top:10px;">收款时间：{{ fmt(details[row.id].settledAt) }} · 实收 ¥{{ details[row.id].settledAmount }}</div>
                <div style="margin:18px 0 10px;"><b>状态历史</b></div>
                <el-timeline>
                  <el-timeline-item v-for="(h, idx) in details[row.id].history" :key="idx"
                                    :timestamp="fmt(h.createdAt)">
                    {{ historyLabel(h.fromStatus, h.toStatus) }}
                    <span class="muted">（{{ displayName(h.actorName) }}）</span>
                  </el-timeline-item>
                </el-timeline>
              </template>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="订单号" width="110">
          <template #default="{ row }"><span class="mono">订单 {{ orderNo(row.id) }}</span></template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" effect="plain">{{ statusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="金额" width="130">
          <template #default="{ row }"><span class="amount">¥{{ row.totalAmount }}</span></template>
        </el-table-column>
        <el-table-column prop="itemCount" label="商品种数" width="90" />
        <el-table-column label="创建时间（北京时间）" min-width="180">
          <template #default="{ row }">{{ fmt(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="120" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.status === 'PENDING'" link type="danger"
                       :loading="cancelling === row.id" @click="cancel(row)">取消订单</el-button>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-if="!loading && orders.length === 0" description="还没有订单，去商品页下一单吧" />
      <div v-if="total > size" class="pager-wrap">
        <el-pagination background layout="total, prev, pager, next" :total="total" :page-size="size" :current-page="page" @current-change="changePage" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../api'
import { displayName, fmt, statusLabel, statusType, historyLabel, orderNo } from '../format'

const route = useRoute(); const router = useRouter()
const loading = ref(false)
const orders = ref([])
const total = ref(0)
const page = ref(Math.max(1, Number.parseInt(route.query.page || '1', 10) || 1))
const size = 20
let requestSeq = 0
const details = reactive({})
const detailLoading = reactive({})
const cancelling = ref(null)

onMounted(load)

async function load() {
  const mySeq = ++requestSeq
  loading.value = true
  try {
    const res = await http.get('/orders', { params: { page: page.value - 1, limit: size } })
    if (mySeq !== requestSeq) return
    orders.value = res.data?.items || []
    total.value = res.data?.totalCount || 0
  } catch { /* handled */ } finally {
    if (mySeq === requestSeq) loading.value = false
  }
}
function changePage(p) {
  const q = { ...route.query }
  if (p > 1) q.page = String(p); else delete q.page
  const target = { path: route.path, query: q }
  if (router.resolve(target).fullPath !== route.fullPath) router.replace(target)
  else { page.value = p; load() }
}
watch(() => route.query.page, (v) => {
  const p = Math.max(1, Number.parseInt(v || '1', 10) || 1)
  if (p !== page.value) { page.value = p; load() }
})

async function onExpand(row, expandedRows) {
  if (!expandedRows.includes(row)) return
  if (details[row.id]) return
  detailLoading[row.id] = true
  try {
    const res = await http.get(`/orders/${row.id}`)
    details[row.id] = res.data
  } catch { /* handled */ } finally {
    detailLoading[row.id] = false
  }
}

async function cancel(row) {
  try {
    await ElMessageBox.confirm('取消后商品将不再为你保留，确定取消吗？', '取消订单',
      { type: 'warning', confirmButtonText: '确认取消' })
  } catch { return }
  cancelling.value = row.id
  try {
    await http.post(`/orders/${row.id}/cancel`, null, { skip409: true })
    ElMessage.success('订单已取消，商品已释放')
    delete details[row.id]
    await load()
  } catch (err) {
    if (err.status === 409) {
      ElMessage.error(err.message || '订单状态已变化')
      delete details[row.id]
      await load()
    }
  } finally {
    cancelling.value = null
  }
}
</script>

<style scoped>
.pager-wrap { display: flex; justify-content: center; padding-top: 16px; }
</style>
