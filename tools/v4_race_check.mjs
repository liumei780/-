import puppeteer from 'puppeteer-core'
import fs from 'node:fs'
const CHROME='C:/Program Files/Google/Chrome/Application/chrome.exe'
const BASE=process.env.V4_BASE
const API=BASE+'/api/v1'
const OUT=process.env.V4_OUT||'docs/evidence-v4'
fs.mkdirSync(OUT,{recursive:true})
const log=[]
const add=(k,v)=>{log.push(k+' '+JSON.stringify(v));console.log(k,JSON.stringify(v))}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
async function token(name){const r=await fetch(API+'/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({loginName:name,password:'Passw0rd!'})});return (await r.json()).data}
async function api(path,tok){const r=await fetch(API+path,{headers:{Authorization:'Bearer '+tok}});return (await r.json()).data}
const health=await (await fetch(API+'/health')).json()
if(!health.data?.instanceId?.includes('v4race')) throw Error('wrong race test stack '+JSON.stringify(health.data?.instanceId))
const clerk=await token('clerk'); const ops=await token('ops')
const browser=await puppeteer.launch({executablePath:CHROME,headless:'new',args:['--no-sandbox','--disable-gpu'],defaultViewport:{width:1440,height:940}})
try{
 const p=await browser.newPage()
 const reqs=[]
 p.on('request',r=>{if(r.url().includes('/api/v1/staff/orders?')) reqs.push(r.url().replace(BASE,''))})
 p.on('pageerror',e=>log.push('PAGEERROR '+e.message))
 await p.goto(BASE+'/login',{waitUntil:'networkidle0'})
 await p.evaluate(a=>localStorage.setItem('daily-shop-auth',JSON.stringify(a)),clerk)
 // intercept delayed detail of 1001084
 await p.setRequestInterception(true)
 p.on('request',r=>{
   if(r.url().endsWith('/api/v1/staff/orders/1001084') && r.method()==='GET'){ setTimeout(()=>r.continue(),1800); return }
   r.continue()
 })
 await p.goto(BASE+'/staff/orders',{waitUntil:'networkidle0'}); await sleep(500)
 // click 1001084 then 1001083
 await p.evaluate(()=>{const tr=[...document.querySelectorAll('.el-table__body tbody tr')].find(t=>t.innerText.includes('1001084')); if(tr) tr.click()})
 await sleep(100)
 await p.evaluate(()=>{const tr=[...document.querySelectorAll('.el-table__body tbody tr')].find(t=>t.innerText.includes('1001083')); if(tr) tr.click()})
 await sleep(700)
 const early=await p.evaluate(()=>({pinned:document.querySelector('.el-table__body tr.current-row .order-no')?.innerText, detail:document.querySelector('.detail-side')?.innerText.slice(0,160)}))
 await sleep(2000)
 const late=await p.evaluate(()=>({pinned:document.querySelector('.el-table__body tr.current-row .order-no')?.innerText, detail:document.querySelector('.detail-side')?.innerText.slice(0,160), hasSettle:!![...document.querySelectorAll('.detail-side button')].find(b=>b.innerText.includes('确认收款'))}))
 add('race_early',early); add('race_after_delayed_response',late)
 const okRace = early.pinned==='1001083' && early.detail.includes('1001083') && late.pinned==='1001083' && late.detail.includes('1001083') && !late.detail.includes('1001084')
 add('race_assert',{ok:okRace, stuck_on_target:okRace})
 await p.screenshot({path:OUT+'/race-after-delayed.png'})
 // page/filter navigation clears selection and dialog
 await p.evaluate(()=>{const tr=[...document.querySelectorAll('.el-table__body tbody tr')].find(t=>t.innerText.includes('1001083')); if(tr) tr.click()}); await sleep(500)
 await p.click('.detail-side button.primary-yellow'); await sleep(300)
 const beforePage=await p.evaluate(()=>({dialog:!!document.querySelector('.el-dialog'), text:document.querySelector('.el-dialog')?.innerText.slice(0,120)}))
 add('settle_dialog_target',beforePage)
 // close dialog then go next page with cursor
 await p.evaluate(()=>{const b=[...document.querySelectorAll('.el-dialog button')].find(x=>x.innerText.trim()==='取消'); if(b) b.click()}); await sleep(250)
 const reqBefore=reqs.length
 await p.click('.btn-next'); await sleep(800)
 const page2=await p.evaluate(()=>({url:location.href, detail:document.querySelector('.detail-side')?.innerText.slice(0,80), hasSettle:!![...document.querySelectorAll('.detail-side button')].find(b=>b.innerText.includes('确认收款'))}))
 const nextReq=reqs.slice(reqBefore).find(u=>u.includes('limit=20'))
 add('next_page_cursor',{page2, request:nextReq, cleared:!page2.hasSettle&&!page2.detail.includes('1001083'), usedCursor:!!nextReq&&nextReq.includes('cursor=')})
 // filter change clears cursor
 await p.evaluate(()=>{const sel=document.querySelector('.toolbar .el-select'); sel?.click()}); await sleep(250)
 await p.evaluate(()=>{const items=[...document.querySelectorAll('.el-select-dropdown__item')]; const it=items.find(x=>x.innerText.trim()==='待结算'); if(it) it.click()}); await sleep(800)
 const filtered=await p.evaluate(()=>({url:location.href, cursorInUrl:location.href.includes('cursor='), rows:document.querySelectorAll('.el-table__body tbody tr').length}))
 add('filter_clears_cursor',filtered)
 // back to all orders page 1 to settle 1001083
 await p.goto(BASE+'/staff/orders',{waitUntil:'networkidle0'}); await sleep(500)
 await p.evaluate(()=>{const tr=[...document.querySelectorAll('.el-table__body tbody tr')].find(t=>t.innerText.includes('1001083')); if(tr) tr.click()})
 await p.waitForFunction(()=>document.querySelector('.detail-side')?.innerText.includes('1001083') && [...document.querySelectorAll('.detail-side button')].some(b=>b.innerText.includes('确认收款')), {timeout:10000})
 await p.evaluate(()=>{const b=[...document.querySelectorAll('.detail-side button')].find(x=>x.innerText.includes('确认收款')); if(b) b.click()})
 await p.waitForFunction(()=>document.querySelector('.el-dialog')?.innerText.includes('1001083'), {timeout:5000})
 const dlg=await p.evaluate(()=>document.querySelector('.el-dialog')?.innerText.slice(0,200))
 add('settle_target_before_submit',dlg)
 // submit actual settlement target 1001083 in disposable DB
 await p.evaluate(()=>{const b=[...document.querySelectorAll('.el-dialog button')].find(x=>x.innerText.includes('确认收款并交付')); if(b) b.click()})
 await sleep(1600)
 add('settled_via_ui',await p.evaluate(()=>({msg:[...document.querySelectorAll('.el-message')].map(e=>e.innerText), detail:document.querySelector('.detail-side')?.innerText.slice(0,120)})))
 // nav active computed style (ops)
 const ops2=await token('ops'); await p.goto(BASE+'/login',{waitUntil:'networkidle0'}); await p.evaluate(a=>localStorage.setItem('daily-shop-auth',JSON.stringify(a)),ops2)
 await p.goto(BASE+'/ops',{waitUntil:'networkidle0'}); await sleep(600)
 const nav=await p.evaluate(()=>{const e=document.querySelector('.app-header.admin .el-menu-item.is-active'); if(!e) return null; const cs=getComputedStyle(e); return {text:e.innerText,color:cs.color,background:cs.backgroundColor}})
 add('admin_nav_active_style',nav)
 await p.screenshot({path:OUT+'/nav-active.png'})
 fs.writeFileSync(OUT+'/race-check.log',log.join('\n')+'\n')
 console.log('written',OUT+'/race-check.log')
}finally{await browser.close()}
