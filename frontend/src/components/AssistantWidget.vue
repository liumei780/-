<template>
  <div class="assistant-root">
    <button class="assistant-fab" title="数据AI助手" aria-label="数据AI助手" @click="open = !open">
      <el-icon :size="24"><ChatDotRound /></el-icon>
    </button>
    <transition name="fade">
      <section v-if="open" class="assistant-panel">
        <header class="panel-head">
          <div><b>数据AI助手</b><div class="muted small">当前：本店数据 · {{ rangeText }}</div></div>
          <el-button text circle title="收起" @click="open = false; clearConversation(true)"><el-icon><Close /></el-icon></el-button>
        </header>
        <div class="panel-body">
          <div v-if="!messages.length" class="welcome">
            <h3>想了解什么？</h3>
            <div class="suggest-tabs">
              <button v-for="g in groupNames" :key="g" :class="{ on: activeGroup === g }" @click="selectGroup(g)">{{ g }}</button>
            </div>
            <el-button v-for="q in visibleSuggestions" :key="q" class="suggest" @click="ask(q)">{{ q }}</el-button>
            <el-button link class="shuffle" @click="shuffleSuggestions">换一组</el-button>
          </div>
          <div v-for="(m, idx) in messages" :key="idx" :class="['msg', m.role]">
            <div class="bubble">{{ m.text }}</div>
            <template v-if="m.role === 'assistant'">
              <div v-if="m.rows && m.rows.length > 1" class="detail-toggle">
                <el-button link size="small" @click="m.showRows = !m.showRows">{{ m.showRows ? '收起明细' : `查看明细（${m.rows.length} 行）` }}</el-button>
                <div v-if="m.showRows" class="rows">
                  <div v-for="(r, i) in m.rows" :key="i" class="row-line">
                    <span>{{ rowLabel(m, r) }}</span><b>{{ rowValue(m, r) }}</b>
                  </div>
                </div>
              </div>
              <div v-if="m.followups && m.followups.length" class="followups">
                <el-button v-for="f in m.followups" :key="f" size="small" class="followup" @click="ask(f)">{{ f }}</el-button>
              </div>
              <div v-if="m.meta" class="muted small meta-line">{{ m.meta }}</div>
            </template>
          </div>
          <div v-if="loading" class="muted small">正在查询…</div>
        </div>
        <footer class="panel-foot">
          <el-input v-model="question" placeholder="想了解什么？" @keyup.enter="ask(question)" :disabled="loading" />
          <el-button class="primary-yellow" :loading="loading" @click="ask(question)">发送</el-button>
        </footer>
      </section>
    </transition>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import http from '../api'
import { sourceLabel, eventTypeLabel } from '../format'

const props = defineProps({ source: { type: String, default: 'LIVE' }, rangeText: { type: String, default: '全部日期' }, contextFrom: { type: String, default: '' }, contextTo: { type: String, default: '' }, eventType: { type: String, default: '' }, itemKey: { type: String, default: '' }, categoryKey: { type: String, default: '' }, subjectKey: { type: String, default: '' }, hour: { type: [Number, String], default: null } })
const open = ref(false)
const question = ref('')
const loading = ref(false)
const messages = ref([])
const conversation = ref(null)
const groupNames = ['看商品', '看排行', '看高峰', '看销售']
const activeGroup = ref('看商品')
const groupOffset = ref(0)
const groupQuestions = {
  看商品: ['抽纸被加入购物车多少次？', '有多少人加购了抽纸？', '抽纸被浏览了多少次？', '抽纸被收藏了多少次？', '洗衣液被加入购物车多少次？'],
  看排行: ['加购最多的前三款是什么？', '全店哪天加购最多？', '购买最多的三个商品是什么？', '哪个分类购买最多？', '全店加购多少次？'],
  看高峰: ['抽纸几点加购最多？', '今天购买高峰在哪个时段？', '近7天购买高峰在哪个时段？', '抽纸哪天加购最多？', '抽纸每天加购趋势如何？'],
  看销售: ['抽纸实际卖出了多少件？', '抽纸卖了多少钱？', '抽纸下单购买几次？', '2026年12月1日全店实际卖出多少件？', '销售额最高的前三款商品是什么？']
}
const visibleSuggestions = computed(() => {
  const list = groupQuestions[activeGroup.value] || []
  const start = groupOffset.value % list.length
  return Array.from({ length: Math.min(3, list.length) }, (_, i) => list[(start + i) % list.length])
})
function selectGroup(g) { activeGroup.value = g; groupOffset.value = 0 }
function shuffleSuggestions() { groupOffset.value += 3 }

