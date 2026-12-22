import puppeteer from 'puppeteer-core'
import fs from 'node:fs'
const BASE=process.env.V4_BASE; const OUT=process.env.V4_OUT||'docs/evidence-v4'
const rec=JSON.parse(fs.readFileSync('docs/evidence-v3/model-real-latest.json','utf8'))[0]
const login=async n=>{const r=await fetch(BASE+'/api/v1/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({loginName:n,password:'Passw0rd!'})});return (await r.json()).data}
const ops=await login('ops')
const liveRes=await (await fetch(BASE+'/api/v1/ops/assistant/query',{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+ops.token},body:JSON.stringify({question:'2026年12月1日哪个分类购买最多？',source:'LIVE'})})).json()
const liveRows=liveRes.data.rows
if(!liveRows.length||!liveRows[0].categoryName) throw Error('backend categoryName missing in replay rows')
const browser=await puppeteer.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:'new',args:['--no-sandbox']})
try{
 const p=await browser.newPage(); await p.setViewport({width:1440,height:940})
 await p.setRequestInterception(true)
 let intercepted=false
 p.on('request',r=>{
   if(r.method()==='POST' && r.url().endsWith('/api/v1/ops/assistant/query')){
     intercepted=true
     const data={answer:rec.answer,engine:'model',degraded:false,tool:rec.tool,rows:liveRows,filters:{from:'2026-11-30T16:00:00.000Z',to:'2026-12-01T16:00:00.000Z',type:'buy'},asOf:new Date().toISOString()}
     return r.respond({status:200,contentType:'application/json',body:JSON.stringify({code:'OK',message:'OK',data})})
   }
   r.continue()
 })
 await p.goto(BASE+'/login',{waitUntil:'networkidle0'}); await p.evaluate(a=>localStorage.setItem('daily-shop-auth',JSON.stringify(a)),ops)
 await p.goto(BASE+'/ops',{waitUntil:'networkidle0'}); await new Promise(r=>setTimeout(r,600))
 await p.click('.assistant-fab'); await new Promise(r=>setTimeout(r,300))
 await p.click('.panel-foot input'); await p.keyboard.type('2026年12月1日哪个分类购买最多？'); await p.click('.panel-foot button.primary-yellow')
 await p.waitForFunction(()=>document.querySelectorAll('.msg.assistant .bubble').length>0,{timeout:10000}); await new Promise(r=>setTimeout(r,400))
 const res=await p.evaluate(()=>({
   text:document.querySelector('.msg.assistant .bubble')?.innerText,
   rows:[...document.querySelectorAll('.msg.assistant .row-line')].map(e=>e.innerText),
   meta:document.querySelector('.msg.assistant .muted')?.innerText,
   hasFailure:/暂时无法回答|暂时无法获取/.test(document.body.innerText),
   hasRawCategory:/类目\s*\d|分类\s*\d/.test(document.querySelector('.msg.assistant')?.innerText||''),
   hasChinese:/清洁用品|个人护理/.test(document.querySelector('.msg.assistant')?.innerText||'')
 }))
 await p.screenshot({path:OUT+'/model-replay.png'})
 fs.writeFileSync(OUT+'/replay-check.json',JSON.stringify({intercepted,sourceRecord:{q:rec.q,engine:rec.engine,rowCount:rec.rowCount,containsUTC:rec.answer.includes('UTC')},result:res},null,2)+'\n')
 console.log('intercepted',intercepted,'failure',res.hasFailure,'rawCategory',res.hasRawCategory,'chinese',res.hasChinese); console.log(res.text?.slice(0,220)); console.log(res.rows?.slice(0,3))
 if(!intercepted||res.hasFailure||res.hasRawCategory||!res.hasChinese) process.exitCode=1
}finally{await browser.close()}
