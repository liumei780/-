export function fmt(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString('zh-CN', {
      timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false
    })
  } catch { return iso }
}

export function fmtShort(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString('zh-CN', {
      timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false
    })
  } catch { return iso }
}

export function statusLabel(status) {
  return { PENDING: '待结算', COMPLETED: '已完成', CANCELLED: '已取消' }[status] || '状态待更新'
}
export function statusType(status) {
  return { PENDING: 'warning', COMPLETED: 'primary', CANCELLED: 'info' }[status] || 'info'
}
export function eventTypeLabel(type) {
  return { pv: '浏览', fav: '收藏', cart: '加购', buy: '购买' }[type] || '其他'
}
export function sourceLabel(source) {
  return { TIANCHI: '淘宝历史行为', LIVE: '本店行为' }[source] || '其他来源'
}
export function displayName(name) {
  return { buyer_a: '顾客一', buyer_b: '顾客二', clerk: '店员', ops: '数据分析员' }[name] || '店内用户'
}
export function orderNo(id) {
  const s = String(id || '')
  return s.length >= 6 ? s : s.padStart(6, '0')
}
export function beijingDayRangeIso(dates) {
  if (!dates || dates.length !== 2) return { from: undefined, to: undefined }
  const from = new Date(`${dates[0]}T00:00:00+08:00`).toISOString()
  const end = new Date(new Date(`${dates[1]}T00:00:00+08:00`).getTime() + 24 * 60 * 60 * 1000)
  return { from, to: end.toISOString() }
}
export function historyLabel(from, to) {
  if (to === 'PENDING') return '已提交订单'
  if (to === 'COMPLETED') return '已收款并交付'
  if (to === 'CANCELLED') return '已取消订单'
  return statusLabel(to)
}
