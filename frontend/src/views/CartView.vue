<template>
  <div class="page">
    <div class="page-title">
      <div><h2>购物车</h2><div class="sub">只对勾选的商品计算金额，到店付款自提</div></div>
      <el-button @click="$router.push('/shop')">继续选购</el-button>
    </div>
    <div v-loading="loading" class="card">
      <div v-if="cartSyncFailed" class="sync-warn">购物车暂时无法同步，请重新加载后再结算 <el-button size="small" @click="loadCart">重新加载</el-button></div>
      <el-table :data="cart.items" row-key="id" @selection-change="onSelection">
        <el-table-column type="selection" width="48" />
        <el-table-column label="商品" min-width="280">
          <template #default="{ row }">
            <div class="cart-item">
              <div class="thumb"><img v-if="row.imageUrl" :src="row.imageUrl" :alt="row.name" /><span v-else>{{ row.name.slice(0,1) }}</span></div>
              <div><div class="item-name">{{ row.name }}</div><div class="muted">{{ row.spec || '标准装' }} · {{ row.unit || '件' }}</div>
                <div v-if="row.available <= 0" class="stock-out">暂时缺货，可先移除后结算其他商品</div></div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="单价" width="110"><template #default="{ row }"><span class="amount">¥{{ row.price }}</span></template></el-table-column>
        <el-table-column label="可售" width="90"><template #default="{ row }"><span :class="{ 'stock-out': row.available <= 0 }">{{ row.available }}</span></template></el-table-column>
        <el-table-column label="数量" width="160">
          <template #default="{ row }"><el-input-number v-model="row.qty" :min="1" :max="999" size="small" @change="(value) => changeQty(row, value)" /></template>
        </el-table-column>
        <el-table-column label="小计" width="120"><template #default="{ row }"><span class="amount">¥{{ (Number(row.price) * row.qty).toFixed(2) }}</span></template></el-table-column>
        <el-table-column label="" width="80" fixed="right"><template #default="{ row }"><el-button link type="danger" @click="remove(row)">移除</el-button></template></el-table-column>
      </el-table>
      <el-empty v-if="!loading && cart.items.length === 0" description="购物车还是空的"><el-button type="primary" @click="$router.push('/shop')">去选购商品</el-button></el-empty>
      <div class="cart-footer">
        <div class="muted">已选 <b>{{ selected.length }}</b> 种商品 · 已选金额 <span class="amount total">¥{{ selectedTotal }}</span></div>
        <div style="display:flex;gap:12px;align-items:center;">
          <el-button @click="loadCart">刷新</el-button>
          <el-button class="primary-yellow" size="large" :loading="checkingOut" :disabled="selected.length === 0 || pendingQty > 0 || cartSyncFailed" @click="openConfirm">核对订单</el-button>
        </div>
      </div>
    </div>
    <el-alert v-if="lastShortage.length" type="warning" show-icon :closable="true" style="margin-top:16px;" title="部分商品库存不足，商品仍保留在购物车中">
      <div v-for="s in lastShortage" :key="s.productId">{{ s.name || '商品' }}：需要 {{ s.requested }}，可售 {{ s.available }}</div>
    </el-alert>
    <el-dialog v-model="confirmDialog" title="确认订单" width="560px">
      <div class="confirm-tip">到店付款，取货时请出示订单</div>
      <div class="muted" style="margin-bottom:10px;">取货方式：门店自提 · 到店付款</div>
      <div v-for="row in selected" :key="row.id" class="confirm-row"><span>{{ row.name }} <small class="muted">{{ row.spec }}</small></span><span>× {{ row.qty }}</span><span class="amount">¥{{ (Number(row.price) * row.qty).toFixed(2) }}</span></div>
      <div class="confirm-total">应付金额 <span class="amount">¥{{ selectedTotal }}</span></div>
      <template #footer><el-button @click="confirmDialog = false">返回修改</el-button><el-button class="primary-yellow" :loading="checkingOut" :disabled="pendingQty > 0" @click="checkout">提交订单</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../api'
