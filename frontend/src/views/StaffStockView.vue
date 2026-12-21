<template>
  <div class="page">
    <div class="page-title">
      <div>
        <h2>库存管理</h2>

      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>

    <div class="card" v-loading="loading">
      <el-table :data="inventory" row-key="productId">
        <el-table-column label="商品" min-width="220">
          <template #default="{ row }">
            <div style="font-weight:700">{{ row.name }}</div>
          </template>
        </el-table-column>
        <el-table-column label="单价" width="120">
          <template #default="{ row }"><span class="amount">¥{{ row.price }}</span></template>
        </el-table-column>
        <el-table-column label="可用量" width="130">
          <template #default="{ row }">
            <el-tag :type="row.available > 0 ? 'success' : 'danger'" effect="plain">
              {{ row.available }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="row.active ? 'success' : 'info'" effect="plain">
              {{ row.active ? '上架' : '下架' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="更新时间（北京时间）" min-width="180">
          <template #default="{ row }">{{ fmt(row.updatedAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openRestock(row)">补货</el-button>
            <el-button link @click="openMovements(row)">变动记录</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="restockDialog" title="补货" width="480px" @closed="resetRestock">
      <el-form label-position="top">
        <el-form-item label="商品">
          <el-input :model-value="current?.name ? current.name : ''" disabled />
        </el-form-item>
        <el-form-item label="补货数量">
          <el-input-number v-model="restockForm.qty" :min="1" :max="100000" style="width:100%"
                           @change="restockKey = ''" />
        </el-form-item>
        <el-form-item label="补货原因（必填）">
          <el-input v-model="restockForm.reason" type="textarea" :rows="2" maxlength="255" show-word-limit
                    placeholder="例如：门店到货入库 / 安全库存补货" @input="restockKey = ''" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="restockDialog = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitRestock">确认补货</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="movementDialog" :title="`库存变动 · ${current?.name || ''}`" width="900px">
      <el-table :data="movements" v-loading="movementLoading" size="small" max-height="480">
        <el-table-column label="记录编号" width="90">
          <template #default="{ row }"><span class="mono">{{ row.id }}</span></template>
        </el-table-column>
        <el-table-column prop="kind" :formatter="row => movementLabels[row.kind] || '其他'" label="类型" width="130" />
        <el-table-column label="差额" width="90">
          <template #default="{ row }">
            <b :style="{ color: row.delta > 0 ? '#335a99' : '#c0392b' }">
              {{ row.delta > 0 ? '+' : '' }}{{ row.delta }}
            </b>
          </template>
        </el-table-column>
        <el-table-column prop="balanceAfter" label="变更后余额" width="120" />
        <el-table-column prop="reason" label="原因" min-width="160" />
        <el-table-column prop="actorName" :formatter="row => row.actorName ? displayName(row.actorName) : '系统'" label="操作人" width="100" />
        <el-table-column label="订单" width="100">
          <template #default="{ row }">{{ row.orderId ? `#${row.orderId}` : '—' }}</template>
        </el-table-column>
        <el-table-column label="时间" min-width="170">
          <template #default="{ row }">{{ fmt(row.createdAt) }}</template>
        </el-table-column>

      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
const movementLabels = { INIT: '初始入库', RESTOCK: '补货入库', ORDER_DEDUCT: '下单扣减', CANCEL_RETURN: '取消返还' }
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'
import { displayName, fmt } from '../format'

const loading = ref(false)
const inventory = ref([])
const restockDialog = ref(false)
const movementDialog = ref(false)
const current = ref(null)
const restockForm = reactive({ qty: 1, reason: '' })
const restockKey = ref('')
const submitting = ref(false)
const movements = ref([])
const movementLoading = ref(false)

onMounted(load)

async function load() {
  loading.value = true
  try {
    const res = await http.get('/staff/inventory')
    inventory.value = res.data
  } catch { /* handled */ } finally {
    loading.value = false
  }
}

function openRestock(row) {
  current.value = row
  restockForm.qty = 1
  restockForm.reason = ''
  restockKey.value = 'restock-' + Date.now() + '-' + Math.random().toString(16).slice(2)
  restockDialog.value = true
}

function resetRestock() {
  restockKey.value = ''
  current.value = null
}

async function submitRestock() {
  if (!restockForm.reason.trim()) {
    ElMessage.warning('补货原因不能为空')
    return
  }
  if (!restockKey.value) restockKey.value = 'restock-' + Date.now() + '-' + Math.random().toString(16).slice(2)
  submitting.value = true
  try {
    await http.post('/staff/restocks', {
      productId: current.value.productId,
      qty: restockForm.qty,
      reason: restockForm.reason,
      requestKey: restockKey.value
    })
    ElMessage.success('补货成功')
    restockDialog.value = false
    await load()
  } catch { /* handled; key kept for retry */ } finally {
    submitting.value = false
  }
}

async function openMovements(row) {
  current.value = row
  movementDialog.value = true
  movementLoading.value = true
  try {
    const res = await http.get(`/staff/inventory/${row.productId}/movements`, { params: { limit: 100 } })
    movements.value = res.data
  } catch { /* handled */ } finally {
    movementLoading.value = false
  }
}
</script>
