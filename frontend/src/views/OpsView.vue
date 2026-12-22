<template>
  <div class="page ops-page">
    <div class="page-title">
      <div><h2>数据分析中心</h2><div class="sub">查看本店顾客浏览、收藏、加购与购买行为</div></div>
      <div class="muted">{{ lastUpdatedText }}</div>
    </div>
    <div class="ops-tabs">
      <button v-for="t in tabs" :key="t.key" :class="['ops-tab', { on: tab === t.key }]" @click="switchTab(t.key)">{{ t.label }}</button>
    </div>

    <section v-show="tab === 'overview'">
      <div class="toolbar">
        <el-date-picker v-model="query.dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" class="date-range" @change="onOverviewFilter" />
        <el-select v-model="query.topK" style="width:115px" @change="onOverviewFilter">
          <el-option label="前 5 名" :value="5" /><el-option label="前 10 名" :value="10" /><el-option label="前 20 名" :value="20" />
        </el-select>
        <div class="spacer" />
        <el-button :loading="overviewLoading" @click="loadOverview">重新加载</el-button>
      </div>
      <div v-if="overviewError" class="card error-card">{{ overviewError }} <el-button size="small" @click="loadOverview">重试</el-button></div>
      <div v-loading="overviewLoading" class="grid grid-4 stat-grid">
        <button v-for="card in statCards" :key="card.type" class="card stat-card stat-button" @click="openEvents({ eventType: card.type })">
          <div class="stat-label">{{ card.label }}</div>
          <div class="stat-value">{{ typeCount(card.type).toLocaleString() }}</div>
          <div class="stat-hint">{{ card.hint }} · 查看明细 →</div>
        </button>
      </div>
      <div v-if="!overviewLoading && overview && isEmptyOverview" class="card empty-card">
        <div>所选日期暂无购物记录</div>
        <el-button @click="resetOverviewRange">查看默认近 30 天</el-button>
      </div>
      <div v-show="overviewLoading || !overview || !isEmptyOverview" class="grid overview-grid">
        <div class="card chart-card">
          <div class="card-head">
            <div><b>每日购物行为</b><span class="muted head-range">{{ rangeText }}</span></div>
            <el-select v-model="chartType" size="small" style="width:112px">
              <el-option label="全部行为" value="" /><el-option label="浏览" value="pv" /><el-option label="收藏" value="fav" /><el-option label="加购" value="cart" /><el-option label="购买" value="buy" />
            </el-select>
          </div>
          <div ref="trendRef" class="chart"></div>
        </div>
        <div class="card">
          <div class="card-head"><b>热门分类</b><span class="muted">点击分类查看明细</span></div>
          <div ref="catRef" class="chart"></div>
        </div>
      </div>
      <div class="card hot-card" v-loading="productsLoading" v-show="tab === 'overview'">
        <div class="card-head">
          <b>热门商品</b>
          <el-select v-model="productType" size="small" style="width:120px" @change="loadTopProducts">
            <el-option label="全部行为" value="" /><el-option label="浏览" value="pv" /><el-option label="收藏" value="fav" /><el-option label="加购" value="cart" /><el-option label="购买" value="buy" />
          </el-select>
        </div>
        <div v-if="topProducts.length" class="hot-grid">
          <button v-for="p in topProducts" :key="p.id" class="hot-item" @click="openEvents({ itemKey: String(p.id), eventType: productType || undefined })">
            <img v-if="p.imageUrl" :src="p.imageUrl" :alt="p.name" />
            <div class="hot-info"><b>{{ p.name }}</b><span class="muted">{{ p.spec }} · {{ p.unit }}</span><span class="muted">{{ p.categoryName }}</span></div>
            <div class="hot-count"><b>{{ Number(p.count || 0).toLocaleString() }}</b><span class="muted">次行为</span><span class="muted">购买 {{ p.buyCount }}</span></div>
          </button>
        </div>
        <el-empty v-else-if="!productsLoading" description="所选日期暂无商品行为" :image-size="60" />
      </div>
      <PurchasePeakPanel :source="'LIVE'" :start="overviewStart" :end="overviewEnd" @open-hour="onOpenHour" @switch-range="switchTab('overview')" />
    </section>

    <section v-if="tab === 'events'">
      <div class="toolbar">
        <el-input v-model="eventQuery.subjectKey" placeholder="用户编号（可选）" clearable style="width:150px" @keyup.enter="applyEventFilter" @clear="applyEventFilter" />
        <el-select v-model="eventQuery.itemKey" clearable filterable placeholder="全部商品" style="width:150px" @change="applyEventFilter">
          <el-option v-for="p in products" :key="p.id" :label="p.name" :value="String(p.id)" />
        </el-select>
        <el-select v-model="eventQuery.categoryKey" clearable placeholder="全部分类" style="width:130px" @change="applyEventFilter">
          <el-option v-for="c in categories" :key="c.id" :label="c.name" :value="String(c.id)" />
        </el-select>
        <el-select v-model="eventQuery.eventType" clearable placeholder="全部行为" style="width:110px" @change="applyEventFilter">
          <el-option label="浏览" value="pv" /><el-option label="收藏" value="fav" /><el-option label="加购" value="cart" /><el-option label="购买" value="buy" />
        </el-select>
        <el-date-picker v-model="eventQuery.dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" class="date-range" @change="applyEventFilter" />
        <el-button @click="applyEventFilter">查询</el-button>
        <el-button @click="clearEventFilter">清空筛选</el-button>
      </div>
      <div class="filter-tags">
        <el-tag v-if="eventQuery.eventType" closable @close="removeFilter('eventType')">行为：{{ eventTypeLabel(eventQuery.eventType) }}</el-tag>
        <el-tag v-if="eventQuery.hour !== null && eventQuery.hour !== undefined" closable @close="removeFilter('hour')">小时：{{ String(eventQuery.hour).padStart(2, '0') }} 时</el-tag>
        <el-tag v-if="eventQuery.itemKey" closable @close="removeFilter('itemKey')">商品：{{ productName(eventQuery.itemKey) }}</el-tag>
        <el-tag v-if="eventQuery.categoryKey" closable @close="removeFilter('categoryKey')">分类：{{ categoryText(eventQuery.categoryKey) }}</el-tag>
        <span class="muted">共 {{ eventsTotal }} 条匹配记录</span>
      </div>
      <div class="card table-card" v-loading="eventsLoading">
        <el-table :data="events" size="small" row-key="id">
          <el-table-column label="发生时间" min-width="170"><template #default="{ row }">{{ fmt(row.eventAt) }}</template></el-table-column>
          <el-table-column label="顾客" min-width="100"><template #default="{ row }">{{ maskUser(row.subjectKey) }}</template></el-table-column>
          <el-table-column label="商品" min-width="230">
            <template #default="{ row }">
              <div class="event-product"><img v-if="productOf(row.itemKey)?.imageUrl" :src="productOf(row.itemKey).imageUrl" :alt="productOf(row.itemKey).name" /><div><b>{{ productName(row.itemKey) }}</b><span class="muted">{{ productOf(row.itemKey)?.spec }}</span></div></div>
            </template>
          </el-table-column>
          <el-table-column label="分类" min-width="100"><template #default="{ row }">{{ categoryText(row.categoryKey) }}</template></el-table-column>
          <el-table-column label="行为" width="80"><template #default="{ row }"><el-tag size="small" effect="plain">{{ eventTypeLabel(row.eventType) }}</el-tag></template></el-table-column>
        </el-table>
        <el-empty v-if="!eventsLoading && events.length === 0" description="没有符合条件的记录"><el-button @click="clearEventFilter">清空筛选</el-button></el-empty>
        <div class="more-row">
          <el-button v-if="nextCursor" :loading="eventsLoading" @click="loadEvents(false)">加载更多</el-button>
          <span v-else-if="events.length" class="muted">已显示全部记录</span>
        </div>
      </div>
    </section>

    <AssistantWidget :source="'LIVE'" :range-text="assistantRange" :context-from="assistantFrom" :context-to="assistantTo" :event-type="assistantEventType" :item-key="assistantItemKey" :category-key="assistantCategoryKey" :subject-key="assistantSubjectKey" :hour="assistantHour" />
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import * as echarts from 'echarts'
import http from '../api'
import { fmt, eventTypeLabel, beijingDayRangeIso } from '../format'
import AssistantWidget from '../components/AssistantWidget.vue'
import PurchasePeakPanel from '../components/PurchasePeakPanel.vue'

