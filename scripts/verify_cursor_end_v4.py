#!/usr/bin/env python3
import argparse, json, urllib.request
from pathlib import Path
def call(base,path,token=None):
    req=urllib.request.Request(base+path,headers={'Authorization':'Bearer '+token} if token else {})
    with urllib.request.urlopen(req,timeout=30) as r: return json.load(r)
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--api',required=True); ap.add_argument('--out',required=True); a=ap.parse_args()
    base=a.api
    tok=call(base,'/auth/login') if False else None
    req=urllib.request.Request(base+'/auth/login',data=json.dumps({'loginName':'clerk','password':'Passw0rd!'}).encode(),headers={'Content-Type':'application/json'})
    tok=json.load(urllib.request.urlopen(req))['data']['token']
    lines=[]
    def log(s): print(s); lines.append(s)
    tests=[('all',None,'','',83,5),('all',None,'','',97,17),('cancelled',None,'CANCELLED','',20,20)]
    for name,_,status,_,limit,expected_last in tests:
        q='limit=%d'%limit+(('&status='+status) if status else '')
        first=call(base,'/staff/orders?page=0&'+q,tok)['data']; total=first['totalCount']
        last_idx=(total-1)//limit; prev_idx=last_idx-1
        last=call(base,'/staff/orders?page=%d&%s'%(last_idx,q),tok)['data']
        prev=call(base,'/staff/orders?page=%d&%s'%(prev_idx,q),tok)['data']
        pc=prev.get('nextCursor'); assert pc, (name,limit,'prev missing cursor')
        cur=call(base,'/staff/orders?page=0&%s&cursor=%s'%(q,urllib.parse.quote(pc,safe='')),tok)['data']
        cur_last=call(base,'/staff/orders?page=0&%s&cursor=%s'%(q,urllib.parse.quote(last.get('nextCursor') or '')),tok) if last.get('nextCursor') else None
        log(f'case={name} status={status} limit={limit} total={total} last_page_index={last_idx} last_rows={len(last["items"])} expected_last={expected_last} last_nextCursor={last.get("nextCursor")} prev_cursor_ok={bool(pc)} cursor_rows={len(cur["items"])} cursor_nextCursor={cur.get("nextCursor")} ids_match={[x["id"] for x in last["items"]]==[x["id"] for x in cur["items"]]}')
        assert len(last['items'])==expected_last and last.get('nextCursor') is None
        assert len(cur['items'])==expected_last and cur.get('nextCursor') is None
        assert [x['id'] for x in last['items']]==[x['id'] for x in cur['items']]
    Path(a.out).write_text('\n'.join(lines)+'\n',encoding='utf-8')
if __name__=='__main__':
    import urllib.parse
    main()
