<template>
  <div class="page shop-page">
    <section v-if="!keyword" class="shop-hero">
      <div class="hero-copy">
        <h1>家里常用的，顺手补齐。</h1>
        <p>纸品、清洁和收纳用品，线上下单，到店付款自提。</p>
        <el-button class="hero-btn" @click="scrollToProducts">选购日用品</el-button>
      </div>
      <img class="hero-img" src="/images/home/shop-scene.webp" alt="整洁的家居日用品陈列" />
    </section>

    <div class="category-row">
      <button class="cat-pill" :class="{ on: categoryId === null }" @click="selectCategory(null)">全部</button>
      <button v-for="c in categories" :key="c.id" class="cat-pill" :class="{ on: categoryId === c.id }"
              @click="selectCategory(c.id)">{{ c.name }}</button>
    </div>

    <div class="toolbar product-toolbar" ref="productsAnchor">
      <div class="section-title">日常好物</div>
      <el-input v-model="keyword" clearable placeholder="搜索商品名称或规格" style="width:230px" @keyup.enter="loadProducts" @clear="loadProducts" />
      <el-button @click="loadProducts">搜索</el-button>
      <div class="spacer" />
      <el-checkbox v-model="inStock" label="仅看有货" @change="loadProducts" />
      <el-select v-model="sort" style="width:145px" @change="loadProducts">
        <el-option label="综合排序" value="default" />
        <el-option label="价格从低到高" value="price_asc" />
        <el-option label="价格从高到低" value="price_desc" />
      </el-select>
    </div>

    <div v-loading="loading" class="product-grid">
      <article v-for="p in visibleProducts" :key="p.id" class="product-card">
        <div class="product-photo" @click="openDetail(p)">
          <img v-if="p.imageUrl && !broken[p.id]" :src="p.imageUrl" :alt="p.name" loading="lazy" @error="broken[p.id] = true" />
          <div v-else class="img-fallback">{{ p.name.slice(0, 1) }}</div>
        </div>
        <div class="product-body">
          <div class="product-name" @click="openDetail(p)">{{ p.name }}</div>
          <div class="product-spec">{{ p.spec || p.category?.name }}</div>
          <div class="product-bottom">
            <div class="price">¥{{ p.price }} <small>/ {{ p.unit || '件' }}</small></div>
            <span v-if="p.available <= 0" class="stock-out">暂时缺货</span>
            <span v-else-if="p.available <= 3" class="stock-low">仅剩 {{ p.available }} {{ p.unit || '件' }}</span>
          </div>
          <el-button class="add-btn" :disabled="p.available <= 0" :loading="quickAdding === p.id"
                     @click="quickAdd(p)">{{ p.available > 0 ? '加入购物车' : '暂时缺货' }}</el-button>
        </div>
      </article>
    </div>
    <el-empty v-if="!loading && visibleProducts.length === 0" description="没有找到符合条件的商品">
      <el-button @click="clearFilters">清空筛选</el-button>
    </el-empty>
    <div v-if="visibleCount < products.length" class="load-more">
      <el-button @click="showMore">加载更多商品</el-button>
    </div>

    <el-dialog v-model="dialog" width="760px" @closed="detail = null">
      <div v-if="detail" class="detail-layout" v-loading="detailLoading">
        <div class="detail-photo">
          <img v-if="detail.imageUrl" :src="detail.imageUrl" :alt="detail.name" />
          <div v-else class="img-fallback">{{ detail.name.slice(0, 1) }}</div>
        </div>
        <div class="detail-info">
          <div class="detail-cat">{{ detail.category?.name }}</div>
          <h2>{{ detail.name }}</h2>
          <div class="detail-spec">规格：{{ detail.spec || '标准装' }}</div>
          <div class="price detail-price">¥{{ detail.price }} <small>/ {{ detail.unit || '件' }}</small></div>
          <div class="detail-stock">{{ detail.available > 0 ? `可售 ${detail.available} ${detail.unit || '件'}` : '暂时缺货' }}</div>
          <div class="detail-qty">
            <span>购买数量</span>
            <el-input-number v-model="qty" :min="1" :max="Math.max(1, Math.min(detail.available, 99))" @change="addKey = ''" />
          </div>
          <el-button class="add-btn" size="large" :disabled="detail.available <= 0" :loading="adding"
                     @click="addToCart(detail)">加入购物车</el-button>
        </div>
      </div>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import http from '../api'

const router = useRouter()
const categories = ref([])
const products = ref([])
const categoryId = ref(null)
const keyword = ref('')
const inStock = ref(false)
const sort = ref('default')
const loading = ref(false)
const dialog = ref(false)
const detail = ref(null)
const detailLoading = ref(false)
const adding = ref(false)
const quickAdding = ref(null)
const qty = ref(1)
const addKey = ref('')
const quickKeys = new Map()
const broken = ref({})
const visibleCount = ref(16)
const visibleProducts = ref([])
const productsAnchor = ref(null)

onMounted(async () => { await Promise.all([loadCategories(), loadProducts()]) })

async function loadCategories() {
  try { const res = await http.get('/categories'); categories.value = res.data || [] } catch { /* handled */ }
}
async function loadProducts() {
  loading.value = true; visibleCount.value = 16
  try {
    const res = await http.get('/products', { params: {
      categoryId: categoryId.value || undefined,
      keyword: keyword.value.trim() || undefined,
      inStock: inStock.value ? true : undefined,
      sort: sort.value === 'default' ? undefined : sort.value
    } })
    products.value = res.data || []
    visibleProducts.value = products.value.slice(0, visibleCount.value)
  } catch { /* handled */ } finally { loading.value = false }
}
function selectCategory(id) { categoryId.value = id; loadProducts() }
function showMore() { visibleCount.value += 16; visibleProducts.value = products.value.slice(0, visibleCount.value) }
function clearFilters() { categoryId.value = null; keyword.value = ''; inStock.value = false; sort.value = 'default'; loadProducts() }
function scrollToProducts() { productsAnchor.value?.scrollIntoView({ behavior: 'smooth' }) }
function uuid() { return crypto?.randomUUID ? crypto.randomUUID() : 'v-' + Date.now() + '-' + Math.random().toString(16).slice(2) }