let requestSeq = 0
function clearConversation(clearMessages = false) {
  requestSeq++
  conversation.value = null
  loading.value = false
  if (clearMessages) messages.value = []
}
// page filters changed -> invalidate in-flight replies and clear old context/followups to avoid stale inheritance
watch(() => [props.contextFrom, props.contextTo, props.eventType, props.itemKey, props.categoryKey, props.subjectKey, props.hour], () => clearConversation(true))
onBeforeUnmount(() => clearConversation(true))

async function ask(q) {
  const text = (q || '').trim()
  if (!text || loading.value) return
  question.value = ''
  messages.value.push({ role: 'user', text })
  const mySeq = ++requestSeq
  loading.value = true
  const hasExplicitDate = /(今天|昨天|前天|近7天|最近7天|近30天|最近30天|近一个月|最近一个月|\d{4}\s*年|\d{4}-\d{1,2}-\d{1,2}|\d{1,2}\s*月\s*\d{1,2}\s*日)/.test(text)
  try {
    const res = await http.post('/ops/assistant/query', {
      question: text, source: 'LIVE',
      from: hasExplicitDate ? undefined : (props.contextFrom || undefined),
      to: hasExplicitDate ? undefined : (props.contextTo || undefined),
      eventType: props.eventType || undefined,
      itemKey: props.itemKey || undefined,
      categoryKey: props.categoryKey || undefined,
      subjectKey: props.subjectKey || undefined,
      hour: props.hour !== null && props.hour !== undefined && props.hour !== '' ? Number(props.hour) : undefined,
      context: conversation.value || undefined
    })
    if (mySeq !== requestSeq) return
    const d = res.data || {}
    const rows = Array.isArray(d.rows) ? d.rows : []
    const clean = s => String(s || '').replace(/\s*\((?:pv|fav|cart|buy)\)/gi, '').replace(/TIANCHI/g, '本店行为').replace(/LIVE/g, '本店行为').replace(/UTC/g, '协调世界时')
    let answer
    if ((d.degraded || d.error) && !rows.length) answer = '暂时无法回答，请稍后重试'
    else if (rows.length && d.engine === 'model') answer = summaryFromRows(d, rows) || clean(d.answer) || '查询完成'
    else if (d.answer) answer = clean(d.answer)
    else if (rows.length) answer = summaryFromRows(d, rows) || '查询完成'
    else answer = '暂时无法回答，请稍后重试'
    if (d.context && typeof d.context === 'object') conversation.value = d.context
    const followups = buildFollowups(d, rows, text)
    const meta = `数据来源：${sourceLabel('LIVE')} · 查询结果来自实时数据库`
    messages.value.push({ role: 'assistant', text: answer, rows, filters: d.filters || {}, tool: d.tool, followups, showRows: false, meta })
  } catch (e) {
    if (mySeq === requestSeq) messages.value.push({ role: 'assistant', text: '暂时无法获取结果，可稍后重试', rows: [], meta: '' })
  } finally { if (mySeq === requestSeq) loading.value = false }
}

