<template>
  <section class="card peak-panel">
    <div class="peak-head">
      <div><b>购买高峰分析</b><span class="muted">仅统计购买 · 按北京时间统计</span></div>
      <div class="peak-modes">
        <el-button size="small" :type="mode === 'range' ? 'primary' : ''" @click="setMode('range')">所选期间</el-button>
        <el-button size="small" :type="mode === 'day' ? 'primary' : ''" @click="setMode('day')">选择单日</el-button>
        <el-date-picker v-if="mode === 'day'" v-model="day" type="date" value-format="YYYY-MM-DD" size="small" style="width:140px" :clearable="false" @change="load" />
        <el-button size="small" text @click="showTable = !showTable">{{ showTable ? '查看图表' : '查看数据表' }}</el-button>
      </div>
    </div>
    <div v-if="loading" class="muted" style="padding:18px 0;">正在统计购买高峰…</div>
    <div v-else-if="error" class="peak-error">暂时无法获取购买高峰数据 <el-button size="small" @click="load">重新加载</el-button></div>
    <template v-else-if="data">
      <div v-if="!data.total" class="muted" style="padding:18px 0;">这段时间没有购买记录 <el-button size="small" @click="$emit('switchRange')">更换日期</el-button></div>
      <template v-else>
        <div class="peak-info">
          <div><span class="muted">高峰时间段</span><b>{{ peakText }}</b></div>
          <div><span class="muted">高峰次数</span><b>{{ maxCount.toLocaleString() }} 次</b></div>
          <div><span class="muted">占全部购买记录</span><b>{{ pct }}%</b></div>
          <div><span class="muted">购买记录总数</span><b>{{ data.total.toLocaleString() }} 条</b></div>
          <el-button class="primary-yellow" size="small" @click="openHour(peakHours[0])">查看高峰明细</el-button>
        </div>
        <div v-if="showTable" class="peak-table">
          <div v-for="b in data.buckets" :key="b.hour" class="peak-row" @click="openHour(b.hour)">
            <span>{{ hourLabel(b.hour) }}</span><b>{{ b.count }} 次</b>
            <el-button v-if="b.count" link type="primary">查看记录</el-button>
          </div>
        </div>
        <div v-else class="peak-bars">
          <button v-for="b in data.buckets" :key="b.hour" class="peak-bar-wrap" :class="{ peak: b.count === maxCount && maxCount > 0, selected: hour === b.hour }"
                  :title="`${hourLabel(b.hour)}：${b.count} 次`" :disabled="!b.count" @click="openHour(b.hour)">
            <span v-if="b.count === maxCount && maxCount > 0" class="bar-val">{{ b.count }}</span>
            <span class="peak-bar" :style="{ height: barHeight(b.count) }"></span>
            <span class="bar-axis">{{ b.hour }}</span>
          </button>
        </div>
      </template>
    </template>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const props = defineProps({ source: { type: String, default: 'LIVE' }, start: { type: String, default: '' }, end: { type: String, default: '' } })
const emit = defineEmits(['open-hour', 'switchRange'])
const mode = ref('range')
const day = ref('')
const data = ref(null)
const loading = ref(false)
const error = ref(false)
const showTable = ref(false)
const hour = ref(null)
let seq = 0
const peakHours = computed(() => data.value?.peakHours || [])
const maxCount = computed(() => Math.max(0, ...(data.value?.buckets || []).map(b => b.count)))
const peakText = computed(() => peakHours.value.map(h => hourLabel(h)).join('、'))
const pct = computed(() => data.value?.total ? (maxCount.value * 100 / data.value.total).toFixed(1) : '0.0')
function hourLabel(h) { return `${String(h).padStart(2,'0')}:00–${h === 23 ? '次日 00:00' : String(h+1).padStart(2,'0') + ':00'}` }
function barHeight(c) { return maxCount.value ? Math.max(3, Math.round(c * 100 / maxCount.value)) + '%' : '3%' }
function range() {
  if (mode.value === 'day' && day.value) return { start: day.value, end: day.value }
  return { start: props.start, end: props.end }
}
async function load() {
  const r = range()
  if (!r.start || !r.end) return
  const my = ++seq
  loading.value = true; error.value = false
  try {
    const res = await http.get('/ops/purchase-peaks', { params: { source: props.source, start: r.start, end: r.end } })
    if (my === seq) { data.value = res.data; hour.value = res.data.peakHours?.[0] ?? null }
  } catch { if (my === seq) { error.value = true; data.value = null } }
  finally { if (my === seq) loading.value = false }
}
function setMode(m) { mode.value = m; if (m === 'day') day.value = props.end || props.start; load() }
function openHour(h) { if (h === null || h === undefined) return; hour.value = h; emit('open-hour', { hour: h, ...range(), source: props.source }) }
watch(() => [props.source, props.start, props.end], () => { if (mode.value === 'day' && day.value && day.value !== props.end) day.value = props.end; load() }, { immediate: true })
</script>

<style scoped>
.peak-panel { margin-top: 18px; }
.peak-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 14px; }
.peak-head b { font-size: 18px; margin-right: 10px; }
.peak-modes { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.peak-info { display: grid; grid-template-columns: repeat(4, 1fr) auto; gap: 12px; align-items: center; background: var(--yellow-soft); border-radius: 12px; padding: 14px 16px; margin-bottom: 14px; }
.peak-info > div { display: flex; flex-direction: column; gap: 4px; }
.peak-info b { font-size: 17px; }
.peak-error { padding: 18px 0; color: var(--danger); }
.peak-bars { display: flex; align-items: flex-end; gap: 4px; height: 190px; padding-top: 22px; }
.peak-bar-wrap { flex: 1; height: 100%; background: none; border: none; padding: 0 2px; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; cursor: pointer; position: relative; }
.peak-bar { width: 100%; max-width: 22px; background: #D8D2C6; border-radius: 4px 4px 0 0; display: block; }
.peak-bar-wrap.peak .peak-bar { background: var(--yellow); }
.peak-bar-wrap.selected .peak-bar { outline: 2px solid var(--charcoal); }
.bar-val { font-size: 11px; font-weight: 800; }
.bar-axis { font-size: 11px; color: var(--muted); margin-top: 4px; }
.peak-table { max-height: 260px; overflow-y: auto; }
.peak-row { display: grid; grid-template-columns: 1fr auto auto; gap: 12px; align-items: center; padding: 8px 4px; border-bottom: 1px solid var(--line); }
.primary-yellow { background: var(--yellow); border-color: var(--yellow); color: var(--charcoal); font-weight: 700; }
@media (max-width: 760px) { .peak-info { grid-template-columns: repeat(2, 1fr); } .peak-bars { gap: 1px; } .bar-axis { font-size: 9px; } }
</style>