async function openDetail(p) {
  detail.value = p; dialog.value = true; detailLoading.value = true; addKey.value = ''; qty.value = 1
  try {
    const res = await http.get(`/products/${p.id}`); detail.value = res.data
    await http.post(`/products/${p.id}/views`, { viewId: uuid() })
  } catch { /* handled */ } finally { detailLoading.value = false }
}
async function recordAdd(productId, amount, key) { return http.post('/cart/items', { productId, qty: amount, requestKey: key }) }
async function addToCart(p) {
  if (!addKey.value) addKey.value = 'add-' + Date.now() + '-' + Math.random().toString(16).slice(2)
  adding.value = true
  try { await recordAdd(p.id, qty.value, addKey.value); addKey.value = ''; dialog.value = false; ElMessage.success('已加入购物车'); await loadProducts() }
  catch { /* keep key */ } finally { adding.value = false }
}
async function quickAdd(p) {
  quickAdding.value = p.id
  const key = quickKeys.get(p.id) || ('add-' + Date.now() + '-' + Math.random().toString(16).slice(2))
  quickKeys.set(p.id, key)
  try { await recordAdd(p.id, 1, key); quickKeys.delete(p.id); ElMessage.success(`已将「${p.name}」加入购物车`) }
  catch { /* keep key for retry */ } finally { quickAdding.value = null }
}
</script>

<style scoped>
.shop-page { padding-top: 20px; }
.shop-hero { display: grid; grid-template-columns: 1.05fr 1fr; gap: 24px; align-items: center; background: var(--yellow-soft); border-radius: 20px; padding: 26px 30px; margin-bottom: 22px; min-height: 220px; }
.hero-copy h1 { margin: 0 0 12px; font-size: 32px; font-weight: 900; color: var(--charcoal); }
.hero-copy p { margin: 0 0 20px; color: #5B533F; font-size: 15px; line-height: 1.8; }
.hero-btn { background: var(--yellow); border-color: var(--yellow); color: var(--charcoal); font-weight: 800; height: 42px; padding: 0 22px; }
.hero-img { width: 100%; height: 230px; object-fit: cover; border-radius: 16px; }
.category-row { display: flex; flex-wrap: wrap; gap: 10px; margin: 0 0 18px; }
.cat-pill { border: 1px solid var(--line); background: #fff; color: var(--charcoal); border-radius: 999px; padding: 8px 16px; font-size: 14px; cursor: pointer; }
.cat-pill.on { background: var(--charcoal); color: #fff; border-color: var(--charcoal); }
.section-title { font-size: 22px; font-weight: 900; margin-right: 8px; }
.product-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 20px; }
.product-card { background: #fff; border: 1px solid var(--line); border-radius: 16px; overflow: hidden; display: flex; flex-direction: column; transition: transform .18s, box-shadow .18s; }
.product-card:hover { transform: translateY(-3px); box-shadow: 0 14px 34px rgba(31, 35, 40, .12); }
.product-photo { aspect-ratio: 1; background: #F6F1E6; cursor: pointer; overflow: hidden; }
.product-photo img { width: 100%; height: 100%; object-fit: cover; display: block; }
.product-body { padding: 14px 14px 16px; display: flex; flex-direction: column; gap: 8px; flex: 1; }
.product-name { font-size: 17px; font-weight: 800; cursor: pointer; color: var(--charcoal); }
.product-spec { color: var(--muted); font-size: 13px; min-height: 18px; }
.product-bottom { display: flex; justify-content: space-between; align-items: baseline; gap: 6px; }
.price { font-size: 22px; font-weight: 900; color: var(--charcoal); }
.price small { font-size: 12px; color: var(--muted); font-weight: 500; }
.stock-out { color: var(--danger); font-size: 12px; }
.stock-low { color: #A96A00; font-size: 12px; }
.add-btn { width: 100%; background: var(--yellow); border-color: var(--yellow); color: var(--charcoal); font-weight: 800; }
.add-btn:hover { background: var(--yellow-deep); border-color: var(--yellow-deep); color: var(--charcoal); }
.load-more { display: flex; justify-content: center; margin-top: 24px; }
.detail-layout { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
.detail-photo { aspect-ratio: 1; border-radius: 16px; overflow: hidden; background: #F6F1E6; }
.detail-photo img { width: 100%; height: 100%; object-fit: cover; }
.detail-cat { color: var(--muted); font-size: 13px; }
.detail-info h2 { margin: 8px 0; font-size: 26px; }
.detail-spec { color: var(--muted); margin-bottom: 14px; }
.detail-price { font-size: 28px; margin-bottom: 8px; }
.detail-stock { color: var(--muted); margin-bottom: 16px; }
.detail-qty { display: flex; align-items: center; gap: 12px; margin-bottom: 18px; }
@media (max-width: 1080px) { .product-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@media (max-width: 820px) {
  .shop-hero { grid-template-columns: 1fr; padding: 18px; }
  .hero-img { height: 170px; }
  .product-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .section-title { width: 100%; }
  .detail-layout { grid-template-columns: 1fr; }
}
</style>
