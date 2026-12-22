#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把旧日常库中的一笔旧业务订单（默认 id=24）连同明细/状态/库存流水/行为/购物车迁入全新隔离库。

- 旧库只读事务（START TRANSACTION READ ONLY），绝不修改旧库。
- 目标库必须是全新隔离项目（复用 generate_shop_history.guard_target：env/project/回环端口/server_uuid/磁盘检查）。
- 保留旧订单主键 id=24（新生成段从 1,000,001 开始），缺失收款事实保持 NULL，不回填。
- 明细/状态/流水/行为/购物车使用新自增 ID，并在 legacy_id_map 记录旧->新映射。
- 迁入后按 (created_at,id) 重算受影响商品的全部库存余额，检查无负库存且 inventory 与最后余额一致。
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
import pymysql
import pymysql.cursors

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_shop_history import guard_target, db_conn, ROOT  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--source-host', default='127.0.0.1')
    ap.add_argument('--source-port', type=int, default=3308)
    ap.add_argument('--source-user', default='root')
    ap.add_argument('--source-password', default=os.environ.get('LEGACY_SOURCE_PASSWORD', ''))
    ap.add_argument('--legacy-order-id', type=int, default=24)
    ap.add_argument('--movement-ids', default='42,43', help='已人工核对的旧流水 id 清单（逗号分隔）')
    ap.add_argument('--order-id-start', type=int, default=1000001)
    ap.add_argument('--host', default=os.environ.get('DB_HOST', '127.0.0.1'))
    ap.add_argument('--port', type=int, default=int(os.environ.get('MYSQL_PRIMARY_PORT')) if os.environ.get('MYSQL_PRIMARY_PORT') else None)
    ap.add_argument('--user', default=os.environ.get('DB_USER', 'root'))
    ap.add_argument('--password', default=os.environ.get('MYSQL_ROOT_PASSWORD') or os.environ.get('DB_PASSWORD'))
    ap.add_argument('--database', default='daily_shop')
    ap.add_argument('--project', default=None)
    ap.add_argument('--expected-server-uuid', default=None)
    args = ap.parse_args()
    if args.port is None or not args.password:
        raise SystemExit('target --port and MYSQL_ROOT_PASSWORD/--password are required')
    if not args.source_password:
        raise SystemExit('set LEGACY_SOURCE_PASSWORD (read-only source)')
    if args.legacy_order_id <= 0 or args.legacy_order_id >= args.order_id_start:
        raise SystemExit('legacy order id must be below reserved new order-id-start')

    target = db_conn(args.host, args.port, args.user, args.password, args.database)
    tcur = target.cursor()
    guard_target(args, tcur)
    src = pymysql.connect(host=args.source_host, port=args.source_port, user=args.source_user,
                          password=args.source_password, database='daily_shop', charset='utf8mb4', autocommit=False)
    scur = src.cursor(pymysql.cursors.DictCursor)
    scur.execute("START TRANSACTION READ ONLY")
    oid = args.legacy_order_id
    scur.execute("""SELECT id,buyer_id,request_key,request_hash,status,total_amount,created_at,settled_at,settled_by,settled_amount
                    FROM shop_order WHERE id=%s""", (oid,))
    order = scur.fetchone()
    if not order: raise SystemExit(f'legacy order {oid} not found in source')
    scur.execute("""SELECT id,order_id,product_id,sku_snapshot,name_snapshot,unit_price,qty,spec_snapshot,unit_snapshot,image_path_snapshot
                    FROM order_item WHERE order_id=%s ORDER BY id""", (oid,))
    order_items = scur.fetchall()
    scur.execute("""SELECT id,order_id,from_status,to_status,actor_id,created_at
                    FROM order_status_history WHERE order_id=%s ORDER BY id""", (oid,))
    histories = scur.fetchall()
    mids=[int(x) for x in args.movement_ids.split(',') if x.strip()]
    ph=','.join(['%s']*len(mids))
    scur.execute(f"""SELECT id,product_id,order_id,actor_id,kind,delta,balance_after,reason,op_key,created_at
                     FROM stock_movement WHERE id IN ({ph}) ORDER BY id""", tuple(mids))
    movements=scur.fetchall()
    if sorted(int(m['id']) for m in movements)!=sorted(mids) or int(movements[0]['order_id'] or 0)!=oid:
        raise SystemExit(f'verified legacy movement list mismatch requested={mids} found={[m["id"] for m in movements]}')
    scur.execute("SELECT id,subject_key,item_key,category_key,event_type,event_at,event_key FROM behavior_event WHERE source='LIVE' ORDER BY id")
    live_events=scur.fetchall()
    scur.execute("SELECT ci.id,ci.cart_id,ci.product_id,ci.qty,ci.version,ci.created_at,ci.updated_at,c.buyer_id FROM cart_item ci JOIN cart c ON c.id=ci.cart_id ORDER BY ci.id")
    cart_items=scur.fetchall()
    src_products={}
    pids=sorted({int(r['product_id']) for r in order_items}) or [0]
    scur.execute("SELECT id,name,spec,unit,image_path FROM product WHERE id IN (%s)" % ','.join(['%s']*len(pids)), tuple(pids))
    src_products={int(r['id']):r for r in scur.fetchall()}
    src.commit()

    tcur.execute("SELECT COUNT(*) FROM shop_order WHERE id=%s", (oid,))
    if tcur.fetchone()[0]:
        raise SystemExit(f'target already has order id={oid}; refusing duplicate migration')
    tcur.execute("SELECT COUNT(*) FROM legacy_id_map WHERE entity='shop_order' AND legacy_id=%s", (oid,))
    if tcur.fetchone()[0]:
        raise SystemExit('legacy_id_map already contains this legacy order; refusing duplicate')
    # target cart ids for buyers
    tcur.execute("SELECT id,buyer_id FROM cart")
    target_cart = {int(r[1]): int(r[0]) for r in tcur.fetchall()}
    report = {'legacyOrderId': oid, 'itemMappings': [], 'historyMappings': [], 'movementMappings': [],
              'eventMappings': [], 'cartItemMappings': [], 'recomputedProducts': []}
    try:
        # preserve old order primary key; settled_* NULL stays NULL (missing receipt fact)
        tcur.execute("""INSERT INTO shop_order(id,buyer_id,request_key,request_hash,status,total_amount,created_at,settled_at,settled_by,settled_amount,seed_batch_id)
                        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL)""",
                     (order['id'], order['buyer_id'], order['request_key'], order['request_hash'], order['status'], order['total_amount'], order['created_at'], order['settled_at'], order['settled_by'], order['settled_amount']))
        tcur.execute("""INSERT INTO legacy_id_map(entity,legacy_id,new_id,order_id,note) VALUES('shop_order',%s,%s,%s,%s)""",
                     (oid, oid, oid, '旧单原主键保留；缺失收款事实不回填'))
        # order items: snapshot name may be legacy encoding, preserve exact values
        for r in order_items:
            old_id = r['id']
            tcur.execute("""INSERT INTO order_item(order_id,product_id,sku_snapshot,name_snapshot,image_path_snapshot,spec_snapshot,unit_snapshot,unit_price,qty)
                            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                         (oid, r['product_id'], r['sku_snapshot'], r['name_snapshot'], r['image_path_snapshot'], r['spec_snapshot'], r['unit_snapshot'], r['unit_price'], r['qty']))
            new_id = tcur.lastrowid
            tcur.execute("""INSERT INTO legacy_id_map(entity,legacy_id,new_id,order_id,note) VALUES('order_item',%s,%s,%s,%s)""",
                         (old_id, new_id, oid, '旧明细快照原值保留'))
            report['itemMappings'].append([old_id, new_id])
        for r in histories:
            tcur.execute("""INSERT INTO order_status_history(order_id,from_status,to_status,actor_id,created_at)
                            VALUES(%s,%s,%s,%s,%s)""", (oid, r['from_status'], r['to_status'], r['actor_id'], r['created_at']))
            new_id = tcur.lastrowid
            tcur.execute("""INSERT INTO legacy_id_map(entity,legacy_id,new_id,order_id,note) VALUES('order_status_history',%s,%s,%s,%s)""",
                         (r['id'], new_id, oid, '旧状态历史保留'))
            report['historyMappings'].append([r['id'], new_id])
        affected_products = set()
        for r in movements:
            old_id = int(r['id'])
            tcur.execute("SELECT new_id FROM legacy_id_map WHERE entity='stock_movement' AND legacy_id=%s", (old_id,))
            mapped = tcur.fetchone()
            tcur.execute("SELECT id FROM stock_movement WHERE op_key=%s", (r['op_key'],))
            existing_by_op = tcur.fetchone()
            expected_core = (int(r['product_id']), r['order_id'], int(r['actor_id']), r['kind'], int(r['delta']), r['reason'], r['op_key'], r['created_at'])
            if mapped:
                tcur.execute("SELECT id,product_id,order_id,actor_id,kind,delta,reason,op_key,created_at FROM stock_movement WHERE id=%s", (mapped[0],))
                row = tcur.fetchone()
                if not row: raise RuntimeError(f'legacy map points to missing target movement {mapped[0]}')
                got = (int(row[0]), row[1], int(row[2]), row[3], int(row[4]), row[5], row[6], row[7])
                if got != expected_core:
                    raise RuntimeError(f'duplicate mapping identity/field mismatch legacy={old_id} target={mapped[0]} got={got} expected={expected_core}')
                new_id = mapped[0]
            elif existing_by_op:
                raise RuntimeError(f'target op_key collision without legacy map legacy={old_id} op_key={r["op_key"]} target={existing_by_op[0]}')
            else:
                tcur.execute("""INSERT INTO stock_movement(product_id,order_id,actor_id,kind,delta,balance_after,reason,op_key,created_at,seed_batch_id)
                                VALUES(%s,%s,%s,%s,%s,0,%s,%s,%s,NULL)""",
                             (r['product_id'], r['order_id'], r['actor_id'], r['kind'], r['delta'], r['reason'], r['op_key'], r['created_at']))
                new_id = tcur.lastrowid
                tcur.execute("""INSERT INTO legacy_id_map(entity,legacy_id,new_id,order_id,note) VALUES('stock_movement',%s,%s,%s,%s)""",
                             (old_id, new_id, oid, '旧库存流水迁入后按时间重算余额'))
            tcur.execute("SELECT product_id,order_id,actor_id,kind,delta,reason,op_key,created_at FROM stock_movement WHERE id=%s", (new_id,))
            tr = tcur.fetchone()
            src_fields = (int(r['product_id']), r['order_id'], int(r['actor_id']), r['kind'], int(r['delta']), r['reason'], r['op_key'], r['created_at'])
            if tuple(tr) != src_fields:
                raise RuntimeError(f'movement field assertion failed legacy={old_id} target={new_id} target={tuple(tr)} source={src_fields}')
            report['movementMappings'].append([old_id, new_id])
            affected_products.add(int(r['product_id']))
        for r in live_events:
            tcur.execute("SELECT id FROM behavior_event WHERE source='LIVE' AND event_key=%s", (r['event_key'],))
            ex = tcur.fetchone()
            if ex:
                new_id = ex[0]
            else:
                tcur.execute("""INSERT INTO behavior_event(source,subject_key,item_key,category_key,event_type,event_at,batch_id,seed_batch_id,event_key)
                                VALUES('LIVE',%s,%s,%s,%s,%s,NULL,NULL,%s)""",
                             (r['subject_key'], r['item_key'], r['category_key'], r['event_type'], r['event_at'], r['event_key']))
                new_id = tcur.lastrowid
            tcur.execute("""INSERT IGNORE INTO legacy_id_map(entity,legacy_id,new_id,order_id,note) VALUES('behavior_event',%s,%s,NULL,%s)""",
                         (r['id'], new_id, '旧本店行为保留；行为不绑定订单'))
            report['eventMappings'].append([r['id'], new_id])
        for r in cart_items:
            buyer_id = r['buyer_id']
            cart_id = target_cart.get(int(buyer_id))
            if not cart_id:
                continue
            tcur.execute("SELECT id FROM cart_item WHERE cart_id=%s AND product_id=%s", (cart_id, r['product_id']))
            ex = tcur.fetchone()
            if ex:
                new_id = ex[0]
            else:
                tcur.execute("""INSERT INTO cart_item(cart_id,product_id,qty,version,created_at,updated_at)
                                VALUES(%s,%s,%s,%s,%s,%s)""", (cart_id, r['product_id'], r['qty'], r['version'], r['created_at'], r['updated_at']))
                new_id = tcur.lastrowid
            tcur.execute("""INSERT IGNORE INTO legacy_id_map(entity,legacy_id,new_id,order_id,note) VALUES('cart_item',%s,%s,NULL,%s)""",
                         (r['id'], new_id, '旧购物车行保留'))
            report['cartItemMappings'].append([r['id'], new_id])
        # Recompute balance_after chronologically for affected products over entire target history.
        for pid in sorted(affected_products):
            tcur.execute("SELECT id,delta,created_at FROM stock_movement WHERE product_id=%s ORDER BY created_at ASC, id ASC", (pid,))
            rows = tcur.fetchall()
            balance = 0
            for mid, delta, ts in rows:
                balance += int(delta)
                if balance < 0:
                    raise RuntimeError(f'negative inventory after legacy merge product={pid} movement={mid} balance={balance}')
                tcur.execute("UPDATE stock_movement SET balance_after=%s WHERE id=%s", (balance, mid))
            tcur.execute("UPDATE inventory SET available=%s WHERE product_id=%s", (balance, pid))
            report['recomputedProducts'].append({'productId': pid, 'finalBalance': balance, 'movements': len(rows)})
        # Verify remaining legacy facts
        tcur.execute("SELECT status,settled_at,settled_by,settled_amount FROM shop_order WHERE id=%s", (oid,))
        check = tcur.fetchone()
        src_missing = order['settled_at'] is None and order['settled_by'] is None and order['settled_amount'] is None
        if check[0] != 'COMPLETED' or src_missing != all(v is None for v in check[1:]):
            raise RuntimeError(f'legacy settlement fact changed unexpectedly: {check}')
        target.commit()
        report['status'] = 'MIGRATED_ISOLATED'
        report['missingSettlementPreserved'] = check[1] is None and check[2] is None and check[3] is None
        print(json.dumps(report, ensure_ascii=False))
    except Exception:
        target.rollback()
        raise
    finally:
        src.close(); target.close()


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    main()