function buildFollowups(d, rows, q) {
  const c = d.context || {}
  const type = c.type || ''
  const metric = c.metric || ''
  const verbs = { pv: '浏览', fav: '收藏', cart: '加购', buy: '购买' }
  const verb = verbs[type] || '行为'
  const names = Object.values(c.productNames || {})
  const product = names.length && !(c.productIds || []).some(id => String(id) === String(props.itemKey || '')) ? names[names.length - 1] : (names[0] || '')
  if (d.tool === 'topCategories' || (d.tool === 'topProducts')) return ['前两名差多少？', '全店哪天加购最多？']
  if (d.tool === 'trendByDay') return [product ? '占全店多少？' : '抽纸占全店多少？', product ? `${product}几点${verb}最多？` : '今天购买高峰在哪个时段？']
  if (d.tool === 'purchasePeaks') return [product ? `${product}哪天${verb}最多？` : '全店哪天加购最多？', product ? '占全店多少？' : '抽纸几点加购最多？']
  if (d.tool === 'completedSales') return metric === 'salesAmount' ? ['实际卖出了多少件？', '下单购买几次？'] : ['卖了多少钱？', '下单购买几次？']
  if (metric === 'people') return [`一共${verb}了多少次？`, '全店有多少位顾客加购过商品？']
  if (metric === 'ratio') return ['哪天最多？', '那洗衣液呢？']
  if (metric === 'diff') return ['看看加购前三名？', product ? `${product}几点加购最多？` : '抽纸几点加购最多？']
  if (metric === 'count' && product) {
    const recent = Array.isArray(c.recentProductIds) ? c.recentProductIds : []
    if (type === 'cart' && recent.length > 1) return ['和抽纸差多少？', '看看加购前三名？']
    if (type === 'cart') return ['占全店多少？', product === '抽纸' ? '那洗衣液呢？' : '那抽纸呢？']
    return ['占全店多少？', '哪天最多？']
  }
  if (product) return ['占全店多少？', '哪天最多？']
  return ['加购最多的前三款是什么？', '全店哪天加购最多？']
}

function summaryFromRows(d, rows) {
  const tool = d.tool
  if (tool === 'topCategories') {
    const max = Math.max(...rows.map(r => Number(r.count || 0)))
    const winners = rows.filter(r => Number(r.count || 0) === max).map(r => r.categoryName || `分类 ${r.categoryKey}`)
    return `热门分类：${winners.join('、')}${winners.length > 1 ? '并列第一' : '最多'}，各 ${max} 次。`
  }
  if (tool === 'countByType') return rows.map(r => `${r.productName ? r.productName + ' ' : ''}${eventTypeLabel(r.eventType)} ${r.count}${r.unit === '人' ? ' 人' : ' 次'}`).join('；') + '。'
  if (tool === 'purchasePeaks') {
    const total = rows.reduce((a, r) => a + Number(r.count || 0), 0)
    if (!total) return '统计范围内没有行为记录，无法计算高峰时段。'
    const max = Math.max(...rows.map(r => Number(r.count || 0)))
    const hs = rows.filter(r => Number(r.count || 0) === max).map(r => `${String(r.hour).padStart(2, '0')}:00-${String((Number(r.hour) + 1) % 24).padStart(2, '0')}:00`)
    return `行为合计 ${total} 次；${hs.join('、')}${hs.length > 1 ? '并列高峰' : '高峰'}，各 ${max} 次。`
  }
  if (tool === 'completedSales') return rows.map(r => `${r.productName || '商品'} 完成收款 ${r.settledLines} 行 / ${r.soldUnits} 件 / ¥${Number(r.salesAmount || 0).toFixed(2)}`).join('；') + '。'
  if (tool === 'topProducts') return rows.map(r => `${r.productName || '商品 ' + r.itemKey}（${r.count} 次）`).join('、') + '。'
  if (tool === 'trendByDay') return `逐日趋势共 ${rows.length} 行，按北京时间自然日统计。`
  return ''
}

