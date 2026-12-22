import puppeteer from 'puppeteer-core'
const BASE=process.env.V4_BASE; const OUT=process.env.V4_OUT||'docs/evidence-v4'
const r=await fetch(BASE+'/api/v1/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({loginName:'clerk',password:'Passw0rd!'})});const auth=(await r.json()).data
const b=await puppeteer.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:'new',args:['--no-sandbox']});const p=await b.newPage();await p.setViewport({width:1440,height:940})
const reqs=[];p.on('request',x=>{if(x.url().includes('/api/v1/staff/orders?'))reqs.push(x.url().replace(BASE,''))})
await p.goto(BASE+'/login',{waitUntil:'networkidle0'});await p.evaluate(a=>localStorage.setItem('daily-shop-auth',JSON.stringify(a)),auth)
await p.goto(BASE+'/staff/orders',{waitUntil:'networkidle0'});await new Promise(r=>setTimeout(r,600))
const out=[]
const log=(k,v)=>{out.push(k+' '+JSON.stringify(v));console.log(k,JSON.stringify(v))}
await p.evaluate(()=>{const tr=[...document.querySelectorAll('.el-table__body tbody tr')].find(t=>t.innerText.includes('1001084')); if(tr) tr.click()});await new Promise(r=>setTimeout(r,500))
const sel=await p.evaluate(()=>document.querySelector('.detail-side')?.innerText.slice(0,60))
const before=reqs.length; await p.click('.btn-next'); await new Promise(r=>setTimeout(r,900))
const next=reqs.slice(before).find(u=>u.includes('limit=20'))
const after=await p.evaluate(()=>({url:location.href, detail:document.querySelector('.detail-side')?.innerText.slice(0,80), hasSettle:!![...document.querySelectorAll('.detail-side button')].find(b=>b.innerText.includes('确认收款')), pageActive:document.querySelector('.el-pager li.is-active')?.innerText}))
log('selected_before_page',{detail:sel}); log('next_page_cursor_ui',{request:next,url:after.url,usedCursor:!!next&&next.includes('cursor='),selectionCleared:!after.hasSettle&&after.detail.includes('选择左侧'),page:after.pageActive})
await p.click('.el-pager li:nth-child(3)'); await new Promise(r=>setTimeout(r,800))
log('arbitrary_page_jump',{url:await p.url(),cursorInUrl:(await p.url()).includes('cursor=')})
// status filter clears cursor from page 3 (page 2 cursor then change status)
await p.goto(BASE+'/staff/orders?page=2',{waitUntil:'networkidle0'});await new Promise(r=>setTimeout(r,500))
await p.evaluate(()=>document.querySelector('.toolbar .el-select')?.click());await new Promise(r=>setTimeout(r,250))
await p.evaluate(()=>{const it=[...document.querySelectorAll('.el-select-dropdown__item')].find(x=>x.innerText.trim()==='待结算');if(it)it.click()});await new Promise(r=>setTimeout(r,800))
log('status_filter_clears_cursor',{url:await p.url(),cursorInUrl:(await p.url()).includes('cursor=')})
import fs from 'node:fs';fs.writeFileSync(OUT+'/cursor-ui-check.log',out.join('\n')+'\n')
await b.close()
