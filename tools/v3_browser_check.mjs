import puppeteer from 'puppeteer-core'
import fs from 'node:fs'

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const BASE = process.env.V3_BASE || 'http://127.0.0.1:55373'
const API = `${BASE}/api/v1`
const OUT = 'docs/evidence-v3/browser'
fs.mkdirSync(OUT, { recursive: true })
const report = []
const checks = []
const log = (k, v) => { checks.push({ k, v }); console.log(k, JSON.stringify(v)) }
const sleep = ms => new Promise(r => setTimeout(r, ms))

async function apiToken(name) {
  const r = await fetch(`${API}/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ loginName: name, password: 'Passw0rd!' }) })
  return (await r.json()).data
}
async function apiGet(path, token) {
  const r = await fetch(`${API}${path}`, { headers: { Authorization: 'Bearer ' + token } })
  return await r.json()
}

const browser = await puppeteer.launch({ executablePath: CHROME, headless: 'new', args: ['--no-sandbox', '--disable-gpu', '--force-device-scale-factor=1'], defaultViewport: { width: 1440, height: 900 } })
const page = await browser.newPage()
const pageErrors = []
page.on('pageerror', e => pageErrors.push(e.message))
const shot = async name => page.screenshot({ path: `${OUT}/${name}.png`, fullPage: false })
const bodyText = () => page.evaluate(() => document.body.innerText)
async function loginUi(name, expectPath) {
  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle0' })
  await page.evaluate(() => localStorage.clear())
  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle0' })
  const prefill = await page.evaluate(() => [...document.querySelectorAll('input')].map(i => i.value))
  await page.type('input[autocomplete="username"]', name)
  await page.type('input[autocomplete="current-password"]', 'Passw0rd!')
  await Promise.all([page.waitForFunction(p => location.pathname === p, { timeout: 15000 }, expectPath), page.click('button[type="submit"]')])
  await sleep(500)
  return prefill
}

// 1 login page
await page.goto(`${BASE}/login`, { waitUntil: 'networkidle0' })
const loginInfo = await page.evaluate(() => ({
  prefill: [...document.querySelectorAll('input')].map(i => i.value),
  text: document.body.innerText,
  overflow: document.documentElement.scrollWidth > window.innerWidth + 1
}))
log('login', { prefillEmpty: loginInfo.prefill.every(v => !v), noDemoText: !/Passw0rd|buyer_a|demo/i.test(loginInfo.text), overflow: loginInfo.overflow })
await shot('login')

// 2 buyer orders pagination > 50
const btok = await apiToken('buyer_a')
const buyerAll = await apiGet('/orders?page=0&limit=20', btok.token)
log('buyer_api_first_page', { total: buyerAll.data.totalCount, rows: buyerAll.data.items.length, hasNextCursor: !!buyerAll.data.nextCursor })
await loginUi('buyer_a', '/shop')
await page.goto(`${BASE}/orders`, { waitUntil: 'networkidle0' }); await sleep(400)
let orderText = await bodyText()
let rows1 = await page.$$eval('.el-table__body tbody tr', trs => trs.map(t => t.innerText.slice(0, 60)))
const buyerTotalShown = /共\s*(\d+)\s*笔订单/.exec(orderText)?.[1]
log('buyer_orders_first', { totalShown: buyerTotalShown, rows: rows1.length, pager: await page.$('.el-pagination') !== null })
const page2 = await page.$('.el-pager li:nth-child(2)')
if (page2) { await page2.click(); await sleep(600) }
let rows2 = await page.$$eval('.el-table__body tbody tr', trs => trs.map(t => t.innerText.slice(0, 60)))
log('buyer_orders_page2', { url: page.url(), rows: rows2.length, changed: JSON.stringify(rows1) !== JSON.stringify(rows2) })
await page.reload({ waitUntil: 'networkidle0' }); await sleep(400)
let rows2r = await page.$$eval('.el-table__body tbody tr', trs => trs.map(t => t.innerText.slice(0, 60)))
log('buyer_orders_page2_reload', { url: page.url(), sameRows: JSON.stringify(rows2) === JSON.stringify(rows2r) })
await shot('buyer-orders-page2')
await page.setViewport({ width: 390, height: 844 }); await sleep(300)
log('buyer_orders_390', { overflow: await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1) })
await page.setViewport({ width: 1440, height: 900 })

// 3 clerk workbench paging + records/receipts
await loginUi('clerk', '/staff/orders')
await page.waitForFunction(() => /共\s*[1-9]\d*\s*笔订单/.test(document.body.innerText), { timeout: 15000 }).catch(() => {})
await sleep(600)
orderText = await bodyText()
const staffTotal = /共\s*(\d+)\s*笔订单/.exec(orderText)?.[1]
log('staff_workbench', { totalShown: staffTotal, hasPager: await page.$('.el-pagination') !== null, rows: (await page.$$('.el-table__body tbody tr')).length })
await shot('staff-orders')
// receipts day: derive busy previous day dynamically from API
const ctok = await apiToken('clerk')
const summary = (await apiGet('/staff/orders/summary', ctok.token)).data
const today = summary.todayDate
// pick a day from history busy: use 2026-12-01 if dataset has, else fallback today-10
let historicalDay = null
for (const d of ['2026-12-01', '2026-12-08', '2026-11-30']) {
  const r = (await apiGet(`/staff/orders/receipts?day=${d}&page=0&limit=20`, ctok.token)).data
  if (r.dayCount > 40) { historicalDay = d; break }
}
if (!historicalDay) historicalDay = today
const hist = (await apiGet(`/staff/orders/receipts?day=${historicalDay}&page=0&limit=20`, ctok.token)).data
log('receipts_hist_api', { day: historicalDay, total: hist.totalCount, dayCount: hist.dayCount, dayAmount: hist.dayAmount, matchedAmount: hist.matchedAmount })
await page.goto(`${BASE}/staff/orders/receipts?day=${historicalDay}`, { waitUntil: 'networkidle0' }); await sleep(700)
let rt = await bodyText()
log('receipts_hist_ui', { hasWholeDay: rt.includes('整日'), rows: (await page.$$('.receipt-row')).length, hasPage2: await page.$('.el-pager li:nth-child(2)') !== null, histDayTextNotToday: !rt.includes('今日实收明细') })
const nextBtn = await page.$('.btn-next')
if (nextBtn) { await nextBtn.click(); await sleep(700) }
let rt2 = await bodyText()
const histPage2 = (await apiGet(`/staff/orders/receipts?day=${historicalDay}&page=1&limit=20`, ctok.token)).data
log('receipts_page2', { url: page.url(), rows: (await page.$$('.receipt-row')).length, emptyMsg: rt2.includes('没有符合条件的收款记录'), matchesApi: (await page.$$('.receipt-row')).length === histPage2.items.length })
await shot('receipts-hist-page2')
// switch date via picker to today (must reset to page 1 and show rows)
const dayInput = await page.$('.day-picker input')
if (dayInput) {
  await dayInput.click({ clickCount: 3 })
  await page.keyboard.down('Control'); await page.keyboard.press('A'); await page.keyboard.up('Control')
  await page.keyboard.type(today)
  await page.keyboard.press('Enter')
  await sleep(1200)
}
rt = await bodyText()
const todayApi = (await apiGet(`/staff/orders/receipts?day=${today}&page=0&limit=20`, ctok.token)).data
await page.waitForFunction(n => document.querySelectorAll('.receipt-row').length === n, { timeout: 15000 }, todayApi.items.length).catch(() => {})
await sleep(300)
const todayRows = await page.$$('.receipt-row')
const todayFirstText = todayRows.length ? await todayRows[0].evaluate(e => e.innerText) : ''
rt = await bodyText()
log('receipts_date_switch_today', { url: page.url(), rows: todayRows.length, expectedRows: todayApi.items.length, empty: rt.includes('没有符合条件的收款记录'), headlineMatches: rt.includes(`¥${Number(summary.todaySettled).toFixed(2)}`), firstToday: todayFirstText.slice(0, 50) })
await shot('receipts-today-after-switch')
// keyword filter
if (todayRows.length) {
  const orderId = todayApi.items[0].id
  const kw = await page.$('.keyword-input input')
  await kw.click(); await page.keyboard.type(String(orderId).padStart(6, '0'))
  await page.evaluate(() => [...document.querySelectorAll('button')].find(b => b.innerText.trim() === '查询')?.click())
  await page.waitForFunction(() => document.querySelectorAll('.receipt-row').length === 1, { timeout: 15000 }).catch(() => {})
  await sleep(300)
  rt = await bodyText()
  log('receipts_keyword', { orderId, url: page.url(), rows: (await page.$$('.receipt-row')).length, matchedTip: /筛选匹配\s*1\s*笔/.test(rt), dayTotalStillShown: rt.includes(`¥${Number(summary.todaySettled).toFixed(2)}`) })
}

// 4 ops overview charts, cards, hot products, assistant
await loginUi('ops', '/ops')
await sleep(1500)
const firstOverview = await page.evaluate(() => ({
  overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
  canvases: [...document.querySelectorAll('canvas')].map(c => ({ w: c.width, h: c.height })),
  cards: [...document.querySelectorAll('.stat-button')].map(b => b.innerText.replace(/\n/g, ' ')),
  hot: [...document.querySelectorAll('.hot-item')].slice(0, 3).map(e => ({ text: e.innerText.replace(/\n/g, ' '), imgOk: e.querySelector('img')?.complete && e.querySelector('img')?.naturalWidth > 0 })),
  oldCopy: document.body.innerText.includes('淘宝')
}))
log('ops_overview', firstOverview)
await shot('ops-overview')
// select empty day 2026-12-14 then historical 2026-12-01 and verify chart non-empty pixels
async function setOverviewDate(d) {
  const input = await page.$('.date-range input')
  await input.click({ clickCount: 3 }); await sleep(200)
  await page.keyboard.press('Escape')
}
// use API date selection via date-picker: click range input, type start/end if possible; fallback set route query via page goto (refreshable state)
await page.goto(`${BASE}/ops?fromDate=2026-12-14&toDate=2026-12-14`, { waitUntil: 'networkidle0' }); await sleep(1200)
const emptyState = await bodyText()
await page.goto(`${BASE}/ops?fromDate=2026-12-01&toDate=2026-12-01`, { waitUntil: 'networkidle0' }); await sleep(1400)
const single = await page.evaluate(() => {
  const canvas = document.querySelector('.chart-card canvas')
  if (!canvas) return { canvas: false }
  const ctx = canvas.getContext('2d')
  const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data
  let dark = 0
  for (let i = 0; i < data.length; i += 4) if (data[i + 3] > 0 && (data[i] + data[i + 1] + data[i + 2]) < 600) dark++
  return { canvas: true, w: canvas.width, h: canvas.height, darkPixels: dark, cards: [...document.querySelectorAll('.stat-button .stat-value')].map(e => e.innerText) }
})
log('ops_single_day_chart', { emptyHasMessage: emptyState.includes('暂无购物记录'), ...single })
await shot('ops-single-day-2026-12-01')
// mobile
await page.setViewport({ width: 360, height: 800 }); await sleep(400)
log('ops_360', { overflow: await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1) })
await page.setViewport({ width: 1440, height: 900 }); await sleep(300)
// click first behavior card -> events route
const card0 = await page.$('.stat-button')
if (card0) { await card0.click(); await sleep(1200) }
const eventsInfo = await page.evaluate(() => ({
  url: location.href,
  totalText: [...document.querySelectorAll('.filter-tags .muted')].map(e => e.innerText).join(' '),
  rows: document.querySelectorAll('.el-table__body tbody tr').length,
  firstProduct: document.querySelector('.event-product b')?.innerText,
  firstImgOk: (() => { const i = document.querySelector('.event-product img'); return !!(i && i.complete && i.naturalWidth > 0) })(),
  numericProductOnly: /^\d+$/.test(document.querySelector('.event-product b')?.innerText || '')
}))
log('ops_card_to_events', eventsInfo)
await shot('ops-events-from-card')
await page.reload({ waitUntil: 'networkidle0' }); await sleep(800)
log('ops_events_refresh_preserved', await page.evaluate(() => ({ url: location.href, rows: document.querySelectorAll('.el-table__body tbody tr').length })))
// hot product click
await page.goto(`${BASE}/ops`, { waitUntil: 'networkidle0' }); await sleep(1500)
const hot = await page.$('.hot-item')
if (hot) { await hot.click(); await sleep(1200) }
log('ops_hot_product_click', await page.evaluate(() => ({ url: location.href, tag: [...document.querySelectorAll('.filter-tags .el-tag')].map(e => e.innerText) })))

// assistant tests
await page.goto(`${BASE}/ops`, { waitUntil: 'networkidle0' }); await sleep(1500)
await page.click('.assistant-fab'); await sleep(300)
async function ask(text) {
  const before = await page.$$eval('.msg.assistant .bubble', els => els.length)
  const input = await page.$('.panel-foot input')
  await input.click({ clickCount: 3 }); await page.keyboard.type(text)
  const buttons = await page.$$('.panel-foot button')
  await buttons[buttons.length - 1].click()
  await page.waitForFunction(n => document.querySelectorAll('.msg.assistant .bubble').length > n, { timeout: 15000 }, before)
  await sleep(300)
  return await page.$$eval('.msg.assistant .bubble', els => els[els.length - 1].innerText)
}
const a1 = await ask('抽纸被加入购物车多少次？')
const a2 = await ask('2026年12月1日咖啡加购多少次？')
const a3 = await ask('2026年12月1日抽纸和洗衣液分别加购几次？')
const a4 = await ask('2026年12月1日抽纸实际售出了多少件？')
log('assistant_inherit_date', { text: a1, asksForDate: a1.includes('请提供统计时间'), hasProduct: a1.includes('抽纸'), hasAllStore: a1.includes('全店') })
log('assistant_unknown_product', { text: a2, notFound: a2.includes('未找到'), mentionsAllStoreCount: /\d+\s*次/.test(a2) })
log('assistant_multi_product', { text: a3, both: a3.includes('抽纸') && a3.includes('洗衣液') })
log('assistant_sales', { text: a4, completed: a4.includes('完成收款'), hasUnits: /件/.test(a4), hasMoney: /元/.test(a4), separateBuy: a4.includes('下单购买行为') })
await shot('ops-assistant-answers')

// 4b regression: direct events tab preserves date/refresh/back; structured assistant context/hour/category/user/unknown
await page.goto(`${BASE}/ops?fromDate=2026-12-01&toDate=2026-12-01`, { waitUntil: 'networkidle0' }); await sleep(1000)
await page.evaluate(() => [...document.querySelectorAll('.ops-tab')].find(b => b.innerText.trim() === '行为明细')?.click()); await sleep(1200)
const tabUrl = page.url()
const tabRowsBefore = await page.$$eval('.el-table__body tbody tr', els => els.length)
await page.reload({ waitUntil: 'networkidle0' }); await sleep(1200)
const tabAfterReload = { url: page.url(), rows: await page.$$eval('.el-table__body tbody tr', els => els.length), hasDate: page.url().includes('fromDate=2026-12-01') }
log('events_tab_date_preserved', { urlAfterClick: tabUrl, hasDateOnClick: tabUrl.includes('fromDate=2026-12-01'), rowsBefore: tabRowsBefore, ...tabAfterReload })
await page.goBack({ waitUntil: 'networkidle0' }).catch(() => {}); await sleep(500)
// structured filters on events page, assistant asks without explicit date/type/filters
await page.goto(`${BASE}/ops?tab=events&fromDate=2026-12-01&toDate=2026-12-01&eventType=buy&hour=19&categoryKey=1&subjectKey=1`, { waitUntil: 'networkidle0' }); await sleep(1000)
await page.click('.assistant-fab'); await sleep(300)
const a5 = await ask('购买多少次？')
log('assistant_context_hour_category_user', { text: a5, hasHour: a5.includes('19 时'), hasCategory: a5.includes('纸品'), hasUser: a5.includes('用户：1') || a5.includes('用户 1') })
await page.goto(`${BASE}/ops?tab=events&fromDate=2026-12-01&toDate=2026-12-01&eventType=cart&itemKey=1`, { waitUntil: 'networkidle0' }); await sleep(1000)
if (!(await page.$('.assistant-panel'))) { await page.click('.assistant-fab'); await sleep(300) }
const a6 = await ask('咖啡加购多少次？')
const a7 = await ask('抽纸和咖啡分别加购多少次？')
log('assistant_page_product_not_replacing_unknown', { unknown: a6, unknownNotReplaced: a6.includes('未找到') && !a6.includes('抽纸加购'), mixed: a7, mixedMentionsBoth: a7.includes('抽纸') && a7.includes('咖啡') })
await page.goto(`${BASE}/ops?tab=events&fromDate=2026-12-01&toDate=2026-12-01`, { waitUntil: 'networkidle0' }); await sleep(800)
if (!(await page.$('.assistant-panel'))) { await page.click('.assistant-fab'); await sleep(300) }
const a8 = await ask('2026年12月1日哪个分类购买最多？')
const a9 = await ask('2026年12月14日哪个时段购买最多？')
log('assistant_category_name_and_empty_peak', { category: a8, hasChineseCategory: /纸品|清洁用品|收纳用品/.test(a8) && !/类目 1|分类 1/.test(a8), empty: a9, noFakePeak: a9.includes('没有') && !a9.includes('00:00-01:00') })

// 5 mobile page checks for records/workbench/ops events
await page.setViewport({ width: 390, height: 844 }); await sleep(300)
for (const [name, url] of [['staff-390', '/staff/orders'], ['receipts-390', `/staff/orders/receipts?day=${today}`], ['ops-events-390', '/ops?tab=events']]) {
  await page.goto(BASE + url, { waitUntil: 'networkidle0' }); await sleep(900)
  log('overflow_' + name, await page.evaluate(() => ({ overflow: document.documentElement.scrollWidth > window.innerWidth + 1, sw: document.documentElement.scrollWidth, iw: window.innerWidth })))
  await shot(name)
}
log('page_errors', pageErrors)
fs.writeFileSync(`${OUT}/browser-v3.json`, JSON.stringify({ checks, pageErrors }, null, 2))
await browser.close()
