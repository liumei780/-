<template>
  <div class="assistant-root">
    <button class="assistant-fab" title="数据AI助手" aria-label="数据AI助手" @click="open = !open">
      <el-icon :size="24"><ChatDotRound /></el-icon>
    </button>
    <transition name="fade">
      <section v-if="open" class="assistant-panel">
        <header class="panel-head">
          <div><b>数据AI助手</b><div class="muted small">当前：{{ sourceLabel(source) }} · {{ rangeText }}</div></div>
          <el-button text circle title="收起" @click="open = false"><el-icon><Close /></el-icon></el-button>
        </header>
        <div class="panel-body">
          <div v-if="!messages.length" class="welcome">
            <h3>想了解什么？</h3>
            <p class="muted">可以直接询问浏览量、加购次数、每日趋势或热门分类。</p>
            <el-button v-for="q in suggestions" :key="q" class="suggest" @click="ask(q)">{{ q }}</el-button>
          </div>
          <div v-for="(m, idx) in messages" :key="idx" :class="['msg', m.role]">
            <div class="bubble">{{ m.text }}</div>
            <div v-if="m.rows && m.rows.length" class="rows">
              <div v-for="(r, i) in m.rows" :key="i" class="row-line">
                <span>{{ rowLabel(m, r) }}</span><b>{{ rowValue(m, r) }}</b>
              </div>
            </div>
            <div v-if="m.meta" class="muted small">{{ m.meta }}</div>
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
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'
import { sourceLabel, eventTypeLabel } from '../format'

const props = defineProps({ source: { type: String, default: 'LIVE' }, rangeText: { type: String, default: '全部日期' }, contextFrom: { type: String, default: '' }, contextTo: { type: String, default: '' }, eventType: { type: String, default: '' }, itemKey: { type: String, default: '' } })
const open = ref(false)
const question = ref('')
const loading = ref(false)
const messages = ref([])
const suggestions = computed(() => ['抽纸被加入购物车多少次？', '抽纸实际售出了多少件？', '购买高峰在哪个时段？'])

watch(() => props.source, () => { /* 仅影响下一次提问范围 */ })

async function ask(q) {
  const text = (q || '').trim()
  if (!text || loading.value) return
  question.value = ''
  messages.value.push({ role: 'user', text })
  loading.value = true
  const askSource = 'LIVE'
  const hasExplicitDate = /\d{4}\s*年|\d{4}-\d{1,2}-\d{1,2}/.test(text)
  try {
    const res = await http.post('/ops/assistant/query', {
      question: text, source: askSource,
      from: hasExplicitDate ? undefined : (props.contextFrom || undefined),
      to: hasExplicitDate ? undefined : (props.contextTo || undefined),
      eventType: props.eventType || undefined,
      itemKey: props.itemKey || undefined
    })
    const d = res.data || {}
    let answer = d.answer || ''
    if (!answer || /behavior_event|TIANCHI|UTC|cursor|tool/i.test(answer)) answer = '暂时无法回答，请稍后重试'
    answer = answer.replace(/\s*\((?:pv|fav|cart|buy)\)/gi, '').replace(/TIANCHI/g, '淘宝历史行为').replace(/LIVE/g, '本店行为').replace(/UTC/g, '北京时间')
    const rows = Array.isArray(d.rows) ? d.rows : []
    const meta = `数据来源：${sourceLabel(askSource)} · 统计时间：${d.asOf ? new Date(d.asOf).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—'}`
    messages.value.push({ role: 'assistant', text: answer, rows, filters: d.filters || {}, tool: d.tool, meta })
  } catch (e) {
    messages.value.push({ role: 'assistant', text: '暂时无法获取结果，可稍后重试', rows: [], meta: '' })
  } finally { loading.value = false }
}
function rowLabel(m, r) {
  if (r.hour !== undefined) return `${String(r.hour).padStart(2, '0')}:00-${String((Number(r.hour) + 1) % 24).padStart(2, '0')}:00`
  if (r.settledLines !== undefined) return `${r.productName || '商品'} · 完成收款 ${r.settledLines} 行 / ${r.soldUnits} 件`
  if (r.soldUnits !== undefined) return `${r.productName || '商品'} · ${r.soldLines || r.settledLines || 1} 行 / ${r.soldUnits} 件`
  if (r.productName && m.tool === 'topProducts') return r.productName
  if (r.date) return `${r.date} ${r.productName ? r.productName + ' ' : ''}${eventTypeLabel(r.eventType)}`
  if (r.eventType && r.count !== undefined) return `${r.productName ? r.productName + ' ' : ''}${eventTypeLabel(r.eventType)}`
  if (r.categoryKey) return `类目 ${r.categoryKey}`
  return '结果'
}
function rowValue(m, r) {
  if (r.salesAmount !== undefined) return `¥${Number(r.salesAmount || 0).toFixed(2)}`
  if (r.hour !== undefined) return `${r.count ?? 0} 次`
  if (r.count !== undefined) return r.productName === '全店' ? `${r.count} 次（全店）` : `${r.count} 次`
  return `${r.soldUnits ?? 0} 件`
}
</script>

<style scoped>
.assistant-root { position: fixed; right: 24px; bottom: 24px; z-index: 60; }
.assistant-fab { width: 52px; height: 52px; border-radius: 50%; border: none; background: var(--yellow); color: var(--charcoal); display: grid; place-items: center; cursor: pointer; box-shadow: 0 10px 28px rgba(31,35,40,.22); }
.assistant-fab:hover { background: var(--yellow-deep); }
.assistant-panel { position: absolute; right: 0; bottom: 64px; width: 420px; max-width: calc(100vw - 32px); height: 540px; max-height: calc(100vh - 110px); background: #fff; border: 1px solid var(--line); border-radius: 18px; box-shadow: 0 22px 60px rgba(31,35,40,.18); display: flex; flex-direction: column; overflow: hidden; }
.panel-head { display: flex; justify-content: space-between; align-items: center; padding: 14px 16px; background: var(--charcoal); color: #fff; }
.panel-head .muted { color: #C9C5BC; }
.panel-body { flex: 1; overflow-y: auto; padding: 14px; display: flex; flex-direction: column; gap: 12px; background: var(--porcelain); }
.welcome h3 { margin: 4px 0 6px; }
.suggest { width: 100%; justify-content: flex-start; margin: 4px 0; white-space: normal; height: auto; padding: 10px 12px; }
.msg .bubble { padding: 10px 12px; border-radius: 12px; line-height: 1.7; font-size: 14px; }
.msg.user { align-self: flex-end; max-width: 85%; }
.msg.user .bubble { background: var(--yellow); color: var(--charcoal); font-weight: 600; }
.msg.assistant .bubble { background: #fff; border: 1px solid var(--line); }
.rows { margin-top: 8px; display: flex; flex-direction: column; gap: 6px; }
.row-line { display: flex; justify-content: space-between; background: #fff; border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; font-size: 13px; }
.small { font-size: 12px; }
.panel-foot { display: flex; gap: 8px; padding: 12px; border-top: 1px solid var(--line); background: #fff; }
.primary-yellow { background: var(--yellow); border-color: var(--yellow); color: var(--charcoal); font-weight: 700; }
@media (max-width: 680px) {
  .assistant-panel { position: fixed; left: 12px; right: 12px; bottom: 72px; width: auto; height: 62vh; }
}
</style>
