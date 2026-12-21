import puppeteer from 'puppeteer-core'

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const BASE = 'http://localhost:5173'
const API = 'http://localhost:8080/api/v1'

async function loginToken(name) {
  const res = await fetch(`${API}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ loginName: name, password: 'Passw0rd!' })
  })
  const body = await res.json()
  return body.data
}

const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: 'new',
  args: ['--no-sandbox', '--disable-gpu'],
  defaultViewport: { width: 1440, height: 1000, deviceScaleFactor: 1 }
})
const page = await browser.newPage()
page.on('console', (msg) => {
  if (msg.type() === 'error') console.log('PAGE ERROR:', msg.text())
})
page.on('pageerror', (e) => console.log('PAGE EXCEPTION:', e.message))

// 买家：真实表单登录
await page.goto(`${BASE}/login`, { waitUntil: 'networkidle0' })
await page.type('input[autocomplete="username"]', 'buyer_a')
await page.type('input[autocomplete="current-password"]', 'Passw0rd!')
await page.click('button.el-button--primary')
await page.waitForFunction(() => location.pathname === '/shop', { timeout: 15000 })
await new Promise((r) => setTimeout(r, 1000))
await page.screenshot({ path: '../docs/ui-buyer.png', fullPage: false })
console.log('buyer screenshot ok')

async function injectAndShot(loginName, path, file) {
  const auth = await loginToken(loginName)
  await page.goto(`${BASE}/login`, { waitUntil: 'domcontentloaded' })
  await page.evaluate((a) => localStorage.setItem('daily-shop-auth', JSON.stringify(a)), {
    token: auth.token,
    role: auth.role,
    loginName: auth.loginName,
    userId: auth.userId,
    expiresAt: auth.expiresAt
  })
  await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle0' })
  await new Promise((r) => setTimeout(r, 2200))
  await page.screenshot({ path: `../docs/${file}`, fullPage: false })
  console.log(`${loginName} screenshot ok`)
}

await injectAndShot('clerk', '/staff/orders', 'ui-staff.png')
await injectAndShot('ops', '/ops', 'ui-ops.png')

await browser.close()
