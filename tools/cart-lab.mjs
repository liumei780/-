// Browser regression against the isolated Nginx entrance. Use scripts/run-lab.ps1.
import puppeteer from 'puppeteer-core'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { setTimeout as sleep } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
process.chdir(fileURLToPath(new URL('..',import.meta.url)))
execFileSync('python',['-I','-B','scripts/lab_guard.py','browser'])
const base='http://127.0.0.1:45173'
const h=await (await fetch(base+'/api/v1/health')).json()
const direct=await (await fetch('http://127.0.0.1:48080/api/v1/health')).json()
assert.equal(h.data.instanceId,'daily-shop-lab')
assert.equal(h.data.labDbFingerprint,direct.data.labDbFingerprint)
const browser=await puppeteer.launch({
  executablePath:process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless:true, defaultViewport:{width:1440,height:1000}
})
try {
  const page=await browser.newPage()
  page.setDefaultTimeout(18000)
  await page.goto(base+'/login',{waitUntil:'networkidle0'})
  await page.type('input[autocomplete="username"]', 'buyer_a')
  await page.type('input[autocomplete="current-password"]', 'Passw0rd!')
  await page.click('button.el-button--primary')
  await page.waitForSelector('.product-card')
  const quick = () => page.evaluate(()=>{
    const card=[...document.querySelectorAll('.product-card')].find(x=>x.textContent.includes('洗衣液'))
    card.querySelector('button.el-button--primary').click()
  })
  const checkout='.cart-footer button.el-button--primary'
  const quantity='.el-table__body .el-input-number input'
  const plus='.el-table__body .el-input-number__increase'
  const select='.el-table__body .el-checkbox'
  const keys=[]
  let mode='lost-add', patches=0, submitted=0, held, interceptError
  await page.setRequestInterception(true)
  page.on('request',async req=>{
    try {
      const url=req.url()
      if(url.endsWith('/orders') && req.method()==='POST') submitted++
      const add=url.endsWith('/cart/items') && req.method()==='POST'
      const patch=url.includes('/cart/items/') && req.method()==='PATCH'
      if(add)keys.push(JSON.parse(req.postData()).requestKey)
      if(patch)patches++
      if((add && mode==='lost-add') || (patch && mode==='lost-response')){
        // Complete the real backend call once, then discard its response in the browser.
        const headers=req.headers()
        const res=await fetch(url,{method:req.method(),body:req.postData(),
          headers:{'content-type':'application/json',authorization:headers.authorization}})
        assert.equal(res.status,200)
        await res.text()
        mode='ok'
        return await req.abort('failed')
      }
      if(patch && mode==='lost-request'){mode='ok';return await req.abort('failed')}
      if(patch && mode==='slow'){held=req;return}
      await req.continue()
    } catch(e) {interceptError=e;await req.abort().catch(()=>{})}
  })
  const until=async condition=>{
    for(let n=0;n<160;n++){if(interceptError)throw interceptError;if(condition())return;await sleep(80)}
    throw Error('No matching request in mode '+mode)
  }
  const waitCart=async n=>{
    await page.waitForFunction((s,v)=>document.querySelector(s)?.value===String(v),{},quantity,n)
    await page.waitForNetworkIdle({idleTime:400})
    if(interceptError)throw interceptError
  }
  await quick()
  await until(()=>mode==='ok')
  await page.waitForNetworkIdle({idleTime:400})
  await quick()
  await waitCart(1)
  assert.equal(keys.length,2)
  assert.equal(new Set(keys).size,1)
  console.log('PASS browser: lost add response, 2 requests, 1 key, quantity 1')
  for(const [scenario,expected] of [['lost-request',1],['lost-response',2]]){
    mode=scenario
    const reread=page.waitForResponse(r=>r.url().endsWith('/cart')&&r.request().method()==='GET'&&r.ok())
    await page.click(plus)
    await reread
    await waitCart(expected)
    console.log('PASS browser:',scenario,'server cart quantity',expected)
  }
  await page.click(select)
  await page.waitForFunction(s=>!document.querySelector(s).disabled,{},checkout)
  mode='slow'
  await page.click(plus)
  await until(()=>held)
  assert.equal(await page.$eval(checkout,b=>b.disabled),true)
  await page.click(checkout)
  await sleep(300)
  assert.equal(submitted,0)
  mode='ok'
  await held.continue()
  await waitCart(3)
  assert.equal(patches,3)
  console.log('PASS browser: pending PATCH disables checkout, order requests=0, final quantity 3')
} finally {await browser.close()}
