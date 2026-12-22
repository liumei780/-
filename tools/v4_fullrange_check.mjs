import puppeteer from 'puppeteer-core'
const BASE='http://127.0.0.1:55533'
const r=await fetch(BASE+'/api/v1/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({loginName:'ops',password:'Passw0rd!'})});const auth=(await r.json()).data
const b=await puppeteer.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:'new',args:['--no-sandbox']});const p=await b.newPage();await p.setViewport({width:1440,height:1000})
await p.goto(BASE+'/login',{waitUntil:'networkidle0'});await p.evaluate(a=>localStorage.setItem('daily-shop-auth',JSON.stringify(a)),auth)
await p.goto(BASE+'/ops?fromDate=2021-12-13&toDate=2026-12-21',{waitUntil:'networkidle0',timeout:60000});await new Promise(r=>setTimeout(r,1200))
try{await p.waitForFunction(()=>!document.querySelector('.el-loading-mask')||getComputedStyle(document.querySelector('.el-loading-mask')).display==='none',{timeout:30000})}catch{}
await new Promise(r=>setTimeout(r,1000))
const info=await p.evaluate(()=>({cards:[...document.querySelectorAll('.stat-button .stat-value')].map(e=>e.innerText),range:[...document.querySelectorAll('.card-head')].map(e=>e.innerText).slice(0,1),dates:[...document.querySelectorAll('.date-range input')].map(i=>i.value),error:document.querySelector('.error-card')?.innerText||'',canvas:document.querySelectorAll('canvas').length}))
console.log(JSON.stringify(info));await p.screenshot({path:'D:/高级数据库/高级数据库/大作业项目/docs/evidence-v4/full-range-overview.png'});await b.close()
