import puppeteer from 'puppeteer-core'
import fs from 'node:fs'

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const BASE = 'http://127.0.0.1:5173'
const API = 'http://127.0.0.1:5173/api/v1'
const OUT = '../docs/redesign'
fs.mkdirSync(OUT, { recursive: true })
const report = []

async function token(name) {
  const r = await fetch(`${API}/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ loginName: name, password: 'Passw0rd!' }) })
  return (await r.json()).data
}
const browser = await puppeteer.launch({ executablePath: CHROME, headless: 'new', args: ['--no-sandbox', '--disable-gpu'], defaultViewport: { width: 1440, height: 900 } })
const page = await browser.newPage()
page.on('pageerror', e => report.push('PAGEERROR ' + e.message))

async function shot(name) { await page.screenshot({ path: `${OUT}/${name}.png` }); }

// login screenshots
for (const [name, w, h] of [['login-1440', 1440, 900], ['login-1366', 1366, 768], ['login-mobile', 390, 844]]) {
  await page.setViewport({ width: w, height: h })
  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle0' })
  await new Promise(r => setTimeout(r, 800))
  const info = await page.evaluate(() => ({
    text: document.body.innerText,
    img: [...document.images].map(i => ({ src: i.getAttribute('src'), ok: i.complete && i.naturalWidth > 0, w: i.naturalWidth, h: i.naturalHeight })),
    overflow: document.documentElement.scrollWidth > window.innerWidth + 1
  }))
  report.push(`${name}: image=${JSON.stringify(info.img)} overflow=${info.overflow} forbidden=${/演示|Passw0rd|buyer_a|验收|课程/.test(info.text)}`)
  await shot(name)
}

// buyer real login
await page.setViewport({ width: 1440, height: 900 })
await page.goto(`${BASE}/login`, { waitUntil: 'networkidle0' })
await page.type('input[autocomplete="username"]', 'buyer_a')
await page.type('input[autocomplete="current-password"]', 'Passw0rd!')
await Promise.all([page.waitForFunction(() => location.pathname === '/shop', { timeout: 15000 }), page.click('button[type="submit"]')])
await new Promise(r => setTimeout(r, 1500))
const shopInfo = await page.evaluate(() => ({
  cards: document.querySelectorAll('.product-card').length,
  cats: document.querySelectorAll('.cat-pill').length,
  broken: [...document.querySelectorAll('.product-card img')].filter(i => i.complete && i.naturalWidth === 0).length,
  hero: [...document.images].filter(i => i.src.includes('shop-scene')).map(i => i.naturalWidth)[0],
  title: document.title
}))
report.push('shop-1440: ' + JSON.stringify(shopInfo))
await shot('shop-1440')
await page.setViewport({ width: 390, height: 844 })
await new Promise(r => setTimeout(r, 500)); await shot('shop-mobile')
await page.setViewport({ width: 1440, height: 900 })

for (const [path, file] of [['/cart', 'cart-1440'], ['/orders', 'orders-1440']]) {
  await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle0' }); await new Promise(r => setTimeout(r, 800)); await shot(file)
}
async function roleShot(loginName, path, file) {
  const a = await token(loginName)
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' })
  await page.evaluate(x => localStorage.setItem('daily-shop-auth', JSON.stringify(x)), { token: a.token, role: a.role, loginName: a.loginName, userId: a.userId, expiresAt: a.expiresAt })
  await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle0' }); await new Promise(r => setTimeout(r, 1200)); await shot(file)
  report.push(`${file}: ` + (await page.evaluate(() => document.body.innerText.slice(0, 160).replace(/\n/g, ' '))))
}
await roleShot('clerk', '/staff/orders', 'staff-orders-1440')
await roleShot('clerk', '/staff/stock', 'staff-stock-1440')
await roleShot('ops', '/ops', 'ops-overview-1440')
// open assistant
try {
  await page.click('.assistant-fab'); await new Promise(r => setTimeout(r, 500)); await shot('ops-assistant-1440')
  await page.click('.suggest'); await new Promise(r => setTimeout(r, 2500)); await shot('ops-assistant-answer-1440')
  report.push('assistant: opened, bubbles=' + await page.evaluate(() => document.querySelectorAll('.msg').length))
} catch (e) { report.push('assistant error ' + e.message) }

fs.writeFileSync(`${OUT}/browser-check.txt`, report.join('\n') + '\n')
console.log(report.join('\n'))
await browser.close()