const route = useRoute(); const router = useRouter()
const tabs = [{ key: 'overview', label: '数据概览' }, { key: 'events', label: '行为明细' }]
const tab = ref('overview')
const categories = ref([])
const products = ref([])
const query = reactive({ source: 'LIVE', dates: [], topK: 10 })
const overview = ref(null)
const overviewLoading = ref(false)
const overviewError = ref('')
const productType = ref('')
const topProducts = ref([])
const productsLoading = ref(false)
const chartType = ref('')
const trendRef = ref(null), catRef = ref(null)
let trendChart = null, catChart = null
let catClickBound = false
const eventQuery = reactive({ source: 'LIVE', subjectKey: '', categoryKey: '', itemKey: '', dates: [], eventType: '', hour: null })
const events = ref([]), nextCursor = ref(null), eventsTotal = ref(0), eventsLoading = ref(false)
let overviewSeq = 0, eventsSeq = 0

const statCards = [
  { type: 'pv', label: '浏览次数', hint: '商品详情浏览次数' },
  { type: 'fav', label: '收藏次数', hint: '收藏事件次数' },
  { type: 'cart', label: '加购次数', hint: '加入购物车事件' },
  { type: 'buy', label: '购买次数', hint: '按下单商品种类，与售出件数不同' }
]
const typeCount = t => Number(overview.value?.eventTypeCounts?.[t] || 0)
const isEmptyOverview = computed(() => ['pv', 'fav', 'cart', 'buy'].every(t => typeCount(t) === 0))
const overviewStart = computed(() => {
  const r = overview.value?.range; if (!r?.from) return ''
  return bjDate(r.from)
})
const overviewEnd = computed(() => {
  const r = overview.value?.range; if (!r?.to) return ''
  return bjDate(new Date(new Date(r.to).getTime() - 1000).toISOString())
})
const rangeText = computed(() => {
  if (!overviewStart.value) return ''
  return overviewStart.value === overviewEnd.value ? overviewStart.value : `${overviewStart.value} 至 ${overviewEnd.value}`
})
const lastUpdatedText = computed(() => overview.value?.asOf ? `更新于 ${fmt(overview.value.asOf)}` : '')
const assistantRange = computed(() => tab.value === 'overview' && rangeText.value ? rangeText.value : (eventQuery.dates?.length === 2 ? `${eventQuery.dates[0]} 至 ${eventQuery.dates[1]}` : '全部日期'))
const assistantFrom = computed(() => {
  if (tab.value !== 'overview' && eventQuery.dates?.length === 2) return beijingDayRangeIso(eventQuery.dates).from
  return overview.value?.range?.from
})
const assistantTo = computed(() => {
  if (tab.value !== 'overview' && eventQuery.dates?.length === 2) return beijingDayRangeIso(eventQuery.dates).to
  return overview.value?.range?.to
})
const assistantEventType = computed(() => tab.value === 'events' ? (eventQuery.eventType || '') : (chartType.value || ''))
const assistantItemKey = computed(() => tab.value === 'events' ? (eventQuery.itemKey || '') : '')
const assistantCategoryKey = computed(() => tab.value === 'events' ? (eventQuery.categoryKey || '') : '')
const assistantSubjectKey = computed(() => tab.value === 'events' ? (eventQuery.subjectKey || '') : '')
const assistantHour = computed(() => tab.value === 'events' ? eventQuery.hour : null)

