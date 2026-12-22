#!/usr/bin/env python3
"""第六轮规则助手回归：保留原 26 项并新增销售额排序/时段/追问单位/问法误报用例。"""
import argparse, json, urllib.request, urllib.error
from pathlib import Path
from datetime import datetime, timezone, timedelta
RANGE={'from':'2026-11-21T16:00:00.000Z','to':'2026-12-21T16:00:00.000Z'}
def call(base,path,obj=None,token=None):
    data=json.dumps(obj,ensure_ascii=False).encode() if obj is not None else None
    req=urllib.request.Request(base+path,data=data,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
    try:
        with urllib.request.urlopen(req,timeout=40) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        try: return json.load(e)
        except Exception: return {'code':str(e.code),'raw':e.read().decode('utf-8','ignore')[:200]}
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--api',required=True); ap.add_argument('--out',required=True); ap.add_argument('--today',default=None); a=ap.parse_args()
    bj = timezone(timedelta(hours=8))
    today = datetime.strptime(a.today, '%Y-%m-%d').date() if a.today else datetime.now(bj).date()
    near7_start = (today - timedelta(days=6)).isoformat(); near7_end = today.isoformat()
    base=a.api; tok=call(base,'/auth/login',{'loginName':'ops','password':'Passw0rd!'})['data']['token']
    results=[]; fails=[]
    def ask(q,ctx=None,extra=None):
        p={'question':q,'source':'LIVE',**RANGE}
        if ctx: p['context']=ctx
        if extra: p.update(extra)
        return call(base,'/ops/assistant/query',p,tok).get('data') or {}
    def rec(q,d,expect,forbid=None):
        ans=d.get('answer','')
        ok=all(str(x) in ans for x in expect) and not any(str(x) in ans for x in (forbid or []))
        results.append({'q':q,'answer':ans,'tool':d.get('tool'),'rows':len(d.get('rows') or []),'expect':expect,'forbid':forbid or [],'ok':ok})
        if not ok: fails.append({'q':q,'answer':ans,'expect':expect,'forbid':forbid or []})
        return d
    def rec_order(q,d,ordered,forbid=None):
        ans=d.get('answer','')
        pos=[ans.find(str(x)) for x in ordered]
        ok=all(p>=0 for p in pos) and pos==sorted(pos) and not any(str(x) in ans for x in (forbid or []))
        results.append({'q':q,'answer':ans,'tool':d.get('tool'),'rows':len(d.get('rows') or []),'expectOrdered':ordered,'forbid':forbid or [],'ok':ok})
        if not ok: fails.append({'q':q,'answer':ans,'expectOrdered':ordered,'forbid':forbid or []})
        return d
    # 原 26 项
    d=rec('抽纸被加入购物车多少次？',ask('抽纸被加入购物车多少次？'),['1272','次'],['全店']); cartctx=d.get('context')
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
    ex={'categoryKey':'1','hour':19,'eventType':'cart'}
    rec('抽纸加购多少次？(纸品19点)',ask('抽纸加购多少次？',None,ex),['111'])
    d=rec('纸品加购多少次？',ask('纸品加购多少次？',None,ex),['254']); pc=d.get('context')
    rec('同一小时全店呢？',ask('同一小时全店呢？',pc,ex),['1366'])
    rec('抽纸下单购买几次？',ask('抽纸下单购买几次？'),['1252'])
    d=rec('抽纸实际卖出了多少件？',ask('抽纸实际卖出了多少件？'),['1762']); sc=d.get('context')
    rec('卖了多少钱？',ask('卖了多少钱？',sc),['17443.80'])
    rec('2026年12月1日全店实际卖出多少件？',ask('2026年12月1日全店实际卖出多少件？'),['844','19425.60'])
    rec('今天购买高峰在哪个时段',ask('今天购买高峰在哪个时段'),['高峰'],['未找到','2026-11-22'])
    rec('近7天购买高峰在哪个时段',ask('近7天购买高峰在哪个时段'),[near7_start,near7_end,'高峰'])
    rec('购买最多的三个商品是什么',ask('购买最多的三个商品是什么'),['抽纸 1252'])
    d=rec('抽纸和洗衣液分别加购多少次？',ask('抽纸和洗衣液分别加购多少次？'),['抽纸','洗衣液']); tc=d.get('context')
    rec('两款趋势如何？',ask('两款趋势如何？',tc),['抽纸','洗衣液','1272','1101'])
    rec('咖啡购买高峰在哪个时段？',ask('咖啡购买高峰在哪个时段？'),['未找到','咖啡'])
    rec('抽纸和咖啡分别加购多少次？',ask('抽纸和咖啡分别加购多少次？'),['抽纸','未找到','咖啡'])
    rec('洗衣液呢？(无上文)',ask('洗衣液呢？'),['请说明'])
    # 第六轮新增：销售额排序/最高单款/全店小时
    rec('销售额最高的前三款商品是什么？',ask('销售额最高的前三款商品是什么？'),['洗衣液 57974.70','洗发水 34231.40','砧板 27613.90'],['抽纸 17443.80 元；'])
    rec('哪款商品销售额最高？',ask('哪款商品销售额最高？'),['洗衣液','57974.70'],['未找到'])
    rec('销量最高的前三款商品是什么？',ask('销量最高的前三款商品是什么？'),['抽纸 1762'],['未找到'])
    rec('全店实际卖出多少件？(19点)',ask('全店实际卖出多少件？',None,{'hour':19}),['1300','28433.00'],['18011','404565.90'])
    rec('全店销售额前三名(19点)',ask('全店销售额前三名',None,{'hour':19}),['全店','19 时'],['全天'])
    rec('全店销量前三名(忽略个人筛选)',ask('全店销量前三名',None,{'subjectKey':'1'}),['抽纸'])
    # 追问单位/指标
    d=rec('抽纸实际卖出了多少件？',ask('抽纸实际卖出了多少件？'),['1762']); c=d.get('context')
    rec('那洗衣液呢？(件)',ask('那洗衣液呢？',c),['1453','件'],['下单','次'])
    d=rec('抽纸卖了多少钱？',ask('抽纸卖了多少钱？'),['17443.80']); c=d.get('context')
    rec('那洗衣液呢？(金额)',ask('那洗衣液呢？',c),['57974.70','元'],['下单','次'])
    d=rec('有多少人加购了抽纸？',ask('有多少人加购了抽纸？'),['1184','位']); c=d.get('context')
    rec('那洗衣液呢？(人数)',ask('那洗衣液呢？',c),['1034','位'],['1101'])
    rec('洗衣液和抽纸销售额相差多少？',ask('洗衣液和抽纸销售额相差多少？'),['洗衣液','40530.90','元'])
    # 问法误报
    for q,exp in [('抽纸和洗衣液，谁加购得更多？',['171']),('全店有多少位顾客加购过商品？',['7614']),('全店加购最多的商品是哪款？',['抽纸'])]:
        rec(q,ask(q),exp,['未找到'])
    for q in ['可乐加购多少次？','苹果加购了多少次？','不存在的商品加购多少次？']:
        rec(q,ask(q),['未找到','商品'])
    rec('抽纸和可乐加购分别多少次？',ask('抽纸和可乐加购分别多少次？'),['抽纸','未找到','可乐'])
    rec('抽纸转化率是多少？',ask('抽纸转化率是多少？'),['请说明'],['未找到'])
    rec('今天取消了几笔订单？',ask('今天取消了几笔订单？'),['请说明'],['未找到'])
    # 第六轮补充：最低排行、销售额占比、实收同口径、日期差、当前分类引导
    rec_order('实售件数最低的三款商品是什么？',ask('实际卖出件数最低的三款商品是什么？'),['隔热手套 278','指甲剪 341','锅铲 364'],['洗衣液 57974.70','最高的商品'])
    rec_order('销售额最低的三款商品是什么？',ask('销售额最低的三款商品是什么？'),['挂钩 3633.30','指甲剪 5080.90','隔热手套 6366.20'],['洗衣液 57974.70','最高的商品'])
    rec('销售额最低的商品',ask('销售额最低的商品是哪款？'),['挂钩','3633.30'],['57974.70'])
    rec_order('加购最少的商品排行',ask('加购最少的三款商品是什么？'),['最少的前 3 款商品','隔热手套','指甲剪','锅铲'],['最多的前'])
    rec_order('分类加购最少',ask('哪个分类加购最少？'),['加购最少的分类','厨房用品 1205','居家日用 1342','餐饮器具 1777'],['加购最多的分类'])
    rec_order('分类加购最多(保留)',ask('哪个分类加购最多？'),['加购最多的分类','纸品 2905'],['加购最少的分类'])
    rec('抽纸销售额占全店多少',ask('抽纸销售额占全店多少？'),['4.31%','17443.80','404565.90'])
    rec('当前分类无选择引导',ask('当前分类加购多少次？'),['没有选中的分类','请先'],['当前范围','未找到'])
    d=rec('抽纸实际卖出了多少件？',ask('抽纸实际卖出了多少件？'),['1762']); c=d.get('context')
    rec('昨天和今天相差多少',ask('昨天和今天相差多少？',c),['昨天','今天','件'],['请说明','两个商品'])
    # 今天实收与店员实收同口径
    clerk_tok=call(base,'/auth/login',{'loginName':'clerk','password':'Passw0rd!'})['data']['token']
    rec_data=call(base,'/staff/orders/receipts?day='+today.isoformat()+'&page=0&limit=1',token=clerk_tok).get('data') or {}
    d=ask('今天实收多少钱？'); ans=d.get('answer','')
    amt=f"{float(rec_data.get('dayAmount') or 0):.2f}"
    ok_receipt=(amt in ans or (float(rec_data.get('dayAmount') or 0)==0 and '没有完成收款' in ans)) and '请说明' not in ans and '店员实收同口径' in ans and '受权限与范围限制' in ans and '仅统计已完成且已结算订单' in ans
    results.append({'q':'今天实收多少钱？','answer':ans,'expect':['店员实收同口径','权限与范围限制',amt],'ok':ok_receipt})
    if not ok_receipt: fails.append({'q':'今天实收多少钱？','answer':ans,'expect':['same as staff receipts',amt]})
    # 所有首屏推荐均独立可答（不出现未找到/请说明）
    suggestions=['抽纸被加入购物车多少次？','有多少人加购了抽纸？','抽纸被浏览了多少次？','抽纸被收藏了多少次？','洗衣液被加入购物车多少次？','加购最多的前三款是什么？','全店哪天加购最多？','购买最多的三个商品是什么？','哪个分类购买最多？','全店加购多少次？','抽纸几点加购最多？','今天购买高峰在哪个时段？','近7天购买高峰在哪个时段？','抽纸哪天加购最多？','抽纸每天加购趋势如何？','抽纸实际卖出了多少件？','抽纸卖了多少钱？','抽纸下单购买几次？','2026年12月1日全店实际卖出多少件？','销售额最高的前三款商品是什么？']
    for q in suggestions:
        d=ask(q); ans=d.get('answer','')
        ok=bool(ans) and '未找到' not in ans and '请说明' not in ans
        results.append({'q':q,'answer':ans,'tool':d.get('tool'),'suggestionOk':ok})
        if not ok: fails.append({'q':q,'answer':ans,'expect':['独立可答']})
    out={'checked':len(results),'failed':len(fails),'fails':fails,'results':results}
    Path(a.out).write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('checked',len(results),'failed',len(fails))
    for f in fails: print('FAIL',f)
    raise SystemExit(1 if fails else 0)
if __name__=='__main__': main()
