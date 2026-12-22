#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工作台深分页对照：证据10旧SQL vs 先取20个订单号再关联；校验完整20行顺序/数值、接口耗时、首次深跳与游标连续翻页。"""
import argparse, json, os, statistics, sys, time, urllib.request
from pathlib import Path
import pymysql
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'scripts'))
from generate_shop_history import guard_target

def api(base, method, path, token=None, body=None, timeout=120):
    data=json.dumps(body).encode() if body is not None else None
    req=urllib.request.Request(base+path,data=data,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
    t0=time.perf_counter()
    try:
        with urllib.request.urlopen(req,timeout=timeout) as r: return r.status,json.load(r),round((time.perf_counter()-t0)*1000,2)
    except urllib.error.HTTPError as e:
        return e.code,json.load(e),round((time.perf_counter()-t0)*1000,2)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--api',required=True); ap.add_argument('--port',type=int,required=True)
    ap.add_argument('--project',required=True); ap.add_argument('--expected-server-uuid',required=True)
    ap.add_argument('--password',default=os.environ.get('MYSQL_ROOT_PASSWORD',''))
    ap.add_argument('--out',default=str(ROOT/'docs/evidence-v3/deep-pagination.txt'))
    ap.add_argument('--offset',type=int,default=500000)
    a=ap.parse_args()
    conn=pymysql.connect(host='127.0.0.1',port=a.port,user='root',password=a.password,database='daily_shop',charset='utf8mb4',autocommit=True)
    cur=conn.cursor()
    guard_target(argparse.Namespace(host='127.0.0.1',port=a.port,project=a.project,expected_server_uuid=a.expected_server_uuid,database='daily_shop'),cur)
    base=a.api; lines=[]
    def log(s): print(s); lines.append(str(s))
    h=api(base,'GET','/health')[1]
    if (h.get('data') or {}).get('instanceId')!=a.project: raise SystemExit(f'API identity mismatch {h}')
    st,b,_=api(base,'POST','/auth/login',body={'loginName':'clerk','password':'Passw0rd!'})
    assert st==200,b; tok=b['data']['token']
    cols="o.id, o.buyer_id, u.login_name AS buyer_name, o.request_key, o.request_hash, o.status, o.total_amount, o.created_at, o.settled_at, o.settled_amount, o.settled_by, (SELECT COUNT(*) FROM order_item oi WHERE oi.order_id=o.id) AS item_count"
    cur.execute('SELECT COUNT(*) FROM shop_order'); total_orders=cur.fetchone()[0]
    base_offset=a.offset if total_orders > a.offset+20 else max(20,(total_orders//40)*20)
    cases=[('no_filter',base_offset,''),('status_completed',max(20,(base_offset*4)//5//20*20),"AND o.status='COMPLETED'"),('recent_created',min(1000,max(0,base_offset//2)),"AND o.created_at>='2025-01-01 00:00:00'")]
    for name,offset,where in cases:
        old=f"""SELECT {cols} FROM shop_order o JOIN app_user u ON u.id=o.buyer_id WHERE 1=1 {where}
                ORDER BY o.created_at DESC,o.id DESC LIMIT 20 OFFSET %s"""
        new=f"""SELECT {cols} FROM (SELECT o.id,o.created_at FROM shop_order o WHERE 1=1 {where}
                ORDER BY o.created_at DESC,o.id DESC LIMIT 20 OFFSET %s) pid
                JOIN shop_order o ON o.id=pid.id JOIN app_user u ON u.id=o.buyer_id
                ORDER BY pid.created_at DESC,pid.id DESC"""
        def run(sql,runs=3):
            ts=[]
            for _ in range(runs):
                t0=time.perf_counter(); cur.execute(sql,(offset,)); r=cur.fetchall(); ts.append((time.perf_counter()-t0)*1000)
            return round(statistics.median(ts),2),r
        to,ro=run(old); tn,rn=run(new)
        assert len(ro)==len(rn)==20 and ro==rn,(name,len(ro),len(rn))
        log(f'SQL case={name} offset={offset} rows={len(ro)} identical=True old_median_ms={to} candidate_median_ms={tn} first={ro[0][0]} last={ro[-1][0]}')
        cur.execute('EXPLAIN ANALYZE '+old,(offset,)); log('EXPLAIN old '+name+':\n'+'\n'.join(str(x[0]) for x in cur.fetchall()))
        cur.execute('EXPLAIN ANALYZE '+new,(offset,)); log('EXPLAIN candidate '+name+':\n'+'\n'.join(str(x[0]) for x in cur.fetchall()))
    # API: first deep jump vs cursor continuation (offset 499999 page then cursor next)
    times=[]
    target_page=base_offset//20
    page_param=target_page
    for _ in range(4):
        st,b,ms=api(base,'GET',f'/staff/orders?page={page_param}&limit=20',tok); times.append(ms)
        assert st==200,b
    page_items=b['data']['items']; assert len(page_items)==20
    # compare API items to candidate SQL at offset 500000
    cur.execute("SELECT o.id FROM (SELECT id,created_at FROM shop_order ORDER BY created_at DESC,id DESC LIMIT 20 OFFSET %s) pid JOIN shop_order o ON o.id=pid.id ORDER BY pid.created_at DESC,pid.id DESC",(base_offset,))
    sql_ids=[str(r[0]) for r in cur.fetchall()]
    assert [str(x['id']) for x in page_items]==sql_ids,(sql_ids,[x['id'] for x in page_items])
    log(f'API deep jump page={page_param} offset={base_offset} status=200 rows=20 order_matches_sql=True times_ms={times} median_ms={round(statistics.median(times),2)}')
    st,prev,_=api(base,'GET',f'/staff/orders?page={max(0,page_param-1)}&limit=20',tok)
    assert st==200 and len(prev['data']['items'])==20
    next_cursor=prev['data']['nextCursor']; assert next_cursor
    st,byid,_=api(base,'GET',f'/staff/orders?page=0&limit=20',tok)
    cur_times=[]
    for _ in range(4):
        st,cb,ms=api(base,'GET',f'/staff/orders?page=0&limit=20&cursor={"%7C".join(next_cursor.split("|"))}',tok); cur_times.append(ms)
        assert st==200,cb
    # compare ids from cursor response with page25000
    log(f'API cursor continuation from page{max(0,page_param-1)} nextCursor: status=200 rows={len(cb["data"]["items"])} matches_target_page_ids={[str(x["id"]) for x in cb["data"]["items"]]==sql_ids} times_ms={cur_times} median_ms={round(statistics.median(cur_times),2)}')
    assert [str(x['id']) for x in cb['data']['items']]==sql_ids
    out=Path(a.out); out.parent.mkdir(parents=True,exist_ok=True); out.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('written',out)
if __name__=='__main__':
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    main()