function bjDate(iso) {
  try {
    const parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date(iso))
    const m = Object.fromEntries(parts.map(p => [p.type, p.value]))
    return `${m.year}-${m.month}-${m.day}`
  } catch { return '' }
}

function readRoute() {
  const q = route.query
  tab.value = q.tab === 'events' ? 'events' : 'overview'
  if (q.fromDate && q.toDate) {
    if (tab.value === 'events') eventQuery.dates = [q.fromDate, q.toDate]
    else query.dates = [q.fromDate, q.toDate]
  }
  if (tab.value === 'events') {
    eventQuery.eventType = q.eventType || ''
    eventQuery.itemKey = q.itemKey || ''
    eventQuery.categoryKey = q.categoryKey || ''
    eventQuery.subjectKey = q.subjectKey || ''
    eventQuery.hour = q.hour !== undefined && q.hour !== '' ? Number(q.hour) : null
  } else {
    productType.value = q.productType || ''
    if (q.topK) query.topK = Number(q.topK) || 10
  }
}
let routeSyncing = false
function writeRoute(push = false) {
  const q = { tab: tab.value }
  if (tab.value === 'overview') {
    if (query.dates?.length === 2) { q.fromDate = query.dates[0]; q.toDate = query.dates[1] }
    if (productType.value) q.productType = productType.value
    if (query.topK !== 10) q.topK = String(query.topK)
  } else {
    if (eventQuery.dates?.length === 2) { q.fromDate = eventQuery.dates[0]; q.toDate = eventQuery.dates[1] }
    if (eventQuery.eventType) q.eventType = eventQuery.eventType
    if (eventQuery.itemKey) q.itemKey = eventQuery.itemKey
    if (eventQuery.categoryKey) q.categoryKey = eventQuery.categoryKey
    if (eventQuery.subjectKey) q.subjectKey = eventQuery.subjectKey
    if (eventQuery.hour !== null && eventQuery.hour !== undefined) q.hour = String(eventQuery.hour)
  }
  const target = { path: route.path, query: q }
  if (router.resolve(target).fullPath !== route.fullPath) {
    routeSyncing = true
    const p = (push ? router.push : router.replace)({ path: route.path, query: q })
    p.catch(() => {}).finally(() => { routeSyncing = false })
  }
}

