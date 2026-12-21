#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读核验隔离样本：时间一致性、跨日结转、库存净变动与连续性、行为/演示批次；不修改任何数据。"""
import argparse, os, sys
from pathlib import Path
import pymysql
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from generate_shop_history import guard_target

OUT = ROOT / 'docs' / 'evidence-v3' / 'sample-validation.txt'

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default=os.environ.get('DB_HOST', '127.0.0.1'))
    ap.add_argument('--port', type=int, default=int(os.environ['MYSQL_PRIMARY_PORT']) if os.environ.get('MYSQL_PRIMARY_PORT') else None)
    ap.add_argument('--project', default=None)
    ap.add_argument('--expected-server-uuid', default=None)
    ap.add_argument('--password', default=os.environ.get('MYSQL_ROOT_PASSWORD', ''))
    ap.add_argument('--out', default=str(OUT))
    args = ap.parse_args()
    if not args.port or not args.password:
        raise SystemExit('port and MYSQL_ROOT_PASSWORD required')
    conn = pymysql.connect(host=args.host, port=args.port, user='root', password=args.password,
                           database='daily_shop', charset='utf8mb4', autocommit=True)
    cur = conn.cursor()
    guard_target(argparse.Namespace(host=args.host, port=args.port, project=args.project,
                                    expected_server_uuid=args.expected_server_uuid), cur)
    out = []
    def q(label, sql, params=()):
        cur.execute(sql, params) if params else cur.execute(sql)
        rows = cur.fetchall()
        out.append(f'{label}: {rows}')
        print(label, rows)
    out.append('== v3 isolated sample read-only validation ==')
    q('batches', "SELECT id,batch_code,status,expected_orders,actual_orders,cursor_day,LEFT(rule_version,10) FROM seed_batch ORDER BY id")
    q('orders_by_batch_status', "SELECT seed_batch_id,status,COUNT(*),MIN(id),MAX(id) FROM shop_order GROUP BY seed_batch_id,status ORDER BY seed_batch_id,status")
    q('totals', "SELECT COUNT(*),COUNT(DISTINCT id),SUM(total_amount) FROM shop_order")
    q('items_histories', "SELECT (SELECT COUNT(*) FROM order_item),(SELECT COUNT(*) FROM order_status_history)")
    q('timing_orders_before_any_user_reg', "SELECT COUNT(*) FROM shop_order o JOIN app_user u ON u.id=o.buyer_id WHERE o.created_at<u.created_at")
    q('timing_behavior_before_user_reg', "SELECT COUNT(*) FROM behavior_event e JOIN app_user u ON CAST(u.id AS CHAR)=e.subject_key WHERE e.event_at<u.created_at")
    q('timing_receipt_before_actor_reg', "SELECT COUNT(*) FROM shop_order o JOIN app_user u ON u.id=o.settled_by WHERE o.status='COMPLETED' AND o.settled_at<u.created_at")
    q('timing_demo_accounts', "SELECT id,login_name,created_at FROM app_user WHERE id IN (1,2,3,4) OR login_name='hist_clerk_01' ORDER BY id")
    q('cross_day_completed', "SELECT COUNT(*) FROM shop_order WHERE seed_batch_id=1 AND status='COMPLETED' AND DATE(DATE_ADD(created_at,INTERVAL 8 HOUR))<>DATE(DATE_ADD(settled_at,INTERVAL 8 HOUR))")
    q('cross_day_cancelled', "SELECT COUNT(*) FROM shop_order o JOIN order_status_history h ON h.order_id=o.id AND h.to_status='CANCELLED' WHERE o.seed_batch_id=1 AND DATE(DATE_ADD(o.created_at,INTERVAL 8 HOUR))<>DATE(DATE_ADD(h.created_at,INTERVAL 8 HOUR))")
    q('forced_last_ms_status_rows', "SELECT COUNT(*) FROM order_status_history WHERE TIME(created_at)='15:59:59.999'")
    q('cross_day_cancel_return_movements', "SELECT COUNT(*) FROM stock_movement m JOIN shop_order o ON o.id=m.order_id WHERE m.kind='CANCEL_RETURN' AND DATE(DATE_ADD(m.created_at,INTERVAL 8 HOUR))<>DATE(DATE_ADD(o.created_at,INTERVAL 8 HOUR))")
    q('history_net_change_nonzero_products', "SELECT COUNT(*) FROM (SELECT product_id,SUM(delta) net FROM stock_movement WHERE seed_batch_id=1 GROUP BY product_id HAVING net<>0) x")
    q('history_net_change_range', "SELECT MIN(net),MAX(net) FROM (SELECT product_id,SUM(delta) net FROM stock_movement WHERE seed_batch_id=1 GROUP BY product_id) x")
    q('movement_bad_jumps', "SELECT COUNT(*) FROM (SELECT product_id,balance_after,delta,LAG(balance_after) OVER(PARTITION BY product_id ORDER BY created_at,id) pb FROM stock_movement) t WHERE pb IS NOT NULL AND pb+delta<>balance_after")
    q('movement_time_inversions', "SELECT COUNT(*) FROM (SELECT product_id,created_at,LAG(created_at) OVER(PARTITION BY product_id ORDER BY created_at,id) pt FROM stock_movement) t WHERE pt>created_at")
    q('movement_negative', "SELECT COUNT(*) FROM stock_movement WHERE balance_after<0 OR balance_after IS NULL")
    q('movement_restock_missing_batch', "SELECT COUNT(*) FROM stock_movement WHERE kind='RESTOCK' AND seed_batch_id IS NULL")
    q('inventory_mismatch_last_balance', "SELECT COUNT(*) FROM inventory i JOIN (SELECT product_id,balance_after,ROW_NUMBER() OVER(PARTITION BY product_id ORDER BY created_at DESC,id DESC) rn FROM stock_movement) s ON s.product_id=i.product_id AND s.rn=1 WHERE i.available<>s.balance_after")
    q('behavior_counts', "SELECT source,event_type,COUNT(*) FROM behavior_event GROUP BY source,event_type ORDER BY source,event_type")
    q('zero_order_users_with_events', "SELECT COUNT(*) FROM app_user u WHERE u.login_name LIKE 'hist_u_%' AND NOT EXISTS(SELECT 1 FROM shop_order o WHERE o.buyer_id=u.id) AND EXISTS(SELECT 1 FROM behavior_event e WHERE e.subject_key=CAST(u.id AS CHAR))")
    q('demo_today_summary', "SELECT status,COUNT(*),COALESCE(SUM(settled_amount),0) FROM shop_order WHERE seed_batch_id=2 AND DATE(DATE_ADD(settled_at,INTERVAL 8 HOUR))=(SELECT MAX(cursor_day) FROM seed_batch WHERE id=2) GROUP BY status ORDER BY status")
    q('demo_all_status_counts', "SELECT status,COUNT(*) FROM shop_order WHERE seed_batch_id=2 GROUP BY status ORDER BY status")
    q('demo_buyer_order_counts', "SELECT buyer_id,COUNT(*) FROM shop_order WHERE buyer_id IN (1,2) GROUP BY buyer_id ORDER BY buyer_id")
    q('seed_batch_metadata', "SELECT id,batch_code,JSON_EXTRACT(meta,'$.ruleVersion'),JSON_EXTRACT(meta,'$.baseDate'),JSON_EXTRACT(meta,'$.cutoffTime'),JSON_EXTRACT(meta,'$.orderIdStart'),JSON_EXTRACT(meta,'$.catalogHash') FROM seed_batch ORDER BY id")
    args.out = Path(args.out); args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text('\n'.join(out) + '\n', encoding='utf-8')
    conn.close()
    print('written', args.out)

if __name__ == '__main__':
    main()