function rowLabel(m, r) {
  if (r.hour !== undefined) return `${String(r.hour).padStart(2, '0')}:00-${String((Number(r.hour) + 1) % 24).padStart(2, '0')}:00`
  if (r.percentage !== undefined) return `${r.productName || '当前范围'} 占全店`
  if (r.settledLines !== undefined) return `${r.productName || '商品'} · 完成收款 ${r.settledLines} 行 / ${r.soldUnits} 件`
  if (r.soldUnits !== undefined) return `${r.productName || '商品'} · ${r.soldLines || r.settledLines || 1} 行 / ${r.soldUnits} 件`
  if (r.categoryKey) return r.categoryName || `分类 ${r.categoryKey}`
  if (r.date) return `${r.date} ${r.productName ? r.productName + ' ' : ''}${eventTypeLabel(r.eventType)}`
  if (r.eventType && r.count !== undefined) return `${r.productName ? r.productName + ' ' : ''}${eventTypeLabel(r.eventType)}`
  if (r.productName && r.count !== undefined) return r.productName
  return '结果'
}
function rowValue(m, r) {
  if (r.percentage !== undefined) return `${Number(r.percentage).toFixed(2)}%`
  if (r.salesAmount !== undefined) return `¥${Number(r.salesAmount || 0).toFixed(2)}`
  if (r.hour !== undefined) return `${r.count ?? 0} 次`
  if (r.count !== undefined) return `${r.count} ${r.unit || '次'}`
  return `${r.soldUnits ?? 0} 件`
}
</script>

<style scoped>
.assistant-root { position: fixed; right: 24px; bottom: 24px; z-index: 60; }
.assistant-fab { width: 52px; height: 52px; border-radius: 50%; border: none; background: var(--yellow); color: var(--charcoal); display: grid; place-items: center; cursor: pointer; box-shadow: 0 10px 28px rgba(31,35,40,.22); }
.assistant-fab:hover { background: var(--yellow-deep); }
.assistant-panel { position: absolute; right: 0; bottom: 64px; width: 440px; max-width: calc(100vw - 32px); height: 580px; max-height: calc(100vh - 110px); background: #fff; border: 1px solid var(--line); border-radius: 18px; box-shadow: 0 22px 60px rgba(31,35,40,.18); display: flex; flex-direction: column; overflow: hidden; }
.panel-head { display: flex; justify-content: space-between; align-items: center; padding: 14px 16px; background: var(--charcoal); color: #fff; }
.panel-head .muted { color: #C9C5BC; }
.panel-body { flex: 1; overflow-y: auto; padding: 14px; display: flex; flex-direction: column; gap: 12px; background: var(--porcelain); }
.welcome h3 { margin: 4px 0 8px; }
.suggest-tabs { display: flex; gap: 6px; margin-bottom: 8px; flex-wrap: wrap; }
.suggest-tabs button { border: 1px solid var(--line); background: #fff; border-radius: 20px; padding: 5px 12px; cursor: pointer; font-family: inherit; font-size: 13px; }
.suggest-tabs button.on { background: var(--charcoal); color: #fff; border-color: var(--charcoal); }
.suggest { width: 100%; justify-content: flex-start; margin: 4px 0; white-space: normal; height: auto; padding: 10px 12px; }
.shuffle { margin-top: 4px; }
.msg .bubble { padding: 10px 12px; border-radius: 12px; line-height: 1.7; font-size: 14px; white-space: pre-line; }
.msg.user { align-self: flex-end; max-width: 85%; }
.msg.user .bubble { background: var(--yellow); color: var(--charcoal); font-weight: 600; }
.msg.assistant .bubble { background: #fff; border: 1px solid var(--line); }
.rows { margin-top: 6px; display: flex; flex-direction: column; gap: 6px; }
.row-line { display: flex; justify-content: space-between; background: #fff; border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; font-size: 13px; gap: 10px; }
.detail-toggle { margin-top: 4px; }
.followups { margin-top: 6px; display: flex; flex-wrap: wrap; gap: 6px; }
.followup { background: var(--yellow-soft); border-color: var(--yellow-deep); color: var(--charcoal); }
.meta-line { margin-top: 4px; }
.small { font-size: 12px; }
.panel-foot { display: flex; gap: 8px; padding: 12px; border-top: 1px solid var(--line); background: #fff; }
.primary-yellow { background: var(--yellow); border-color: var(--yellow); color: var(--charcoal); font-weight: 700; }
@media (max-width: 680px) {
  .assistant-panel { position: fixed; left: 12px; right: 12px; bottom: 72px; width: auto; height: 65vh; }
}
</style>