onMounted(async () => {
  readRoute()
  try {
    const [catRes, prodRes] = await Promise.all([http.get('/ops/categories'), http.get('/ops/products')])
    categories.value = catRes.data || []
    products.value = prodRes.data || []
  } catch { /* handled */ }
  window.addEventListener('resize', resizeCharts)
  if (tab.value === 'events') await loadEvents(true)
  else await loadOverview()
})
watch(() => route.fullPath, () => {
  if (routeSyncing) return
  readRoute()
  if (tab.value === 'events') loadEvents(true)
  else loadOverview()
})
onUnmounted(() => {
  window.removeEventListener('resize', resizeCharts)
  trendChart?.dispose(); catChart?.dispose()
})
function resizeCharts() { trendChart?.resize(); catChart?.resize() }
function switchTab(key) {
  tab.value = key
  if (key === 'events') {
    if (!eventQuery.dates?.length && overviewStart.value) eventQuery.dates = [overviewStart.value, overviewEnd.value]
    writeRoute(true)
    loadEvents(true)
  } else {
    writeRoute(true)
    loadOverview()
  }
}
function onOverviewFilter() { writeRoute(); loadOverview() }
function resetOverviewRange() { query.dates = []; writeRoute(); loadOverview() }
function targetRangeDates() {
  if (query.dates?.length === 2) return [...query.dates]
  if (overviewStart.value) return [overviewStart.value, overviewEnd.value]
  return []
}
function openEvents(patch = {}) {
  eventQuery.dates = patch.dates || targetRangeDates()
  eventQuery.eventType = patch.eventType || ''
  eventQuery.hour = null
  eventQuery.itemKey = patch.itemKey || ''
  eventQuery.categoryKey = patch.categoryKey || ''
  eventQuery.subjectKey = ''
  tab.value = 'events'
  writeRoute(true)
  loadEvents(true)
}
function applyEventFilter() {
  eventQuery.hour = null
  writeRoute()
  loadEvents(true)
}
function removeFilter(key) {
  if (key === 'eventType') eventQuery.eventType = ''
  if (key === 'hour') eventQuery.hour = null
  if (key === 'itemKey') eventQuery.itemKey = ''
  if (key === 'categoryKey') eventQuery.categoryKey = ''
  writeRoute()
  loadEvents(true)
}
function clearEventFilter() {
  eventQuery.subjectKey = ''; eventQuery.categoryKey = ''; eventQuery.itemKey = ''
  eventQuery.dates = []; eventQuery.eventType = ''; eventQuery.hour = null
  writeRoute(); loadEvents(true)
}

async function loadOverview() {
  const mySeq = ++overviewSeq
  overviewLoading.value = true
  overviewError.value = ''
  try {
    const range = beijingDayRangeIso(query.dates)
    const res = await http.get('/ops/overview', { params: { source: 'LIVE', from: range.from, to: range.to, topK: query.topK } })
    if (mySeq !== overviewSeq) return
    overview.value = res.data
    if (!query.dates?.length && res.data?.range?.from && res.data?.range?.to) {
      query.dates = [bjDate(res.data.range.from), bjDate(new Date(new Date(res.data.range.to).getTime() - 1000).toISOString())]
      writeRoute()
    }
    await nextTick()
    renderCharts()
    await loadTopProducts(mySeq)
  } catch (e) { if (mySeq === overviewSeq) overviewError.value = e?.message || '数据加载失败，请重试' } finally { if (mySeq === overviewSeq) overviewLoading.value = false }
}
async function loadTopProducts(expectedSeq) {
  const mySeq = expectedSeq ?? ++overviewSeq
  productsLoading.value = true
  try {
    const r = overview.value?.range
    const res = await http.get('/ops/top-products', { params: { source: 'LIVE', from: r?.from, to: r?.to, eventType: productType.value || undefined, topK: query.topK } })
    if (mySeq !== overviewSeq && expectedSeq !== undefined) return
    topProducts.value = res.data?.rows || []
  } catch { if (mySeq === overviewSeq) topProducts.value = [] } finally { productsLoading.value = false }
}

