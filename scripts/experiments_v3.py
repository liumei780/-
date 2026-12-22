#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本店百万订单数据库实验 v3（仅新的隔离环境；独立实验库副本；自动两次独立复测）。

修复：新建副本后先删除继承自 V011 的三条目标索引，断言无目标索引基准；每次使用新命名实验库；
日期函数与半开区间在相同索引条件下对照；高峰补齐 24 桶；写入代价在同一副本表加索引前后测；
两次独立复测的逻辑结果必须完全相等，否则退出失败。业务库只读，副本内才建表/建索引/回滚探针。
"""
import argparse, json, os, shutil, statistics, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path
import pymysql

ROOT = Path(__file__).resolve().parent.parent
TARGET_INDEXES = {'idx_order_settled_status', 'idx_history_to_created_order', 'idx_order_created_id'}
LINES = []
RESULTS = []

def log(msg=''):
    print(msg); LINES.append(str(msg))

def timed(cur, sql, args=None, runs=5):
    times = []; result = None
    for _ in range(runs):
        t0 = time.perf_counter(); cur.execute(sql, args or ()); result = cur.fetchall(); times.append((time.perf_counter()-t0)*1000)
    return round(statistics.median(times), 2), result

def rows(cur, sql, args=None):
    cur.execute(sql, args or ()); return cur.fetchall()

def explain(cur, sql, args=None):
    cur.execute('EXPLAIN ANALYZE ' + sql, args or ()); return '\n'.join(str(r[0]) for r in cur.fetchall())

def run_once(args, schema):
    admin = pymysql.connect(host=args.host, port=args.port, user='root', password=args.password, charset='utf8mb4', autocommit=True)
    ac = admin.cursor()
    if not schema.replace('_','').isalnum() or schema == 'daily_shop':
        raise SystemExit('invalid clone schema')
    ac.execute("SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name=%s", (schema,))
    if ac.fetchone()[0]: raise SystemExit(f'clone schema {schema} exists; refusing reuse')
    ac.execute(f'CREATE DATABASE {schema} CHARACTER SET utf8mb4')
    for t in ('shop_order','order_status_history','behavior_event'):
        ac.execute(f'CREATE TABLE {schema}.{t} LIKE daily_shop.{t}')
        ac.execute(f'INSERT INTO {schema}.{t} SELECT * FROM daily_shop.{t}')
    c = pymysql.connect(host=args.host, port=args.port, user='root', password=args.password, database=schema, charset='utf8mb4', autocommit=True)
    cc = c.cursor()
    # Remove inherited V011 indexes inside the disposable clone only; assert clean baseline.
    for idx in sorted(TARGET_INDEXES):
        cc.execute("SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema=%s AND index_name=%s", (schema, idx))
        if cc.fetchone()[0]:
            table = 'order_status_history' if idx == 'idx_history_to_created_order' else 'shop_order'
            cc.execute(f'ALTER TABLE {table} DROP INDEX {idx}')
    inherited = rows(cc, "SELECT DISTINCT index_name FROM information_schema.statistics WHERE table_schema=%s AND index_name IN ('idx_order_settled_status','idx_history_to_created_order','idx_order_created_id')", (schema,))
    assert inherited == (), f'baseline still has target indexes: {inherited}'
    counts = {}
    for t in ('shop_order','order_status_history','behavior_event'):
        counts[t] = rows(cc, f'SELECT COUNT(*) FROM {t}')[0][0]
    log(f'== clone {schema} baseline indexes={sorted(r[0] for r in rows(cc, "SELECT DISTINCT index_name FROM information_schema.statistics WHERE table_schema=%s AND table_name=\'shop_order\'", (schema,)))} counts={counts} ==')
    # Pick a completed day with the most receipts (computed from data, no hardcoded date).
    cur0 = admin.cursor()
    cur0.execute("""SELECT DATE(DATE_ADD(settled_at, INTERVAL 8 HOUR)) d, COUNT(*) c FROM daily_shop.shop_order
                   WHERE status='COMPLETED' AND settled_at IS NOT NULL AND settled_by IS NOT NULL AND settled_amount=total_amount
                   GROUP BY d ORDER BY c DESC LIMIT 1""")
    busy_day, busy_count = cur0.fetchone()
    if not isinstance(busy_day, date): busy_day = datetime.strptime(str(busy_day), '%Y-%m-%d').date()
    def bounds(d):
        start = datetime(d.year,d.month,d.day) - timedelta(hours=8)
        return start, start + timedelta(days=1)
    frm, to = bounds(busy_day)
    receipt_sql = """SELECT COUNT(*) cnt, COALESCE(SUM(settled_amount),0) amt FROM shop_order
                     WHERE status='COMPLETED' AND settled_at IS NOT NULL AND settled_by IS NOT NULL AND settled_amount=total_amount
                     AND settled_at >= %s AND settled_at < %s"""
    date_fn_sql = """SELECT COUNT(*) cnt, COALESCE(SUM(settled_amount),0) amt FROM shop_order
                     WHERE status='COMPLETED' AND settled_at IS NOT NULL AND settled_by IS NOT NULL AND settled_amount=total_amount
                     AND DATE(DATE_ADD(settled_at, INTERVAL 8 HOUR))=%s"""
    missing_sql = """SELECT COUNT(*) FROM order_status_history h WHERE h.to_status='COMPLETED'
                     AND h.created_at >= %s AND h.created_at < %s AND EXISTS (
                       SELECT 1 FROM shop_order o WHERE o.id=h.order_id AND o.status='COMPLETED' AND h.to_status='COMPLETED'
                       AND (o.settled_at IS NULL OR o.settled_by IS NULL OR o.settled_amount IS NULL))"""
    # write probe on same clone table before indexes
    def write_probe(label):
        # Probe the same table that receives idx_history_to_created_order (not an unrelated table).
        t0=time.perf_counter(); cc.execute('START TRANSACTION')
        for i in range(100):
            cc.execute("""INSERT INTO order_status_history(order_id,from_status,to_status,actor_id,created_at)
                          VALUES(%s,NULL,'PENDING',1,NOW(3))""",(900000000+i,))
        cc.execute('ROLLBACK'); return round((time.perf_counter()-t0)*1000,2)
    probe_before = write_probe('before')
    r_before_t, r_before = timed(cc, receipt_sql, (frm,to))
    r_date_before_t, r_date_before = timed(cc, date_fn_sql, (busy_day,), runs=3)
    r_miss_before_t, r_miss_before = timed(cc, missing_sql, (frm,to), runs=3)
    assert r_before == r_date_before, (r_before, r_date_before)
    # deep paging target offset: full sample 500000; smaller smoke validates with derived middle offset to keep 20-row page available
    target_offset = 500000 if counts['shop_order'] > 500020 else max(20, (counts['shop_order'] // 40) * 20)
    page_sql = "SELECT id,created_at FROM shop_order ORDER BY created_at DESC,id DESC LIMIT 20 OFFSET %s"
    t_prev, r499999 = timed(cc, page_sql, (target_offset - 1,), runs=3)
    t_500, r500 = timed(cc, page_sql, (target_offset,), runs=3)
    anchor = r499999[0]
    cursor_sql = """SELECT id,created_at FROM shop_order WHERE created_at < %s OR (created_at=%s AND id < %s)
                    ORDER BY created_at DESC,id DESC LIMIT 20"""
    t_cur, rcur = timed(cc, cursor_sql, (anchor[1],anchor[1],anchor[0]), runs=3)
    assert len(r500)==20 and rcur == r500, 'cursor rows must equal target offset rows'
    # peaks: full 24 buckets zero-filled; compare index vs IGNORE
    cur0.execute("SELECT COALESCE(MAX(DATE(DATE_ADD(event_at, INTERVAL 8 HOUR))), DATE(NOW())) FROM daily_shop.behavior_event WHERE source='LIVE'")
    end_day=cur0.fetchone()[0]
    if not isinstance(end_day,date): end_day=datetime.strptime(str(end_day),'%Y-%m-%d').date()
    start_day=end_day-timedelta(days=6); pf,_=bounds(start_day); _,pt=bounds(end_day)
    peak_sql = """SELECT HOUR(DATE_ADD(event_at, INTERVAL 8 HOUR)) h, COUNT(*) c FROM behavior_event
                  WHERE source='LIVE' AND event_type='buy' AND event_at >= %s AND event_at < %s GROUP BY h ORDER BY h"""
    peak_ign = """SELECT HOUR(DATE_ADD(event_at, INTERVAL 8 HOUR)) h, COUNT(*) c FROM behavior_event IGNORE INDEX (idx_behavior_type_time)
                  WHERE source='LIVE' AND event_type='buy' AND event_at >= %s AND event_at < %s GROUP BY h ORDER BY h"""
    p_t, p_rows = timed(cc, peak_sql, (pf,pt), runs=5)
    pi_t, pi_rows = timed(cc, peak_ign, (pf,pt), runs=3)
    def full24(rs):
        m={i:0 for i in range(24)}
        for h,c in rs: m[int(h)]=int(c)
        return [(i,m[i]) for i in range(24)]
    p_full=full24(p_rows); pi_full=full24(pi_rows)
    assert len(p_full)==24 and p_full==pi_full
    assert sum(c for _,c in p_full)==sum(int(c) for _,c in p_rows)
    peak_total=sum(c for _,c in p_full); max_c=max(c for _,c in p_full); peak_hours=[h for h,c in p_full if c==max_c] if max_c>0 else []
    # ---- add all indexes on clone ----
    sizes_before={t: rows(cc,"SELECT COALESCE(data_length,0),COALESCE(index_length,0) FROM information_schema.tables WHERE table_schema=%s AND table_name=%s",(schema,t))[0] for t in ('shop_order','order_status_history','behavior_event')}
    ddl=[('idx_order_settled_status','shop_order','ALTER TABLE shop_order ADD INDEX idx_order_settled_status (status,settled_at,id)'),
         ('idx_order_created_id','shop_order','ALTER TABLE shop_order ADD INDEX idx_order_created_id (created_at,id)'),
         ('idx_history_to_created_order','order_status_history','ALTER TABLE order_status_history ADD INDEX idx_history_to_created_order (to_status,created_at,order_id)')]
    build_times={}
    for name,table,stmt in ddl:
        t0=time.perf_counter(); cc.execute(stmt); build_times[name]=round(time.perf_counter()-t0,2)
    cc.execute('ANALYZE TABLE shop_order, order_status_history, behavior_event'); cc.fetchall()
    sizes_after={t: rows(cc,"SELECT COALESCE(data_length,0),COALESCE(index_length,0) FROM information_schema.tables WHERE table_schema=%s AND table_name=%s",(schema,t))[0] for t in ('shop_order','order_status_history','behavior_event')}
    r_after_t, r_after = timed(cc, receipt_sql, (frm,to))
    date_after_t, date_after = timed(cc, date_fn_sql, (busy_day,), runs=3)
    r_miss_after_t, r_miss_after = timed(cc, missing_sql, (frm,to), runs=5)
    assert r_after == r_before and date_after == r_before and r_miss_after == r_miss_before
    probe_after = write_probe('after')
    t_500_after, r500_after = timed(cc, page_sql, (target_offset,), runs=5)
    t_cur_after, rcur_after = timed(cc, cursor_sql, (anchor[1],anchor[1],anchor[0]), runs=5)
    assert r500_after == r500 and rcur_after == r500
    # logical signature for two-run equality (no timings)
    sig = {
        'busyDay': str(busy_day), 'busyCount': int(busy_count),
        'receiptBefore': [int(r_before[0][0]), str(r_before[0][1])], 'receiptAfter': [int(r_after[0][0]), str(r_after[0][1])],
        'dateFnSame': r_date_before == r_before and date_after == r_before,
        'missing': [int(r_miss_before[0][0]), int(r_miss_after[0][0])],
        'deepFirstLast': [r500[0], r500[-1]], 'cursorSame': rcur == r500 and rcur_after == r500,
        'peaksTotal': peak_total, 'peakHours': peak_hours, 'buckets': p_full, 'peaksIndexSame': p_full == pi_full,
        'counts': counts, 'targetOffset': target_offset,
    }
    log(f'run {schema}: busy_day={busy_day} receipts={r_before} before_ms={r_before_t} after_ms={r_after_t} '
        f'dateFn before_ms={r_date_before_t} after_ms={date_after_t} same={sig["dateFnSame"]}')
    log(f'missing before_ms={r_miss_before_t} after_ms={r_miss_after_t} same={r_miss_before==r_miss_after}')
    log(f'deep offset={target_offset} before_ms={t_500} after_ms={t_500_after} cursor_first_ms={t_cur} cursor_after_ms={t_cur_after} same={sig["cursorSame"]} first={r500[0]} last={r500[-1]}')
    log(f'deep offset499999 anchor={anchor} median_ms={t_prev}')
    log(f'peaks total={peak_total} hours={len(p_full)} nonzero_sql_rows={len(p_rows)} peak_hours={peak_hours} max={max_c} with_idx_ms={p_t} ignore_ms={pi_t} same={sig["peaksIndexSame"]}')
    log(f'build_times={build_times} sizes_before={sizes_before} sizes_after={sizes_after} write_probe_100_ms before={probe_before} after={probe_after}')
    log('EXPLAIN receipt before:\n' + explain(cc, receipt_sql, (frm,to)))
    log('EXPLAIN date() after:\n' + explain(cc, date_fn_sql, (busy_day,)))
    log('EXPLAIN receipt after:\n' + explain(cc, receipt_sql, (frm,to)))
    log('EXPLAIN missing after:\n' + explain(cc, missing_sql, (frm,to)))
    log('EXPLAIN deep cursor after:\n' + explain(cc, cursor_sql, (anchor[1],anchor[1],anchor[0])))
    cc.close(); c.close(); cur0.close(); ac.close(); admin.close()
    return sig

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--host',default=os.environ.get('DB_HOST','127.0.0.1'))
    ap.add_argument('--port',type=int,default=int(os.environ['MYSQL_PRIMARY_PORT']) if os.environ.get('MYSQL_PRIMARY_PORT') else None)
    ap.add_argument('--password',default=os.environ.get('MYSQL_ROOT_PASSWORD',''))
    ap.add_argument('--project',default=None)
    ap.add_argument('--expected-server-uuid',required=True)
    ap.add_argument('--clone-schema-prefix',default='daily_shop_idxlab_v3')
    ap.add_argument('--runs',type=int,default=2)
    a=ap.parse_args()
    if not a.port or not a.password: raise SystemExit('port and MYSQL_ROOT_PASSWORD required')
    sys.path.insert(0, str(ROOT/'scripts'))
    from generate_shop_history import guard_target
    conn=pymysql.connect(host=a.host,port=a.port,user='root',password=a.password,database='daily_shop',charset='utf8mb4',autocommit=True)
    cur=conn.cursor()
    guard_target(argparse.Namespace(host=a.host,port=a.port,project=a.project,expected_server_uuid=a.expected_server_uuid,database='daily_shop'),cur)
    cur.execute("SELECT @@server_uuid"); log('server_uuid='+str(cur.fetchone()[0]))
    log(f'docker_host_disk_free_gb={shutil.disk_usage(ROOT).free/1024**3:.2f}')
    results=[]
    stamp=datetime.now().strftime('%H%M%S')
    for i in range(a.runs):
        schema=f'{a.clone_schema_prefix}_{stamp}_r{i+1}'
        sig=run_once(a,schema)
        results.append(sig)
    if a.runs>=2:
        for i in range(1,len(results)):
            if results[i]!=results[0]:
                raise SystemExit(f'FAIL: independent rerun logical result differs: run1={results[0]} run{i+1}={results[i]}')
        log(f'PASS: {a.runs} independent runs produced identical logical results')
    out=ROOT/'evidence'/'v3-experiments.txt'; out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text('\n'.join(LINES)+'\n',encoding='utf-8')
    log('written '+str(out))

if __name__=='__main__':
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    main()
