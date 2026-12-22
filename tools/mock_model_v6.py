#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地模拟模型（OpenAI-compatible）仅用于验证后端模型→白名单工具→结果上下文链路，不是真实模型。"""
import json, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_RANGE = {'from': '2026-11-21T16:00:00.000Z', 'to': '2026-12-21T16:00:00.000Z'}

def context_from_system(messages):
    ctx = {}
    for m in messages:
        if m.get('role') == 'system':
            txt = m.get('content', '')
            idx = txt.find('页面上下文与商品目录：')
            if idx >= 0:
                try: ctx = json.loads(txt[idx + len('页面上下文与商品目录：'):])
                except Exception: pass
    return ctx

def product_id(question, ctx):
    for p in ctx.get('catalog', []):
        if p.get('name') and p['name'] in question:
            return str(p['id'])
    return None

def answer_payload(body):
    messages = body.get('messages', [])
    if messages and messages[-1].get('role') == 'tool':
        try:
            payload = json.loads(messages[-1].get('content', '{}'))
            rows = payload.get('rows') or []
            filters = payload.get('filters') or {}
            return {'role': 'assistant', 'content': f"模拟模型已按只读工具结果回答（{len(rows)} 行，排序参数 {filters.get('sortBy', '-')}/{filters.get('sortDirection', '-')}）。"}
        except Exception:
            return {'role': 'assistant', 'content': '模拟模型已完成只读查询。'}
    ctx = context_from_system(messages)
    q = ''
    for m in messages:
        if m.get('role') == 'user': q = m.get('content', '')
    conv = ctx.get('conversation') or {}
    frm = conv.get('from') or ctx.get('from') or DEFAULT_RANGE['from']
    to = conv.get('to') or ctx.get('to') or DEFAULT_RANGE['to']
    tool = 'countByType'; args = {'source': 'LIVE', 'from': frm, 'to': to}
    if '那' in q and conv.get('metric') in ('salesAmount', 'salesUnits'):
        tool = 'completedSales'
        args.update({'ranking': False, 'topK': 10, 'sortBy': 'salesAmount' if conv.get('metric') == 'salesAmount' else 'soldUnits', 'sortDirection': 'desc'})
        pid = product_id(q, ctx)
        if pid is None:
            target = q.replace('那', '').replace('呢', '').replace('？', '').replace('?', '').strip()
            for p in ctx.get('catalog', []):
                if p.get('name') and (p['name'] in target or target in p['name']):
                    pid = str(p['id']); break
        if pid:
            args['itemKey'] = pid
    elif '销售额' in q or '卖了多少钱' in q or '实收' in q:
        tool = 'completedSales'; args['ranking'] = any(x in q for x in ('排行', '排名', '前三', '最低', '最高', '三款'))
        args['topK'] = 3 if ('三' in q) else (1 if ('最高' in q or '最低' in q or '哪款' in q) else 10)
        args['sortBy'] = 'salesAmount'
        args['sortDirection'] = 'asc' if ('最低' in q or '最少' in q) else 'desc'
        pid = product_id(q, ctx)
        if pid is None and ('那洗衣液呢' in q or '洗衣液' in q) and conv.get('metric') in ('salesAmount', 'salesUnits'):
            for p in ctx.get('catalog', []):
                if p.get('name') == '洗衣液': pid = str(p['id'])
            args['ranking'] = False; args['topK'] = 10
        if pid: args['itemKey'] = pid
    elif '实际卖出' in q or '实际售出' in q or '卖了多少件' in q or '销量' in q:
        tool = 'completedSales'; args['ranking'] = False; args['topK'] = 10
        args['sortBy'] = 'soldUnits'
        args['sortDirection'] = 'asc' if ('最低' in q or '最少' in q) else 'desc'
        pid = product_id(q, ctx)
        if pid is None and '那洗衣液呢' in q and conv.get('metric') in ('salesAmount', 'salesUnits'):
            for p in ctx.get('catalog', []):
                if p.get('name') == '洗衣液': pid = str(p['id'])
        if pid: args['itemKey'] = pid
    elif '人' in q and ('多少' in q or '几' in q):
        tool = 'countByType'; args['type'] = 'cart'; args['distinctSubject'] = True
        args['from'] = DEFAULT_RANGE['from']; args['to'] = DEFAULT_RANGE['to']
        pid = product_id(q, ctx)
        if pid: args['itemKey'] = pid
    else:
        args['type'] = 'cart' if '加购' in q else ('buy' if '购买' in q else 'pv')
        pid = product_id(q, ctx)
        if pid: args['itemKey'] = pid
    return {'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'call_mock_v6', 'type': 'function', 'function': {'name': tool, 'arguments': json.dumps(args, ensure_ascii=False)}}]}

LOG_PATH = None

def record(body, msg):
    if not LOG_PATH:
        return
    messages = body.get('messages', [])
    last = messages[-1] if messages else {}
    q = ''
    for m in messages:
        if m.get('role') == 'user':
            q = m.get('content', '')
    entry = {'question': q}
    if last.get('role') == 'tool':
        try:
            payload = json.loads(last.get('content', '{}'))
            entry.update({'call_phase': 'after_tool', 'tool': payload.get('tool'), 'filters': payload.get('filters'), 'rows': payload.get('rows')})
        except Exception:
            entry.update({'call_phase': 'after_tool'})
    else:
        entry.update({'call_phase': 'initial'})
        offered = {}
        for t in body.get('tools', []) or []:
            fn = t.get('function', {})
            props = fn.get('parameters', {}).get('properties', {})
            offered[fn.get('name')] = sorted(props.keys())
        entry['tools_offered'] = offered
        if msg.get('tool_calls'):
            fn = msg['tool_calls'][0].get('function', {})
            entry.update({'tool': fn.get('name'), 'arguments': fn.get('arguments')})
    with open(LOG_PATH, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')

class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stdout.write('[mock-v6] ' + (fmt % args) + '\n'); sys.stdout.flush()
    def do_POST(self):
        n = int(self.headers.get('Content-Length', '0'))
        body = json.loads(self.rfile.read(n) or b'{}')
        msg = answer_payload(body)
        record(body, msg)
        out = {'id': 'mock', 'object': 'chat.completion', 'choices': [{'index': 0, 'message': msg, 'finish_reason': 'tool_calls' if msg.get('tool_calls') else 'stop'}]}
        data = json.dumps(out, ensure_ascii=False).encode('utf-8')
        self.send_response(200); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(data))); self.end_headers(); self.wfile.write(data)

if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 58666
    if len(sys.argv) > 2:
        LOG_PATH = sys.argv[2]
    ThreadingHTTPServer(('0.0.0.0', port), H).serve_forever()