function renderCharts() {
  if (!trendRef.value || !catRef.value) return
  trendChart = trendChart || echarts.init(trendRef.value)
  catChart = catChart || echarts.init(catRef.value)
  const daily = overview.value?.daily || []
  const dates = daily.map(d => d.date)
  const allTypes = [
    { key: 'pv', name: '浏览', color: '#D9A514' }, { key: 'fav', name: '收藏', color: '#8E8A80' },
    { key: 'cart', name: '加购', color: '#2F5F9E' }, { key: 'buy', name: '购买', color: '#1F2328' }
  ]
  const types = chartType.value ? allTypes.filter(t => t.key === chartType.value) : allTypes
  if (dates.length <= 1) {
    const day = daily[0] || {}
    const vals = types.map(t => Number(day[t.key] || 0))
    trendChart.setOption({
      color: ['#1F2328'],
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: 70, right: 70, top: 16, bottom: 24 },
      xAxis: { type: 'value', minInterval: 1 },
      yAxis: { type: 'category', inverse: true, data: types.map(t => t.name) },
      series: [{ type: 'bar', barWidth: 18, data: vals, itemStyle: { color: params => types[params.dataIndex].color, borderRadius: 6 },
        label: { show: true, position: 'right', formatter: p => Number(p.value).toLocaleString(), fontWeight: 700 } }]
    }, true)
  } else {
    trendChart.setOption({
      color: types.map(t => t.color),
      tooltip: { trigger: 'axis', formatter: p => `${p[0].axisValue}<br/>${p.map(x => `${x.seriesName} ${Number(x.value).toLocaleString()} 次`).join('<br/>')}` },
      legend: { data: types.map(t => t.name), bottom: 0 },
      grid: { left: 54, right: 18, top: 20, bottom: 46 },
      xAxis: { type: 'category', data: dates, boundaryGap: false },
      yAxis: { type: 'value', minInterval: 1 },
      series: types.map(t => ({ name: t.name, type: 'line', smooth: true, showSymbol: dates.length <= 10, data: daily.map(d => Number(d[t.key] || 0)) }))
    }, true)
  }
  trendChart.resize()
  const cats = overview.value?.topCategories || []
  catChart.setOption({
    color: ['#1F2328'],
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, formatter: p => `${p[0].name}<br/>${Number(p[0].value).toLocaleString()} 次` },
    grid: { left: 96, right: 22, top: 16, bottom: 24 },
    xAxis: { type: 'value', minInterval: 1 },
    yAxis: { type: 'category', inverse: true, data: cats.map(c => categoryText(c.categoryKey)) },
    series: [{ type: 'bar', data: cats.map(c => c.count), barWidth: 14, itemStyle: { borderRadius: 6 } }]
  }, true)
  catChart.resize()
  if (!catClickBound) {
    catClickBound = true
    catChart.on('click', params => {
      const c = (overview.value?.topCategories || [])[params.dataIndex]
      if (c) openEvents({ categoryKey: String(c.categoryKey), dates: targetRangeDates() })
    })
  }
}
function categoryText(key) {
  const c = categories.value.find(x => String(x.id) === String(key))
  return c ? c.name : `分类 ${key}`
}
function productOf(key) { return products.value.find(p => String(p.id) === String(key)) }
function productName(key) { return productOf(key)?.name || (key ? `商品 ${key}` : '—') }
function maskUser(s) {
  if (!s) return '—'
  if (s === 'buyer_a') return '顾客一'
  if (s === 'buyer_b') return '顾客二'
  if (s === 'clerk') return '店员'
  if (s === 'ops') return '数据分析员'
  if (s.startsWith('hist_u_')) return `顾客***${s.slice(-2)}`
  return `用户***${String(s).slice(-2)}`
}