const router = useRouter()
const loading = ref(false)
const checkingOut = ref(false)
const pendingQty = ref(0)
const cartSyncFailed = ref(false)
const cart = ref({ id: '', items: [], totalAmount: '0.00', totalQty: 0 })
const selected = ref([])
const selectedTotal = ref('0.00')
function recalc() { selectedTotal.value = (selected.value.reduce((sum, item) => sum + Math.round(Number(item.price) * 100) * Number(item.qty || 0), 0) / 100).toFixed(2) }
const checkoutKey = ref('')
const lastShortage = ref([])
const confirmDialog = ref(false)
onMounted(loadCart)
async function loadCart() {
  loading.value = true
  try { const res = await http.get('/cart'); cart.value = res.data; selected.value = []; cartSyncFailed.value = false }
  catch { cartSyncFailed.value = true } finally { loading.value = false }
}
function onSelection(rows) { selected.value = rows; checkoutKey.value = ''; recalc() }
function newKey() { return 'checkout-' + Date.now() + '-' + Math.random().toString(16).slice(2) }
async function changeQty(row, value) {
  if (!value) return
  pendingQty.value++; checkoutKey.value = ''
  try { const res = await http.patch(`/cart/items/${row.id}`, { qty: value, version: row.version }, { skip409: true }); cart.value = res.data; selected.value = [] }
  catch (err) { ElMessage.warning(err.code === 'VERSION_CONFLICT' ? '购物车已变化，已刷新' : '数量修改未确认，已核对最新数量'); await loadCart() }
  finally { pendingQty.value-- }
}
async function remove(row) {
  try { await ElMessageBox.confirm(`移除「${row.name}」？`, '确认', { type: 'warning' }) } catch { return }
  try { const res = await http.delete(`/cart/items/${row.id}`); cart.value = res.data; selected.value = []; checkoutKey.value = ''; ElMessage.success('已移除') } catch { /* handled */ }
}
function openConfirm() { if (selected.value.length) confirmDialog.value = true }
async function checkout() {
  if (!checkoutKey.value) checkoutKey.value = newKey()
  checkingOut.value = true; lastShortage.value = []
  try {
    const items = selected.value.map((row) => ({ cartItemId: String(row.id), version: row.version }))
    await http.post('/orders', { requestKey: checkoutKey.value, items }, { skip409: true })
    ElMessage.success('下单成功，请到店付款取货'); confirmDialog.value = false; checkoutKey.value = ''; await loadCart(); router.push('/orders')
  } catch (err) {
    if (err.code === 'STOCK_SHORTAGE') { lastShortage.value = err.data?.shortages || []; confirmDialog.value = false; ElMessage.warning('部分商品库存不足，已保留在购物车') }
    else if (err.code === 'VERSION_CONFLICT' || err.code === 'IDEMPOTENCY_CONFLICT') { checkoutKey.value = ''; confirmDialog.value = false; await loadCart() }
    else if (err.code === 'VALIDATION_ERROR' || err.code === 'DUPLICATE_ITEM') { checkoutKey.value = '' }
  } finally { checkingOut.value = false }
}
</script>

<style scoped>
.cart-item { display: flex; gap: 12px; align-items: center; }
.thumb { width: 58px; height: 58px; border-radius: 10px; overflow: hidden; background: var(--yellow-soft); display: grid; place-items: center; flex: none; font-weight: 800; }
.thumb img { width: 100%; height: 100%; object-fit: cover; }
.item-name { font-weight: 800; }
.stock-out { color: var(--danger); font-size: 12px; }
.cart-footer { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-top: 18px; padding-top: 16px; border-top: 1px solid var(--line); flex-wrap: wrap; }
.total { font-size: 24px; }
.primary-yellow { background: var(--yellow); border-color: var(--yellow); color: var(--charcoal); font-weight: 800; }
.primary-yellow:hover { background: var(--yellow-deep); border-color: var(--yellow-deep); color: var(--charcoal); }
.sync-warn { background: #FFF3C4; border: 1px solid #EBCB65; border-radius: 10px; padding: 10px 14px; margin-bottom: 14px; display: flex; justify-content: space-between; align-items: center; }
.confirm-tip { background: var(--yellow-soft); border-radius: 10px; padding: 12px 14px; font-weight: 800; margin-bottom: 10px; }
.confirm-row { display: grid; grid-template-columns: 1fr auto auto; gap: 16px; padding: 8px 0; border-bottom: 1px solid var(--line); }
.confirm-total { display: flex; justify-content: flex-end; gap: 12px; align-items: baseline; margin-top: 14px; font-weight: 800; }
.confirm-total .amount { font-size: 24px; }
</style>
