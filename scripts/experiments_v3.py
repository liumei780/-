#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本店百万订单数据库实验（仅新的隔离环境；在只读基线副本 schema 上建索引比较）。

不修改 daily_shop 数据或索引：
- 在同一个隔离 MySQL 实例中新建一次性副本 schema（默认 daily_shop_idxlab_v3），复制
  shop_order / order_status_history / behavior_event；已存在则拒绝覆盖。
- 比较历史实收查询、缺凭证检查、深分页/游标同页、购买高峰 24 桶、索引构建时间/空间。
- 输出实际 EXPLAIN ANALYZE、结果行数/金额/首末编号、5 次耗时中位数到 evidence/v3-experiments.txt。
"""
import argparse
import hashlib
import json
import os
import statistics
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'evidence' / 'v3-experiments.txt'
LINES = []


def log(msg=''):
    print(msg)
    LINES.append(str(msg))


def timed(cur, sql, args=None, runs=5):
    times = []
    result = None
    for _ in range(runs):
        t0 = time.perf_counter()
        cur.execute(sql, args or ())
        result = cur.fetchall()
        times.append((time.perf_counter() - t0) * 1000)
    return statistics.median(times), times, result


def explain(cur, sql, args=None):
    cur.execute('EXPLAIN ANALYZE ' + sql, args or ())
    return '\n'.join(str(r[0]) for r in cur.fetchall())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default=os.environ.get('DB_HOST', '127.0.0.1'))
    ap.add_argument('--port', type=int, default=int(os.environ['MYSQL_PRIMARY_PORT']) if os.environ.get('MYSQL_PRIMARY_PORT') else None)
    ap.add_argument('--user', default='root')
    ap.add_argument('--password', default=os.environ.get('MYSQL_ROOT_PASSWORD', ''))
    ap.add_argument('--project', default=None)
    ap.add_argument('--expected-server-uuid', default=None)
    ap.add_argument('--clone-schema', default='daily_shop_idxlab_v3')
    args = ap.parse_args()
    if not args.port or not args.password:
        raise SystemExit('--port and MYSQL_ROOT_PASSWORD required')
    # Reuse generator target guard: isolated env/project/port/server_uuid/disk.
    sys.path.insert(0, str(ROOT / 'scripts'))
    from generate_shop_history import guard_target
    ns = argparse.Namespace(host=args.host, port=args.port, project=args.project,
                            expected_server_uuid=args.expected_server_uuid)
    conn = pymysql.connect(host=args.host, port=args.port, user=args.user, password=args.password,
                           database='daily_shop', charset='utf8mb4', autocommit=True)
    cur = conn.cursor()
    guard_target(ns, cur)
    clone = args.clone_schema
    if not clone.replace('_', '').isalnum() or clone == 'daily_shop':
        raise SystemExit('invalid clone schema name')
    cur.execute("SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name=%s", (clone,))
    if cur.fetchone()[0]:
        raise SystemExit(f'clone schema {clone} already exists; refusing to overwrite/reuse')
    OUT.parent.mkdir(parents=True, exist_ok=True)
    def db(name):
        return pymysql.connect(host=args.host, port=args.port, user=args.user, password=args.password,
                               database=name, charset='utf8mb4', autocommit=True)
    log(f'== environment ==\nproject={os.environ.get("COMPOSE_PROJECT_NAME")} port={args.port} clone={clone}')
    cur.execute("SELECT @@server_uuid, NOW(3)")
    log('server=' + str(cur.fetchone()))
    log('== source row counts (read-only) ==')
    for t in ('shop_order', 'order_status_history', 'behavior_event'):
        cur.execute(f'SELECT COUNT(*) FROM daily_shop.{t}')
        log(f'{t}={cur.fetchone()[0]}')
    # date range: latest completed settled day in dataset (computed, no hardcoded result values)
    cur.execute("""SELECT DATE(DATE_ADD(COALESCE(MAX(settled_at), NOW()), INTERVAL 8 HOUR)) FROM daily_shop.shop_order""")
    max_settled_bj_day = cur.fetchone()[0]
    end_day = max_settled_bj_day if isinstance(max_settled_bj_day, date) else datetime.strptime(str(max_settled_bj_day), '%Y-%m-%d').date()
    start_day = end_day - timedelta(days=6)
    # use a historical day with many completed receipts: pick completed day with max count
    cur.execute("""SELECT DATE(DATE_ADD(settled_at, INTERVAL 8 HOUR)) d, COUNT(*) c, SUM(settled_amount) s
                   FROM daily_shop.shop_order WHERE status='COMPLETED' AND settled_at IS NOT NULL
                   AND settled_by IS NOT NULL AND settled_amount=total_amount
                   GROUP BY d ORDER BY c DESC LIMIT 1""")
    busy = cur.fetchone()
    busy_day, busy_count = busy[0], busy[1]
    if not isinstance(busy_day, date):
        busy_day = datetime.strptime(str(busy_day), '%Y-%m-%d').date()
    log(f'busy_settled_day={busy_day} completed_receipts={busy_count}')
    # ---------- clone schema ----------
    t0 = time.perf_counter()
    cur.execute(f'CREATE DATABASE {clone} CHARACTER SET utf8mb4')
    for t in ('shop_order', 'order_status_history', 'behavior_event'):
        cur.execute(f'CREATE TABLE {clone}.{t} LIKE daily_shop.{t}')
        cur.execute(f'INSERT INTO {clone}.{t} SELECT * FROM daily_shop.{t}')
    log(f'clone copied in {time.perf_counter()-t0:.2f}s')
    c = db(clone); cc = c.cursor()
    def day_bounds(d):
        # Beijing day -> UTC naive half-open
        start_bj = datetime(d.year, d.month, d.day)
        from_utc = start_bj - timedelta(hours=8)
        to_utc = from_utc + timedelta(days=1)
        return from_utc, to_utc
    frm, to = day_bounds(busy_day)
    receipt_sql = """SELECT COUNT(*) cnt, COALESCE(SUM(settled_amount),0) amt
                     FROM shop_order WHERE status='COMPLETED' AND settled_at IS NOT NULL
                     AND settled_by IS NOT NULL AND settled_amount=total_amount
                     AND settled_at >= %s AND settled_at < %s"""
    receipt_page_sql = """SELECT id, buyer_id, settled_at, settled_amount FROM shop_order
                          WHERE status='COMPLETED' AND settled_at IS NOT NULL AND settled_by IS NOT NULL
                          AND settled_amount=total_amount AND settled_at >= %s AND settled_at < %s
                          ORDER BY settled_at DESC, id DESC LIMIT 20"""
    date_fn_sql = """SELECT COUNT(*) cnt, COALESCE(SUM(settled_amount),0) amt FROM shop_order
                     WHERE status='COMPLETED' AND settled_at IS NOT NULL AND settled_by IS NOT NULL
                     AND settled_amount=total_amount AND DATE(DATE_ADD(settled_at, INTERVAL 8 HOUR))=%s"""
    missing_sql = """SELECT COUNT(*) FROM order_status_history h WHERE h.to_status='COMPLETED'
                     AND h.created_at >= %s AND h.created_at < %s AND EXISTS (
                       SELECT 1 FROM shop_order o WHERE o.id=h.order_id AND h.to_status='COMPLETED'
                       AND (o.settled_at IS NULL OR o.settled_by IS NULL OR o.settled_amount IS NULL))"""
    log('\n== BEFORE new indexes ==')
    cur_t, times, res_before = timed(cc, receipt_sql, (frm, to))
    log(f'receipts count/sum result={res_before} median_ms={cur_t:.2f} runs={[round(x,2) for x in times]}')
    log('EXPLAIN ANALYZE receipt count/sum:\n' + explain(cc, receipt_sql, (frm, to)))
    t_fn, _, res_fn = timed(cc, date_fn_sql, (busy_day,), runs=3)
    log(f'DATE() function result={res_fn} median_ms={t_fn:.2f}')
    log('EXPLAIN ANALYZE DATE() function:\n' + explain(cc, date_fn_sql, (busy_day,)))
    t_miss, _, res_miss = timed(cc, missing_sql, (frm, to), runs=3)
    log(f'missing-receipt check result={res_miss} median_ms={t_miss:.2f}')
    log('EXPLAIN ANALYZE missing-receipt check:\n' + explain(cc, missing_sql, (frm, to)))
    # deep pagination: offset 499999 previous row vs offset 500000 page (20 rows)
    page_sql = """SELECT id, created_at FROM shop_order ORDER BY created_at DESC, id DESC LIMIT 20 OFFSET %s"""
    t_prev, _, r499999 = timed(cc, page_sql, (499999,), runs=3)
    t_cur, _, r500000 = timed(cc, page_sql, (500000,), runs=5)
    # cursor based on previous row at offset 499999: target page offset 500000 starts after row 499999
    anchor = r499999[0]
    cursor_sql = """SELECT id, created_at FROM shop_order
                    WHERE created_at < %s OR (created_at = %s AND id < %s)
                    ORDER BY created_at DESC, id DESC LIMIT 20"""
    t_cursor, _, r_cursor = timed(cc, cursor_sql, (anchor[1], anchor[1], anchor[0]), runs=5)
    log(f'\n== deep pagination ==')
    log(f'previous row offset=499999 first={r499999[0]} median_ms={t_prev:.2f}')
    log(f'offset=500000 first={r500000[0]} last={r500000[-1]} median_ms={t_cur:.2f}')
    log(f'cursor after previous row first={r_cursor[0]} last={r_cursor[-1]} median_ms={t_cursor:.2f}')
    log(f'cursor==offset500000 identical={r_cursor == r500000} rows={len(r500000)}')
    log('EXPLAIN ANALYZE offset=500000:\n' + explain(cc, page_sql, (500000,)))
    log('EXPLAIN ANALYZE cursor:\n' + explain(cc, cursor_sql, (anchor[1], anchor[1], anchor[0])))
    # peaks: 7 days behavior buy counts by Beijing hour, using existing index
    peak_from, _ = day_bounds(start_day)
    _, peak_to = day_bounds(end_day)
    peak_sql = """SELECT HOUR(DATE_ADD(event_at, INTERVAL 8 HOUR)) h, COUNT(*) c FROM behavior_event
                  WHERE source='LIVE' AND event_type='buy' AND event_at >= %s AND event_at < %s
                  GROUP BY h ORDER BY h"""
    peak_noidx_sql = """SELECT HOUR(DATE_ADD(event_at, INTERVAL 8 HOUR)) h, COUNT(*) c
                        FROM behavior_event IGNORE INDEX (idx_behavior_type_time)
                        WHERE source='LIVE' AND event_type='buy' AND event_at >= %s AND event_at < %s
                        GROUP BY h ORDER BY h"""
    log(f'\n== purchase peaks {start_day}..{end_day} ==')
    t_pk, _, r_pk = timed(cc, peak_sql, (peak_from, peak_to), runs=5)
    t_pk_no, _, r_pk_no = timed(cc, peak_noidx_sql, (peak_from, peak_to), runs=3)
    log(f'with idx_behavior_type_time rows={len(r_pk)} total={sum(x[1] for x in r_pk)} median_ms={t_pk:.2f}')
    log(f'IGNORE INDEX rows={len(r_pk_no)} total={sum(x[1] for x in r_pk_no)} median_ms={t_pk_no:.2f}')
    log(f'peak results identical={r_pk == r_pk_no} buckets={[(int(h), int(c)) for h, c in r_pk]}')
    log('EXPLAIN ANALYZE peaks (default):\n' + explain(cc, peak_sql, (peak_from, peak_to)))
    log('EXPLAIN ANALYZE peaks (IGNORE idx_behavior_type_time):\n' + explain(cc, peak_noidx_sql, (peak_from, peak_to)))
    # ---------- add indexes on clone only ----------
    log('\n== ADD INDEX on isolated clone ==')
    def size_of(schema, table):
        cc.execute("""SELECT COALESCE(data_length,0), COALESCE(index_length,0) FROM information_schema.tables
                      WHERE table_schema=%s AND table_name=%s""", (schema, table))
        return tuple(cc.fetchone())
    before_sizes = {t: size_of(clone, t) for t in ('shop_order', 'order_status_history', 'behavior_event')}
    log('before data/index bytes=' + str(before_sizes))
    ddl = [
        ('idx_order_settled_status', 'shop_order', 'ALTER TABLE shop_order ADD INDEX idx_order_settled_status (status, settled_at, id)'),
        ('idx_history_to_created_order', 'order_status_history', 'ALTER TABLE order_status_history ADD INDEX idx_history_to_created_order (to_status, created_at, order_id)'),
        ('idx_order_created_id', 'shop_order', 'ALTER TABLE shop_order ADD INDEX idx_order_created_id (created_at, id)'),
    ]
    for name, table, stmt in ddl:
        t0 = time.perf_counter()
        cc.execute(stmt)
        dt = time.perf_counter() - t0
        log(f'CREATE {name} on {table}: {dt:.2f}s')
    cc.execute('ANALYZE TABLE shop_order, order_status_history, behavior_event')
    cc.fetchall()
    after_sizes = {t: size_of(clone, t) for t in ('shop_order', 'order_status_history', 'behavior_event')}
    log('after data/index bytes=' + str(after_sizes))
    log('\n== AFTER new indexes ==')
    cur_t2, times2, res_after = timed(cc, receipt_sql, (frm, to))
    log(f'receipts count/sum result={res_after} identical={res_after==res_before} median_ms={cur_t2:.2f} runs={[round(x,2) for x in times2]}')
    log('EXPLAIN ANALYZE receipt count/sum (after):\n' + explain(cc, receipt_sql, (frm, to)))
    t_miss2, _, res_miss2 = timed(cc, missing_sql, (frm, to), runs=5)
    log(f'missing-receipt check result={res_miss2} identical={res_miss2==res_miss} median_ms={t_miss2:.2f}')
    log('EXPLAIN ANALYZE missing-receipt check (after):\n' + explain(cc, missing_sql, (frm, to)))
    cur_t3, _, res_page_after = timed(cc, receipt_page_sql, (frm, to), runs=5)
    cur_t4, _, res_page_after_old = timed(
        cc, receipt_page_sql.replace('FROM shop_order', 'FROM shop_order IGNORE INDEX (idx_order_settled_status)'),
        (frm, to), runs=3)
    log(f'receipt page 20 rows after index median_ms={cur_t3:.2f}; IGNORE new index median_ms={cur_t4:.2f}; identical={res_page_after==res_page_after_old}')
    log('EXPLAIN ANALYZE receipt page (after):\n' + explain(cc, receipt_page_sql, (frm, to)))
    t_prev2, _, r_prev2 = timed(cc, page_sql, (499999,), runs=3)
    t_cur2, _, r_cur2 = timed(cc, page_sql, (500000,), runs=5)
    anchor2 = r_prev2[0]
    t_cursor2, _, r_cursor2 = timed(cc, cursor_sql, (anchor2[1], anchor2[1], anchor2[0]), runs=5)
    log(f'deep page offset=500000 median_ms={t_cur2:.2f}; cursor median_ms={t_cursor2:.2f}; identical={r_cur2==r_cursor2 and r_cur2==r500000}')
    log('EXPLAIN ANALYZE offset=500000 (after):\n' + explain(cc, page_sql, (500000,)))
    log('EXPLAIN ANALYZE cursor (after):\n' + explain(cc, cursor_sql, (anchor2[1], anchor2[1], anchor2[0])))
    # write overhead: 200 synthetic inserts into clone behavior_event before/after index? index now present; measure simple insert transaction
    t0 = time.perf_counter()
    cc.execute('START TRANSACTION')
    for i in range(200):
        cc.execute("""INSERT INTO behavior_event(source,subject_key,item_key,category_key,event_type,event_at,batch_id,seed_batch_id,event_key)
                      VALUES('LIVE','__lab_probe__','1','1','pv',NOW(3),NULL,NULL,%s)""", (f'LAB_PROBE:{i}',))
    cc.execute('ROLLBACK')
    log(f'200 probe inserts rolled back on clone with indexes: {time.perf_counter()-t0:.3f}s')
    log('\n== note ==\nAll DDL/DML above ran only on schema ' + clone + '; daily_shop was not modified. Clone schema is left for inspection (not dropped).')
    OUT.write_text('\n'.join(LINES) + '\n', encoding='utf-8')
    print('written', OUT)


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    main()