function onOpenHour(p) {
  eventQuery.eventType = 'buy'; eventQuery.hour = p.hour
  eventQuery.subjectKey = ''; eventQuery.categoryKey = ''; eventQuery.itemKey = ''
  eventQuery.dates = [p.start, p.end]
  tab.value = 'events'
  writeRoute(true); loadEvents(true)
}
async function loadEvents(reset) {
  const mySeq = ++eventsSeq
  eventsLoading.value = true
  if (reset) { events.value = []; nextCursor.value = null; eventsTotal.value = 0 }
  try {
    const range = beijingDayRangeIso(eventQuery.dates)
    const res = await http.get('/ops/events', { params: {
      source: 'LIVE', subjectKey: eventQuery.subjectKey.trim() || undefined,
      categoryKey: eventQuery.categoryKey || undefined, itemKey: eventQuery.itemKey || undefined,
      from: range.from, to: range.to, eventType: eventQuery.eventType || undefined,
      hour: eventQuery.hour !== null && eventQuery.hour !== undefined ? eventQuery.hour : undefined,
      cursor: reset ? undefined : nextCursor.value || undefined, limit: 20
    } })
    if (mySeq !== eventsSeq) return
    const items = res.data?.items || []
    events.value = reset ? items : [...events.value, ...items]
    nextCursor.value = res.data?.nextCursor || null
    if (res.data?.totalCount !== undefined && res.data?.totalCount !== null) eventsTotal.value = res.data.totalCount
    else eventsTotal.value = events.value.length
  } catch { if (mySeq === eventsSeq) eventsTotal.value = events.value.length } finally { if (mySeq === eventsSeq) eventsLoading.value = false }
}
</script>

<style scoped>
.ops-tabs { display: flex; gap: 8px; margin-bottom: 18px; border-bottom: 1px solid var(--line); }
.ops-tab { background: none; border: none; padding: 10px 16px; font-size: 15px; font-weight: 700; color: var(--muted); cursor: pointer; border-bottom: 3px solid transparent; }
.ops-tab.on { color: var(--charcoal); border-bottom-color: var(--yellow); }
.date-range { width: 260px; max-width: 100%; }
.stat-grid { margin-bottom: 18px; }
.stat-button { text-align: left; cursor: pointer; font-family: inherit; width: 100%; transition: transform .12s ease, box-shadow .12s ease; }
.stat-button:hover { transform: translateY(-2px); box-shadow: 0 8px 22px rgba(31,35,40,.10); border-color: var(--yellow-deep); }
.card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }
.head-range { margin-left: 10px; font-size: 12px; }
.chart { height: 300px; width: 100%; }
.overview-grid { grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) !important; margin-bottom: 18px; }
.chart-card { min-width: 0; }
.error-card { color: #A33A2B; display: flex; align-items: center; gap: 12px; margin-bottom: 14px; }
.empty-card { display: flex; flex-direction: column; align-items: center; gap: 14px; padding: 50px; font-size: 16px; margin-bottom: 18px; }
.hot-card { margin-bottom: 18px; }
.hot-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.hot-item { display: flex; align-items: center; gap: 12px; border: 1px solid var(--line); background: #fff; border-radius: 12px; padding: 10px 12px; cursor: pointer; text-align: left; font-family: inherit; min-width: 0; }
.hot-item:hover { border-color: var(--yellow-deep); background: var(--yellow-soft); }
.hot-item img { width: 46px; height: 46px; border-radius: 10px; object-fit: cover; flex-shrink: 0; }
.hot-info { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1; font-size: 13px; }
.hot-info b { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hot-count { display: flex; flex-direction: column; align-items: flex-end; font-size: 12px; flex-shrink: 0; }
.hot-count b { font-size: 18px; color: var(--charcoal); }
.filter-tags { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 10px; }
.table-card { overflow-x: auto; }
.event-product { display: flex; align-items: center; gap: 8px; min-width: 0; }
.event-product img { width: 36px; height: 36px; border-radius: 8px; object-fit: cover; flex-shrink: 0; }
.event-product > div { display: flex; flex-direction: column; min-width: 0; }
.event-product .muted { font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.more-row { display: flex; justify-content: center; margin-top: 16px; }
@media (max-width: 900px) {
  .overview-grid { grid-template-columns: minmax(0, 1fr) !important; }
  .hot-grid { grid-template-columns: 1fr; }
}
@media (max-width: 680px) {
  .chart { height: 250px; }
  .hot-count { align-items: flex-end; }
}
</style>
