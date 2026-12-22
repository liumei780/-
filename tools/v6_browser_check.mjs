import puppeteer from 'puppeteer-core'
import fs from 'node:fs'
const BASE = 'http://127.0.0.1:55543', OUT = 'docs/evidence-v6'
const sleep = ms => new Promise(r => setTimeout(r, ms))
const log = []
const add = (k, v) => { log.push(k + ' ' + JSON.stringify(v)); console.log(k, JSON.stringify(v)) }
const login = async n => { const r = await fetch(BASE + '/api/v1/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ loginName: n, password: 'Passw0rd!' }) }); return (await r.json()).data }
const ordered = (ans, parts) => {
  const pos = parts.map(x => ans.indexOf(x))
  return pos.every(x => x >= 0) && pos.every((x, i) => i === 0 || x > pos[i - 1])
}
const checks = []
const check = (name, ok, detail) => { checks.push({ name, ok: !!ok, detail }); if (!ok) console.error('CHECK_FAIL', name, JSON.stringify(detail)) }
const b = await puppeteer.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: 'new', args: ['--no-sandbox'], defaultViewport: { width: 1440, height: 1000 } })
try {
  const p = await b.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message))
  const ops = await login('ops'); await p.goto(BASE + '/login', { waitUntil: 'networkidle0' }); await p.evaluate(a => localStorage.setItem('daily-shop-auth', JSON.stringify(a)), ops)
  await p.goto(BASE + '/ops?fromDate=2026-11-22&toDate=2026-12-21', { waitUntil: 'networkidle0' }); await sleep(900)
  await p.click('.assistant-fab'); await sleep(300)
  const latestAssistant = async () => p.evaluate(() => { const els = document.querySelectorAll('.msg.assistant .bubble'); return els.length ? els[els.length - 1].innerText : '' })
  const scrollLatest = async () => { await p.evaluate(() => { const els = document.querySelectorAll('.msg.assistant .bubble'); if (els.length) els[els.length - 1].scrollIntoView({ block: 'center' }) }); await sleep(200) }
  const ask = async q => {
    const before = await p.evaluate(() => document.querySelectorAll('.msg.assistant .bubble').length)
    await p.click('.panel-foot input'); await p.keyboard.type(q); await p.keyboard.press('Enter')
    await p.waitForFunction(n => document.querySelectorAll('.msg.assistant .bubble').length > n, { timeout: 15000 }, before); await sleep(200)
    return await latestAssistant()
  }
  const latestFollowups = async () => p.evaluate(() => { const els = document.querySelectorAll('.followups'); return els.length ? [...els[els.length - 1].querySelectorAll('.followup')].map(x => x.innerText.trim()) : [] })
  const clickFollowup = async text => {
    const before = await p.evaluate(() => document.querySelectorAll('.msg.assistant .bubble').length)
    const clicked = await p.evaluate(t => { const els = document.querySelectorAll('.followups'); if (!els.length) return false; const b = [...els[els.length - 1].querySelectorAll('.followup')].find(x => x.innerText.trim() === t); if (!b) return false; b.click(); return true }, text)
    if (!clicked) return ''
    await p.waitForFunction(n => document.querySelectorAll('.msg.assistant .bubble').length > n, { timeout: 15000 }, before); await sleep(200)
    return await latestAssistant()
  }
  const resetPanel = async () => {
    await p.click('.panel-head button'); await sleep(200)
    await p.click('.assistant-fab'); await sleep(250)
  }
  const groups = ['看商品', '看排行', '看高峰', '看销售']; const allQ = new Set()
  for (const g of groups) {
    await p.evaluate(g => { const b = [...document.querySelectorAll('.suggest-tabs button')].find(x => x.innerText === g); if (b) b.click() }, g); await sleep(150)
    for (let off = 0; off < 2; off++) {
      const qs = await p.evaluate(() => [...document.querySelectorAll('.suggest')].map(e => e.innerText))
      qs.forEach(q => allQ.add(q))
      if (off === 0) { await p.click('.shuffle'); await sleep(150) }
    }
  }
  const suggestionResults = []; const byQ = {}
  for (const q of allQ) {
    const ans = await ask(q); byQ[q] = ans
    const ok = ans && !/暂时无法回答|暂时无法获取|未找到|请说明/.test(ans)
    suggestionResults.push({ q, ans, ok })
  }
  add('all_visible_suggestions', { count: suggestionResults.length, failed: suggestionResults.filter(x => !x.ok), sample: suggestionResults.slice(0, 4) })
  check('all_visible_suggestions_independently_answered', suggestionResults.length === 20 && suggestionResults.every(x => x.ok), { count: suggestionResults.length, failed: suggestionResults.filter(x => !x.ok) })
  const pageRange = '2026-11-22 至 2026-12-21'
  const rangeMiss = suggestionResults.filter(x => !/(今天|近7天|2026年12月1日)/.test(x.q) && !x.ans.includes(pageRange))
  check('suggestion_time_range', rangeMiss.length === 0, { range: pageRange, missed: rangeMiss })
  check('suggestion_units_count', byQ['抽纸被加入购物车多少次？']?.includes('1272') && byQ['抽纸被加入购物车多少次？']?.includes('次'), byQ['抽纸被加入购物车多少次？'])
  check('suggestion_units_people', byQ['有多少人加购了抽纸？']?.includes('1184') && byQ['有多少人加购了抽纸？']?.includes('位'), byQ['有多少人加购了抽纸？'])
  check('suggestion_units_units', byQ['抽纸实际卖出了多少件？']?.includes('1762') && byQ['抽纸实际卖出了多少件？']?.includes('件'), byQ['抽纸实际卖出了多少件？'])
  check('suggestion_units_amount', byQ['抽纸卖了多少钱？']?.includes('17443.80') && byQ['抽纸卖了多少钱？']?.includes('元'), byQ['抽纸卖了多少钱？'])
  check('suggestion_peak_hour', byQ['抽纸几点加购最多？']?.includes('19 点到 20 点') && byQ['抽纸几点加购最多？']?.includes('111'), byQ['抽纸几点加购最多？'])
  check('suggestion_peak_day', byQ['抽纸哪天加购最多？']?.includes('11 月 22 日') && byQ['抽纸哪天加购最多？']?.includes('70'), byQ['抽纸哪天加购最多？'])
  check('suggestion_sales_order', ordered(byQ['加购最多的前三款是什么？'] || '', ['抽纸 1272', '洗衣液 1101', '洗洁精 971']), byQ['加购最多的前三款是什么？'])
  check('suggestion_sales_highest_three', ordered(byQ['销售额最高的前三款商品是什么？'] || '', ['洗衣液 57974.70', '洗发水 34231.40', '砧板 27613.90']), byQ['销售额最高的前三款商品是什么？'])

  const low = await ask('销售额最低的三款商品是什么？')
  check('sales_amount_lowest_three', low.includes('最低') && !low.includes('最高的商品') && ordered(low, ['挂钩 3633.30', '指甲剪 5080.90', '隔热手套 6366.20']) && !low.includes('洗衣液 57974.70'), low)
  add('sales_lowest_three', { answer: low, ok: checks[checks.length - 1].ok })
  await scrollLatest()
  await p.screenshot({ path: OUT + '/browser-sales-lowest.png' })
  const lowUnits = await ask('实际卖出件数最低的三款商品是什么？')
  check('sales_units_lowest_three', lowUnits.includes('最低') && !lowUnits.includes('最高') && ordered(lowUnits, ['隔热手套 278', '指甲剪 341', '锅铲 364']) && !lowUnits.includes('洗衣液 57974.70'), lowUnits)
  add('sales_units_lowest_three', { answer: lowUnits, ok: checks[checks.length - 1].ok })
  const ratio = await ask('抽纸销售额占全店多少？')
  check('sales_ratio', ratio.includes('4.31%') && ratio.includes('17443.80') && ratio.includes('404565.90'), ratio)
  add('sales_ratio', { answer: ratio, ok: checks[checks.length - 1].ok })
  await scrollLatest()
  await p.screenshot({ path: OUT + '/browser-sales-ratio.png' })
  const lowBeh = await ask('加购最少的三款商品是什么？')
  check('behavior_lowest_three', lowBeh.includes('最少') && !lowBeh.includes('最多') && ordered(lowBeh, ['隔热手套 313', '指甲剪 377', '锅铲 398']), lowBeh)
  add('behavior_lowest_three', { answer: lowBeh, ok: checks[checks.length - 1].ok })
  const lowCat = await ask('哪个分类加购最少？')
  check('category_lowest', lowCat.includes('加购最少的分类') && !lowCat.includes('加购最多的分类') && ordered(lowCat, ['厨房用品 1205', '居家日用 1342', '餐饮器具 1777']), lowCat)
  add('category_lowest', { answer: lowCat, ok: checks[checks.length - 1].ok })

  // 可见追问按钮与上下文链路（清空会话后验证新话题的可见追问）
  await resetPanel()
  const baseCart = await ask('抽纸被加入购物车多少次？')
  const fuCart = await latestFollowups()
  check('followups_visible_cart', fuCart.includes('占全店多少？') && fuCart.includes('那洗衣液呢？'), { answer: baseCart, followups: fuCart })
  const fuLiquid = await clickFollowup('那洗衣液呢？')
  check('followup_cart_liquid', fuLiquid.includes('1101') && fuLiquid.includes('次'), fuLiquid)
  const fuCart2 = await latestFollowups()
  check('followups_visible_after_liquid', fuCart2.includes('和抽纸差多少？'), fuCart2)
  const fuDiff = await clickFollowup('和抽纸差多少？')
  check('followup_cart_diff', fuDiff.includes('171') && fuDiff.includes('抽纸') && fuDiff.includes('洗衣液'), fuDiff)
  add('followup_chain', { first: baseCart, firstFollowups: fuCart, afterLiquid: fuLiquid, secondFollowups: fuCart2, afterDiff: fuDiff })

  await resetPanel()
  const baseSales = await ask('抽纸实际卖出了多少件？')
  const fuSales = await latestFollowups()
  check('followups_visible_sales', fuSales.includes('卖了多少钱？') && fuSales.includes('下单购买几次？'), { answer: baseSales, followups: fuSales })
  const fuAmount = await clickFollowup('卖了多少钱？')
  check('followup_sales_amount', fuAmount.includes('17443.80') && fuAmount.includes('元'), fuAmount)
  add('followup_sales_chain', { first: baseSales, followups: fuSales, afterAmount: fuAmount })

  add('page_errors', errs)
  check('no_page_errors', errs.length === 0, errs)
  const failed = checks.filter(c => !c.ok)
  add('browser_checks_summary', { checked: checks.length, failed: failed.length, failures: failed })
  fs.writeFileSync(OUT + '/browser-v6.log', log.join('\n') + '\n')
  if (failed.length) process.exitCode = 1
} finally { await b.close() }
