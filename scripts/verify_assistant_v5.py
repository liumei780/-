#!/usr/bin/env python3
import argparse, json, urllib.request, urllib.error
from pathlib import Path
def call(base, path, obj=None, token=None):
    data=json.dumps(obj,ensure_ascii=False).encode() if obj is not None else None
    req=urllib.request.Request(base+path,data=data,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
    with urllib.request.urlopen(req,timeout=40) as r: return json.load(r)
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--api',required=True); ap.add_argument('--out',required=True); a=ap.parse_args()
    base=a.api; tok=call(base,'/auth/login',{'loginName':'ops','password':'Passw0rd!'})['data']['token']
    def ask(q,ctx=None,extra=None):
        p={'question':q,'source':'LIVE'}
        if ctx: p['context']=ctx
        if extra: p.update(extra)
        return call(base,'/ops/assistant/query',p,tok).get('data') or {}
    results=[]; fails=[]
    def rec(q,d,expect):
        ans=d.get('answer','')
        ok=all(str(x) in ans for x in expect)
        results.append({'q':q,'answer':ans,'tool':d.get('tool'),'rowCount':len(d.get('rows') or []),'expect':expect,'ok':ok})
        if not ok: fails.append((q,ans,expect))
        return d
    d=rec('抽纸被加入购物车多少次？',ask('抽纸被加入购物车多少次？'),['1272','次']); cartctx=d.get('context')
    rec('有多少人加购了抽纸？',ask('有多少人加购了抽纸？'),['1184','位'])
    rec('抽纸被浏览了几次？',ask('抽纸被浏览了几次？'),['1295'])
    rec('收藏呢？',ask('收藏呢？',cartctx),['61'])
    rec('占全店多少？',ask('占全店多少？',cartctx),['7.78%','16360','1272'])
    d=rec('那洗衣液呢？',ask('那洗衣液呢？',cartctx),['1101']); c2=d.get('context')
    rec('差多少？',ask('差多少？',c2),['171','抽纸','洗衣液'])
    rec('加购最多的前三款是什么？',ask('加购最多的前三款是什么？'),['抽纸 1272','洗衣液 1101','洗洁精 971'])
    rec('全店哪天加购最多？',ask('全店哪天加购最多？'),['12 月 12 日','948'])
    rec('抽纸哪天加购最多？',ask('抽纸哪天加购最多？'),['11 月 22 日','70'])
    rec('抽纸几点加购最多？',ask('抽纸几点加购最多？'),['19 点到 20 点','111'])
    ex={'categoryKey':'1','hour':19,'from':'2026-11-21T16:00:00.000Z','to':'2026-12-21T16:00:00.000Z','eventType':'cart'}
    rec('抽纸加购多少次？(纸品19点)',ask('抽纸加购多少次？',None,ex),['111'])
    d=rec('纸品加购多少次？',ask('纸品加购多少次？',None,ex),['254']); pc=d.get('context')
    rec('同一小时全店呢？',ask('同一小时全店呢？',pc,ex),['1366'])
    rec('抽纸下单购买几次？',ask('抽纸下单购买几次？'),['1252'])
    d=rec('抽纸实际卖出了多少件？',ask('抽纸实际卖出了多少件？'),['1762']); sc=d.get('context')
    rec('卖了多少钱？',ask('卖了多少钱？',sc),['17443.80'])
    rec('2026年12月1日全店实际卖出多少件？',ask('2026年12月1日全店实际卖出多少件？'),['844','19425.60'])
    rec('今天购买高峰在哪个时段',ask('今天购买高峰在哪个时段'),['2026-12-21','高峰'])
    rec('近7天购买高峰在哪个时段',ask('近7天购买高峰在哪个时段'),['2026-12-15','2026-12-21','高峰'])
    rec('购买最多的三个商品是什么',ask('购买最多的三个商品是什么'),['抽纸 1252'])
    d=rec('抽纸和洗衣液分别加购多少次？',ask('抽纸和洗衣液分别加购多少次？'),['抽纸','洗衣液']); tc=d.get('context')
    rec('两款趋势如何？',ask('两款趋势如何？',tc),['抽纸','洗衣液','1272','1101'])
    rec('咖啡购买高峰在哪个时段？',ask('咖啡购买高峰在哪个时段？'),['未找到','咖啡'])
    rec('抽纸和咖啡分别加购多少次？',ask('抽纸和咖啡分别加购多少次？'),['抽纸','未找到','咖啡'])
    rec('洗衣液呢？(无上文)',ask('洗衣液呢？'),['请说明'])
    out={'checked':len(results),'failed':len(fails),'results':results}
    Path(a.out).write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('checked',len(results),'failed',len(fails))
    for f in fails: print('FAIL',f)
    raise SystemExit(1 if fails else 0)
if __name__=='__main__': main()
