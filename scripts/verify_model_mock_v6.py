#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第六轮模型路径验证：使用本地模拟 OpenAI-compatible 服务回放固定 tool_calls，验证模型→白名单工具→上下文链路。
说明：本脚本不访问任何真实模型服务，不产生付费调用；结果仅证明代码链路与工具参数/结果，不等同于真实模型效果。"""
import argparse, json, urllib.request
from pathlib import Path

RANGE = {'from': '2026-11-21T16:00:00.000Z', 'to': '2026-12-21T16:00:00.000Z'}

def call(base, path, obj=None, token=None):
    data = json.dumps(obj, ensure_ascii=False).encode() if obj is not None else None
    req = urllib.request.Request(base + path, data=data, headers={'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + token} if token else {})})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--api', required=True); ap.add_argument('--out', required=True); a = ap.parse_args()
    base = a.api
    tok = call(base, '/auth/login', {'loginName': 'ops', 'password': 'Passw0rd!'})['data']['token']
    checks = []
    def ask(q, ctx=None):
        p = {'question': q, 'source': 'LIVE', **RANGE}
        if ctx is not None: p['context'] = ctx
        return call(base, '/ops/assistant/query', p, tok).get('data') or {}
    def check(name, cond, detail):
        checks.append({'name': name, 'ok': bool(cond), 'detail': detail})

    d = ask('销售额最低的三款商品是什么？')
    rows = d.get('rows') or []; f = d.get('filters') or {}
    check('sales_amount_ascending_ranking',
          d.get('engine') == 'model' and not d.get('degraded') and d.get('tool') == 'completedSales'
          and f.get('sortBy') == 'salesAmount' and f.get('sortDirection') == 'asc' and f.get('topK') == 3
          and [str(r.get('productId')) for r in rows] == ['15', '24', '29']
          and [r.get('productName') for r in rows] == ['挂钩', '指甲剪', '隔热手套']
          and [round(float(r.get('salesAmount') or 0), 2) for r in rows] == [3633.30, 5080.90, 6366.20],
          {'question': '销售额最低的三款商品是什么？', 'tool': d.get('tool'), 'filters': f, 'rows': rows, 'context': d.get('context'), 'engine': d.get('engine'), 'degraded': d.get('degraded')})

    d = ask('有多少人加购了抽纸？')
    rows = d.get('rows') or []; f = d.get('filters') or {}
    check('distinct_people_count',
          d.get('engine') == 'model' and not d.get('degraded') and d.get('tool') == 'countByType'
          and f.get('distinctSubject') is True and f.get('type') == 'cart' and str(f.get('itemKey')) == '1'
          and rows and int(rows[0].get('count') or 0) == 1184
          and rows[0].get('unit') == '人' and rows[0].get('productName') == '抽纸'
          and (d.get('context') or {}).get('metric') == 'people',
          {'question': '有多少人加购了抽纸？', 'tool': d.get('tool'), 'filters': f, 'rows': rows, 'context': d.get('context')})

    d1 = ask('抽纸实际卖出了多少件？')
    c1 = d1.get('context') or {}
    d2 = ask('那洗衣液呢？', c1)
    r1 = d1.get('rows') or []; r2 = d2.get('rows') or []; f2 = d2.get('filters') or {}
    c2 = d2.get('context') or {}
    check('followup_sales_units_context',
          d1.get('engine') == 'model' and not d1.get('degraded') and d2.get('engine') == 'model' and not d2.get('degraded')
          and d1.get('tool') == 'completedSales' and d2.get('tool') == 'completedSales'
          and r1 and int(r1[0].get('soldUnits') or 0) == 1762 and r1[0].get('productName') == '抽纸'
          and c1.get('metric') == 'salesUnits'
          and (c1.get('productNames') or {}).get('1') == '抽纸'
          and str(f2.get('itemKey')) == '2' and f2.get('sortBy') == 'soldUnits'
          and r2 and int(r2[0].get('soldUnits') or 0) == 1453 and r2[0].get('productName') == '洗衣液'
          and c2.get('metric') == 'salesUnits' and c2.get('recentProductIds') == [1, 2]
          and c2.get('from') == c1.get('from') and c2.get('to') == c1.get('to'),
          {'first': {'question': '抽纸实际卖出了多少件？', 'filters': d1.get('filters'), 'rows': r1, 'context': c1},
           'followup': {'question': '那洗衣液呢？', 'filters': f2, 'rows': r2, 'context': c2}})

    d1 = ask('抽纸卖了多少钱？')
    c1 = d1.get('context') or {}
    d2 = ask('那洗衣液呢？', c1)
    r1 = d1.get('rows') or []; r2 = d2.get('rows') or []; f2 = d2.get('filters') or {}
    c2 = d2.get('context') or {}
    check('followup_sales_amount_context',
          d1.get('engine') == 'model' and not d1.get('degraded') and d2.get('engine') == 'model' and not d2.get('degraded')
          and r1 and round(float(r1[0].get('salesAmount') or 0), 2) == 17443.80 and r1[0].get('productName') == '抽纸'
          and c1.get('metric') == 'salesAmount'
          and str(f2.get('itemKey')) == '2' and f2.get('sortBy') == 'salesAmount'
          and r2 and round(float(r2[0].get('salesAmount') or 0), 2) == 57974.70 and r2[0].get('productName') == '洗衣液'
          and c2.get('metric') == 'salesAmount' and c2.get('recentProductIds') == [1, 2],
          {'first': {'question': '抽纸卖了多少钱？', 'filters': d1.get('filters'), 'rows': r1, 'context': c1},
           'followup': {'question': '那洗衣液呢？', 'filters': f2, 'rows': r2, 'context': c2}})

    fails = [c for c in checks if not c['ok']]
    out = {'mode': 'simulated_model_replay', 'note': '本地模拟模型返回固定 tool_calls；仅验证模型路径白名单工具/参数/上下文链路，未调用真实模型，未产生付费调用。',
           'checked': len(checks), 'failed': len(fails), 'checks': checks}
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('model-mock checked', len(checks), 'failed', len(fails))
    for c in fails: print('FAIL', c['name'], json.dumps(c['detail'], ensure_ascii=False))
    raise SystemExit(1 if fails else 0)

if __name__ == '__main__':
    main()
