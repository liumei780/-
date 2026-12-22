import puppeteer from 'puppeteer-core'
import fs from 'node:fs'
const BASE=process.env.V5_BASE||'http://127.0.0.1:55543'
const OUT='docs/evidence-v5'; fs.mkdirSync(OUT,{recursive:true})
const health=await (await fetch(BASE+'/api/v1/health')).json()
if(health.data?.instanceId!=='v4integrated') throw Error('wrong temp stack '+JSON.stringify(health.data?.instanceId))
const login=async n=>{const r=await fetch(BASE+'/api/v1/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({loginName:n,password:'Passw0rd!'})});return (await r.json()).data}
const sleep=ms=>new Promise(r=>setTimeout(r,ms)); const log=[]
const add=(k,v)=>{log.push(k+' '+JSON.stringify(v));console.log(k,JSON.stringify(v))}
const b=await puppeteer.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:'new',args:['--no-sandbox'],defaultViewport:{width:1440,height:1000}})
try{
 const p=await b.newPage(); const reqs=[]; const errs=[]
 p.on('request',r=>{if(r.url().includes('/api/v1/staff/orders?')) reqs.push(r.url().replace(BASE,''))})
 p.on('pageerror',e=>errs.push(e.message))
 const ops=await login('ops'); await p.goto(BASE+'/login',{waitUntil:'networkidle0'}); await p.evaluate(a=>localStorage.setItem('daily-shop-auth',JSON.stringify(a)),ops)
 await p.goto(BASE+'/ops?fromDate=2026-11-22&toDate=2026-12-21',{waitUntil:'networkidle0'}); await sleep(900)
 await p.click('.assistant-fab'); await sleep(300)
 const initial=await p.evaluate(()=>({tabs:[...document.querySelectorAll('.suggest-tabs button')].map(e=>e.innerText), questions:[...document.querySelectorAll('.suggest')].map(e=>e.innerText)}))
 const firstQ=await p.evaluate(()=>[...document.querySelectorAll('.suggest')][0]?.innerText)
 await p.click('.shuffle'); await sleep(200)
 const shuffled=await p.evaluate(()=>[...document.querySelectorAll('.suggest')].map(e=>e.innerText))
 add('assistant_suggestions',{initial,firstQ,shuffled,changed:JSON.stringify(initial.questions)!==JSON.stringify(shuffled)})
 // Ask default first question
 await p.evaluate(q=>{const b=[...document.querySelectorAll('.suggest')].find(x=>x.innerText===q);if(b)b.click()},firstQ)
 await p.waitForFunction(()=>document.querySelectorAll('.msg.assistant .bubble').length>0,{timeout:20000}); await sleep(300)
 const a1=await p.evaluate(()=>({answer:document.querySelector('.msg.assistant .bubble')?.innerText,follow:[...document.querySelectorAll('.followup')].map(e=>e.innerText),rowToggle:!!document.querySelector('.detail-toggle'),rows:document.querySelectorAll('.row-line').length}))
 add('assistant_first_answer',a1)
 // click 占全店多少 followup
 const ratioBtn=await p.evaluateHandle(()=>[...document.querySelectorAll('.followup')].find(x=>x.innerText.includes('占全店')))
 if(ratioBtn.asElement()){await ratioBtn.asElement().click(); await p.waitForFunction(()=>document.querySelectorAll('.msg.assistant .bubble').length>1,{timeout:20000}); await sleep(300)}
 const a2=await p.evaluate(()=>[...document.querySelectorAll('.msg.assistant .bubble')].pop()?.innerText)
 add('assistant_ratio_followup',{answer:a2})
 // 重新问抽纸加购，点击“那洗衣液呢”再“和抽纸差多少”
 await p.evaluate(()=>{const inp=document.querySelector('.panel-foot input'); inp.value='';})
 await p.evaluate(()=>{const b=[...document.querySelectorAll('.panel-foot button')].find(x=>x.innerText.includes('发送'));})
 await p.type('.panel-foot input','抽纸被加入购物车多少次？'); await p.keyboard.press('Enter')
 await p.waitForFunction(()=>document.querySelectorAll('.msg.assistant .bubble').length>2,{timeout:20000}); await sleep(300)
 const f3=await p.evaluateHandle(()=>[...document.querySelectorAll('.msg.assistant:last-child .followup')].find(x=>x.innerText.includes('那洗衣液')))
 const fEl=f3.asElement()
 let followTexts=await p.evaluate(()=>[...document.querySelectorAll('.msg.assistant:last-child .followup')].map(e=>e.innerText))
 if(fEl){await fEl.click(); await p.waitForFunction(()=>document.querySelectorAll('.msg.assistant .bubble').length>3,{timeout:20000}); await sleep(300)}
 const a3=await p.evaluate(()=>[...document.querySelectorAll('.msg.assistant .bubble')].pop()?.innerText)
 const f4=await p.evaluate(()=>[...document.querySelectorAll('.msg.assistant:last-child .followup')].map(e=>e.innerText))
 const fDiff=await p.evaluateHandle(()=>[...document.querySelectorAll('.msg.assistant:last-child .followup')].find(x=>x.innerText.includes('差多少')))
 if(fDiff.asElement()){await fDiff.asElement().click(); await p.waitForFunction(()=>document.querySelectorAll('.msg.assistant .bubble').length>4,{timeout:20000}); await sleep(300)}
 const a4=await p.evaluate(()=>[...document.querySelectorAll('.msg.assistant .bubble')].pop()?.innerText)
 add('assistant_context_followups',{followTexts,laundry:a3,followAfterLaundry:f4,diff:a4})
 await p.screenshot({path:OUT+'/assistant-conversation.png'})
 // Staff row -> other-row button highlight consistency (read-only; no confirm submit)
 const clerk=await login('clerk'); await p.goto(BASE+'/login',{waitUntil:'networkidle0'}); await p.evaluate(a=>localStorage.setItem('daily-shop-auth',JSON.stringify(a)),clerk)
 await p.goto(BASE+'/staff/orders',{waitUntil:'networkidle0'}); await sleep(700)
 await p.evaluate(()=>{const tr=[...document.querySelectorAll('.el-table__body tbody tr')].find(t=>t.innerText.includes('2000083'));if(tr)tr.click()})
 await p.waitForFunction(()=>document.querySelector('.detail-side')?.innerText.includes('2000083'),{timeout:10000}); await sleep(200)
 const before=await p.evaluate(()=>({pinned:document.querySelector('.el-table__body tr.current-row .order-no')?.innerText,detail:document.querySelector('.detail-side')?.innerText.slice(0,90)}))
 await p.evaluate(()=>{const tr=[...document.querySelectorAll('.el-table__body tbody tr')].find(t=>t.innerText.includes('2000082'));const b=[...tr.querySelectorAll('button')].find(x=>x.innerText.includes('查看订单'));if(b)b.click()})
 await p.waitForFunction(()=>document.querySelector('.detail-side')?.innerText.includes('2000082'),{timeout:10000}); await sleep(400)
 const after=await p.evaluate(()=>({pinned:document.querySelector('.el-table__body tr.current-row .order-no')?.innerText,detail:document.querySelector('.detail-side')?.innerText.slice(0,400),hasSettle:!![...document.querySelectorAll('.detail-side button')].find(b=>b.innerText.includes('确认收款'))}))
 add('staff_row_then_other_button',{before,after,consistent:after.pinned==='2000082'&&after.detail.includes('2000082')&&after.pinned===before.pinned?'same':'changed',ok:after.pinned==='2000082'&&after.detail.includes('2000082')&&after.detail.includes('29.80')&&after.hasSettle})
 await p.screenshot({path:OUT+'/verify-otherButton.png'})
 // Draft keyword then next page without Enter
 await p.goto(BASE+'/staff/orders',{waitUntil:'networkidle0'}); await sleep(600)
 const beforeReq=reqs.length
 const inp=await p.$('.toolbar input'); await inp.click(); await p.keyboard.type('2000078')
 await p.click('.btn-next'); await sleep(1000)
 const rows=await p.$$eval('.el-table__body tbody tr',trs=>trs.map(t=>t.innerText.replace(/\s+/g,' ').slice(0,80)))
 const draftReq=reqs.slice(beforeReq).find(u=>u.includes('limit=20'))
 const draft=await p.evaluate(()=>({url:location.href, rowsText:document.querySelector('.el-table__body')?.innerText.replace(/\s+/g,' ').slice(0,200), total:document.querySelector('.toolbar .muted')?.innerText, visibleRows:document.querySelectorAll('.el-table__body tbody tr').length, hasEmpty:document.querySelectorAll('.el-table__body tbody tr').length===0}))
 add('staff_draft_keyword_next_page',{request:draft,url:draft.url,rows,hasEmpty:draft.hasEmpty,noCursor:!!draftReq&&draftReq.includes('keyword=2000078')&&!draftReq.includes('cursor=')})
 await p.screenshot({path:OUT+'/verify-draftSearch.png'})
 add('page_errors',errs)
 fs.writeFileSync(OUT+'/browser-check.log',log.join('\n')+'\n')
}finally{await b.close()}
