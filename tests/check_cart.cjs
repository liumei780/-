const path=require('node:path');
const project=path.resolve(__dirname,'..');
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict');
function run(page,http,output) {
const js=fs.readFileSync(path.join(project,'frontend','src','views',page+'.vue'),'utf8').split('<script setup>')[1].split('</script>')[0].replace(/^import .*$/gm,'')
return vm.runInNewContext(js+";("+output+")",{ref:value=>({value}),useRouter:()=>({push(){}}),ElMessage:{success(){},warning(){}},http,onMounted(){}})
}
(async()=>{
let keys=new Set(),attempts=0;
const shop=run("ShopView",{post:async(url,body)=>{keys.add(body.requestKey);if(++attempts===1)throw Error('lost response');return {}}},"{quickAdd}")
await shop.quickAdd({id:2});await shop.quickAdd({id:2})
console.log("quick add response lost then retry: requests=",attempts,"distinct keys=",keys.size)
for(const mode of ['lost_request','lost_response','slow','read_error']){
let release,qty=1
const c=run("CartView",{
get:async()=>{if(mode==='read_error') throw Error('network');return {data:{items:[{id:2,qty}]}}},
patch:async()=>{if(mode==='slow')await new Promise(r=>{release=r});if(mode==='lost_response'||mode==='slow')qty=2;if(mode!=='slow')throw Error('network');return {data:{items:[{id:2,qty}]}}}
},"{changeQty,pendingQty,cartSyncFailed,cart}")
const update=c.changeQty({id:2,version:1,qty:2},2);assert.equal(c.pendingQty.value,1);if(release)release();await update;assert.equal(c.pendingQty.value,0)
if(mode!=='read_error')assert.equal(c.cart.value.items[0].qty,qty);assert.equal(c.cartSyncFailed.value,mode==='read_error')
console.log(mode,'OK','qty=',c.cart.value.items[0]?.qty,'cartSyncFailed=',c.cartSyncFailed.value)
}
assert.equal(keys.size,1,'An ambiguous network failure followed by retry reused no key')
})().catch(err=>{console.error(err);process.exitCode=1})
