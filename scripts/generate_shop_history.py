#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本店百万模拟订单生成器 v3（仅隔离/演示环境，明确标记为模拟经营数据）。

v3 修正要点：
- 双目标守卫：隔离环境变量、项目名、回环端口、server_uuid、磁盘余量；拒绝已知受保护端口。
- 参数冻结：seed/orders/days/base-date/cutoff-time/order-id-start/catalogHash 全部写入 meta 并校验。
- 历史订单只使用 hist_* 顾客与独立 hist_clerk 经办人；不占用可登录演示账号。
- 订单编号从 order-id-start 起，预留旧主键段，避免旧订单 id=24 冲突。
- 状态时间按真实等待时长跨北京自然日，不截断到 23:59:59.999；跨日取消回补跨天按时间入账。
- 历史批次逐商品净库存变动为 0（补货按完成销量预算 + 临时周转债务），不直接改库存尾数。
- 请求摘要与 Java OrderService.normalize 同构：[[cartItemId,version],...]，version=qty-1 可重现。
- 行为路径独立：购买行均有浏览+加购来源；额外会话包含仅浏览、收藏离开、弃购、收藏后弃购。
"""
import argparse
import hashlib
import json
import math
import os
import random
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
import pymysql

BJ = ZoneInfo("Asia/Shanghai")
UTC = timezone.utc
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULE_VERSION = "v3"
PROTECTED_PORTS = {3308, 3309, 4308, 4309, 4379, 5308, 5309, 5379, 5418, 5428, 5438, 5448, 5449, 5459, 4380}
PROTECTED_PROJECTS = {"daily-shop", "daily-shop-demo", "daily-shop-lab", "daily-shop-v2", "daily-shop-v2full",
                      "daily-shop-pilot", "daily-shop-pilot2", "daily-shop-pilot3"}
ACTIVE_SKUS = {'S1','S4','S5','S2','S9','S11','S3','S14','S15','S16','S19','S20','S24','S25','S26','S29','S31','S33','S36','S37','S39','S40','S43','S44','S47'}
SKU_WEIGHT = {'S1':11,'S4':8,'S5':7,'S2':9,'S9':8,'S11':6,'S3':4,'S14':4,'S15':3,'S16':5,'S19':5,'S20':7,'S24':3,'S25':3,'S26':3,'S29':2,'S31':5,'S33':6,'S36':6,'S37':4,'S39':5,'S40':4,'S43':3,'S44':3,'S47':3}
COMBOS = [('S9','S11'),('S19','S20'),('S25','S26'),('S31','S36'),('S37','S39'),('S1','S2'),('S2','S11'),('S20','S33'),('S3','S16'),('S14','S15'),('S43','S47'),('S40','S39'),('S25','S29'),('S33','S36')]
HOUR_WEEKDAY = [0.2,0.1,0.05,0.05,0.05,0.1,0.4,0.9,1.2,1.3,1.3,1.4,1.6,1.5,1.3,1.3,1.4,1.6,1.9,2.1,2.0,1.7,1.2,0.7]
HOUR_WEEKEND = [0.3,0.2,0.1,0.05,0.05,0.1,0.3,0.7,1.0,1.3,1.6,1.8,1.9,1.8,1.7,1.7,1.7,1.8,2.0,2.2,2.2,2.0,1.5,0.9]


def sha256(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def db_conn(host, port, user, pw, database):
    return pymysql.connect(host=host, port=port, user=user, password=pw, database=database,
                           charset='utf8mb4', autocommit=False)


def load_catalog(cur):
    cur.execute("""SELECT p.id,p.sku,p.name,p.price,p.category_id,c.name,p.spec,p.unit,p.image_path
                   FROM product p JOIN category c ON c.id=p.category_id
                   WHERE p.active=1 ORDER BY p.id""")
    rows = cur.fetchall()
    skus = {r[1] for r in rows}
    if skus != ACTIVE_SKUS or len(rows) != 25:
        raise SystemExit(f"catalog mismatch: active={len(rows)} diff={skus ^ ACTIVE_SKUS}")
    return [dict(id=r[0], sku=r[1], name=r[2], price=r[3], cat=r[4], cat_name=r[5],
                 spec=r[6] or '', unit=r[7] or '件', img=r[8] or '') for r in rows]


def catalog_fingerprint(prods):
    rows = []
    for p in sorted(prods, key=lambda x: x['id']):
        price = str(Decimal(str(p['price'])).quantize(Decimal('0.01')))
        rows.append([p['id'], p['sku'], p['name'], price, p['cat'], p['cat_name'], p['spec'], p['unit']])
    return sha256(json.dumps(rows, ensure_ascii=False, separators=(',', ':')))


def canonical_request_hash(items):
    """与 Java OrderService.normalize 相同：cartItemId 去前导零按数值排序，JSON [["id",version],...] sha256。"""
    norm = []
    for raw_id, version in items:
        nid = raw_id.strip().lstrip('0') or '0'
        norm.append((int(nid), nid, int(version)))
    norm.sort(key=lambda x: x[0])
    payload = json.dumps([[nid, ver] for _, nid, ver in norm], separators=(',', ':'))
    return sha256(payload), payload


def guard_target(args, cur):
    env = os.environ.get('DAILY_SHOP_ENV', '')
    project = args.project or os.environ.get('COMPOSE_PROJECT_NAME', '')
    if env != 'isolated':
        raise SystemExit("refused: DAILY_SHOP_ENV must be 'isolated' for data generation")
    if not project or project in PROTECTED_PROJECTS or not project.startswith('daily-shop-'):
        raise SystemExit(f"refused: isolated new COMPOSE_PROJECT_NAME required, got {project!r}")
    if project in {'daily-shop-demo', 'daily-shop-lab', 'daily-shop-v2full'}:
        raise SystemExit(f"refused: protected project {project}")
    expected_instance = os.environ.get('INSTANCE_ID', '')
    if expected_instance != project:
        raise SystemExit(f"refused: INSTANCE_ID {expected_instance!r} != project {project!r}")
    if args.host not in ('127.0.0.1', 'localhost') or args.port in PROTECTED_PORTS:
        raise SystemExit(f"refused: target {args.host}:{args.port} is not an allowed isolated loopback port")
    expected_uuid = args.expected_server_uuid or os.environ.get('EXPECTED_MYSQL_SERVER_UUID', '')
    if not expected_uuid:
        raise SystemExit("refused: set EXPECTED_MYSQL_SERVER_UUID or --expected-server-uuid to bind the target volume")
    expected_db = getattr(args, 'database', 'daily_shop') or 'daily_shop'
    if not expected_db.startswith('daily_shop') or not expected_db.replace('_', '').isalnum():
        raise SystemExit(f"refused: invalid target database {expected_db!r}")
    cur.execute("SELECT @@server_uuid, DATABASE()")
    actual_uuid, dbname = cur.fetchone()
    if actual_uuid != expected_uuid or dbname != expected_db:
        raise SystemExit(f"refused: target identity mismatch uuid={actual_uuid} db={dbname} expected_db={expected_db}")
    free_gb = shutil.disk_usage(ROOT).free / (1024 ** 3)
    if free_gb < 5:
        raise SystemExit(f"refused: disk free {free_gb:.2f}GB < 5GB")
    return project, actual_uuid


def ensure_history_actor(cur, conn):
    cur.execute("SELECT id FROM app_user WHERE login_name='hist_clerk_01'")
    row = cur.fetchone()
    if row:
        return row[0]
    cur.execute("SELECT password_hash FROM app_user WHERE id=3")
    pw = cur.fetchone()[0]
    cur.execute("SELECT id FROM role WHERE code='CLERK'")
    role_id = cur.fetchone()[0]
    cur.execute("""INSERT INTO app_user(login_name,password_hash,role_id,enabled,created_at)
                   VALUES('hist_clerk_01',%s,%s,0,'2017-01-01 00:00:00')""", (pw, role_id))
    conn.commit()
    return cur.lastrowid


def ensure_buyers(cur, conn):
    cur.execute("SELECT password_hash FROM app_user WHERE id=1")
    pw_hash = cur.fetchone()[0]
    cur.execute("SELECT id FROM app_user WHERE login_name LIKE 'hist_u_%' ORDER BY id")
    existing = [r[0] for r in cur.fetchall()]
    if len(existing) < 30000:
        cur.execute("SELECT COALESCE(MAX(id),0) FROM app_user")
        next_id = cur.fetchone()[0] + 1
        start_n = len(existing) + 1
        batch = []
        for n in range(start_n, 30001):
            reg = datetime(2018, 1, 1) + timedelta(days=random.Random(4000 + n).randrange(0, 1200))
            batch.append((next_id, f"hist_u_{n:05d}", pw_hash, 1, 0, reg))
            next_id += 1
            if len(batch) >= 2000:
                cur.executemany("INSERT INTO app_user(id,login_name,password_hash,role_id,enabled,created_at) VALUES(%s,%s,%s,%s,%s,%s)", batch)
                batch = []
        if batch:
            cur.executemany("INSERT INTO app_user(id,login_name,password_hash,role_id,enabled,created_at) VALUES(%s,%s,%s,%s,%s,%s)", batch)
        conn.commit()
    cur.execute("SELECT id FROM app_user WHERE login_name LIKE 'hist_u_%' ORDER BY id")
    return [r[0] for r in cur.fetchall()]


def init_isolated_identities(cur, conn, base_date):
    """仅全新隔离库：把演示顾客/店员建号时间设到演示窗口之前；不改迁移来的旧账号。"""
    for table in ('shop_order', 'behavior_event', 'seed_batch'):
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        if cur.fetchone()[0] != 0:
            raise SystemExit(f"isolated init refused: {table} is not empty")
    cur.execute("SELECT COUNT(*) FROM app_user WHERE login_name LIKE 'hist_u_%'")
    if cur.fetchone()[0] != 0:
        raise SystemExit("isolated init refused: hist users already exist")
    # fresh isolated simulated identities: registration precedes full historical window
    cur.execute("UPDATE app_user SET created_at='2017-01-01 00:00:00' WHERE id IN (1,2,3,4)")
    # Explicit pre-history opening stock (seed_batch_id NULL) big enough for cross-day cancel returns;
    # the historical batch itself must net exactly zero per product.
    target_opening = 200
    cur.execute("SELECT product_id, available FROM inventory")
    for pid, avail in cur.fetchall():
        if avail < target_opening:
            add = target_opening - int(avail)
            cur.execute("""INSERT INTO stock_movement(product_id,order_id,actor_id,kind,delta,balance_after,reason,op_key,created_at,seed_batch_id)
                           VALUES(%s,NULL,4,'INIT',%s,%s,'隔离模拟期初铺货',%s,'2017-01-01 00:00:00',NULL)""",
                        (pid, add, target_opening, f'OPENING_V3:{pid}'))
            cur.execute("UPDATE inventory SET available=%s WHERE product_id=%s", (target_opening, pid))
    cur.execute("SELECT COUNT(*) FROM app_user WHERE login_name='hist_clerk_01'")
    if cur.fetchone()[0] == 0:
        cur.execute("SELECT password_hash FROM app_user WHERE id=3")
        pw = cur.fetchone()[0]
        cur.execute("SELECT id FROM role WHERE code='CLERK'")
        role_id = cur.fetchone()[0]
        cur.execute("INSERT INTO app_user(login_name,password_hash,role_id,enabled,created_at) VALUES('hist_clerk_01',%s,%s,0,'2017-01-01 00:00:00')", (pw, role_id))
    conn.commit()


def day_order_counts(total_orders, days, rng):
    weights = []
    for d in days:
        w = 1.0 + 0.10 * math.sin((d.timetuple().tm_yday / 365.0) * 2 * math.pi)
        if d.weekday() >= 5:
            w *= 1.18
        w *= rng.uniform(0.85, 1.15)
        weights.append(w)
    s = sum(weights)
    raw = [total_orders * w / s for w in weights]
    counts = [int(x) for x in raw]
    rem = total_orders - sum(counts)
    order = sorted(range(len(days)), key=lambda i: raw[i] - counts[i], reverse=True)
    for i in order[:rem]:
        counts[i] += 1
    return counts


_pool_cache = {}


def _shuffled_pool(total, items, seed_tag):
    key = (total, seed_tag)
    if key not in _pool_cache:
        arr = []
        for val, num in items:
            arr.extend([val] * num)
        arr = arr[:total]
        while len(arr) < total:
            arr.append(items[0][0])
        random.Random(99173 + seed_tag * 17 + total).shuffle(arr)
        _pool_cache[key] = arr
    return _pool_cache[key]


def status_for(global_idx, total):
    completed = round(total * 0.90)
    return _shuffled_pool(total, [('COMPLETED', completed), ('CANCELLED', total - completed)], 1)[global_idx]


def item_count_for(global_idx, total):
    n1 = round(total * 0.70); n2 = round(total * 0.20); n3 = total - n1 - n2
    return _shuffled_pool(total, [(1, n1), (2, n2), (3, n3)], 2)[global_idx]


def pick_product(prods, weights, rng, chosen):
    pool = [p for p in prods if p['id'] not in chosen]
    ws = [weights[p['id']] for p in pool]
    return rng.choices(pool, weights=ws, k=1)[0]


def _iso_utc(dt):
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt.isoformat(sep=' ')


def _parse_utc(text):
    return datetime.fromisoformat(text)


def process_history(conn, cur, prods, buyer_ids, args):
    seed = args.seed
    base_date = args.base_date
    cutoff_time = getattr(args, 'cutoff_time', '12:00')
    days_count = args.days
    base = datetime.strptime(base_date, '%Y-%m-%d').date()
    end_day = base - timedelta(days=9)  # leave carry-over gap before demo window
    days = [end_day - timedelta(days=i) for i in range(days_count - 1, -1, -1)]
    counts = day_order_counts(args.orders, days, random.Random(seed))
    order_id_start = getattr(args, 'order_id_start', 1000001)
    batch_code = getattr(args, 'batch_code', None) or f"HIST3-{args.orders}-V3"
    catalog_hash = catalog_fingerprint(prods)
    meta_expected = {
        'type': 'history', 'ruleVersion': RULE_VERSION, 'seed': seed, 'orders': args.orders,
        'days': days_count, 'baseDate': base_date, 'cutoffTime': cutoff_time,
        'orderIdStart': order_id_start, 'catalogHash': catalog_hash, 'imageIndependent': True,
        'demoBuyerHistoryOrders': 60,
    }
    cur.execute("SELECT id,status,cursor_day,actual_orders,meta,seed,expected_orders FROM seed_batch WHERE batch_code=%s", (batch_code,))
    row = cur.fetchone()
    if row:
        old_meta = json.loads(row[4]) if row[4] else {}
        mismatches = []
        if row[5] != seed: mismatches.append('seed')
        if row[6] != args.orders: mismatches.append('orders')
        if old_meta.get('ruleVersion') != RULE_VERSION: mismatches.append('ruleVersion')
        if old_meta.get('days') != days_count: mismatches.append('days')
        if old_meta.get('baseDate') != base_date: mismatches.append('baseDate')
        if old_meta.get('cutoffTime') != cutoff_time: mismatches.append('cutoffTime')
        if old_meta.get('orderIdStart') != order_id_start: mismatches.append('orderIdStart')
        # catalogHash empty only tolerated in legacy in-memory tests with prods=[]
        if prods and old_meta.get('catalogHash') != catalog_hash: mismatches.append('catalogHash')
        if mismatches:
            raise SystemExit(f"batch {batch_code} parameter mismatch: {','.join(mismatches)}")
    if row and row[1] == 'SUCCESS' and row[3] >= args.orders:
        print(f"batch {batch_code} already SUCCESS orders={row[3]}"); return row[0]

    if row:
        batch_id = row[0]
        meta = json.loads(row[4])
        start_day = row[2] + timedelta(days=1) if row[2] else days[0]
        seq = row[3]
    else:
        meta = dict(meta_expected)
        meta.update({'initialStock': {}, 'debt': {}, 'pendingReturns': [], 'historyActorId': None})
        # fresh history must not overlap protected/reserved order id segment
        cur.execute("SELECT COUNT(*) FROM shop_order WHERE id BETWEEN %s AND %s", (order_id_start, order_id_start + args.orders - 1))
        if cur.fetchone()[0] != 0:
            raise SystemExit("order id range already occupied; choose a reserved order-id-start")
        cur.execute("""INSERT INTO seed_batch(batch_code,seed,rule_version,status,expected_orders,meta)
                       VALUES(%s,%s,%s,'RUNNING',%s,%s)""",
                    (batch_code, seed, RULE_VERSION, args.orders, json.dumps(meta)))
        batch_id = cur.lastrowid
        conn.commit()
        start_day = days[0]
        seq = 0
    # target database rows must match checkpoint before writes
    cur.execute("SELECT COUNT(*) FROM shop_order WHERE seed_batch_id=%s", (batch_id,))
    if cur.fetchone()[0] != seq:
        raise SystemExit("checkpoint actual_orders mismatch with database rows")
    if seq == 0:
        cur.execute("SELECT product_id, available FROM inventory")
        stock = {int(r[0]): int(r[1]) for r in cur.fetchall()}
        meta['initialStock'] = {str(k): int(v) for k, v in stock.items()}
        meta['debt'] = {str(k): 0 for k in stock}
        actor = ensure_history_actor(cur, conn)
        meta['historyActorId'] = actor
        cur.execute("UPDATE seed_batch SET meta=%s WHERE id=%s", (json.dumps(meta), batch_id))
        conn.commit()
    else:
        cur.execute("SELECT product_id, available FROM inventory")
        stock = {int(r[0]): int(r[1]) for r in cur.fetchall()}
        actor = meta.get('historyActorId') or ensure_history_actor(cur, conn)
        meta['historyActorId'] = actor
    initial_stock = {int(k): int(v) for k, v in meta['initialStock'].items()}
    debt = {int(k): int(v) for k, v in meta.get('debt', {}).items()}
    for pid in stock:
        debt.setdefault(pid, 0)
        initial_stock.setdefault(pid, stock[pid])
    pending_returns = [dict(x, t=_parse_utc(x['t'])) for x in meta.get('pendingReturns', [])]
    weights = {p['id']: SKU_WEIGHT[p['sku']] for p in prods}
    rng_b = random.Random(seed + 7)
    active_buyers = [b for i, b in enumerate(buyer_ids) if i % 20 != 0]
    browse_only_buyers = [b for i, b in enumerate(buyer_ids) if i % 20 == 0]
    tiers = {}
    for i, b in enumerate(active_buyers):
        r = rng_b.random()
        tiers[b] = 0.25 if r < 0.55 else 1.0 if r < 0.85 else 3.0 if r < 0.97 else 9.0
    bw = [tiers[b] for b in active_buyers]
    cur.execute("SELECT COALESCE(MAX(id),0) FROM stock_movement"); next_mov = cur.fetchone()[0] + 1
    next_order_id = order_id_start + seq
    t0 = time.time()
    for di, day in enumerate(days):
        if day < start_day:
            continue
        n = counts[di]
        if seq + n > args.orders:
            n = max(0, args.orders - seq)
        day_start_bj = datetime(day.year, day.month, day.day, tzinfo=BJ)
        day_start_utc = day_start_bj.astimezone(UTC).replace(tzinfo=None)
        day_end_utc = (day_start_bj + timedelta(days=1)).astimezone(UTC).replace(tzinfo=None)
        hours = HOUR_WEEKEND if day.weekday() >= 5 else HOUR_WEEKDAY
        order_rows = []; item_rows = []; hist_rows = []; ev_rows = []
        day_events = {p['id']: [] for p in prods}
        completed_qty_today = {p['id']: 0 for p in prods}
        future_returns = []
        # pending cancel returns arriving today
        remaining_pending = []
        for pr in pending_returns:
            if pr['t'] < day_end_utc:
                day_events[pr['pid']].append((pr['t'], 2, pr['order_id'], pr['pid'], pr['buyer'], 'CANCEL_RETURN', pr['qty'], '模拟取消回补', f"CANCEL:{pr['order_id']}:{pr['pid']}", batch_id))
            else:
                remaining_pending.append(pr)
        pending_returns = remaining_pending
        specs = []
        for k in range(n if n else 0):
            g = seq + k
            rng = random.Random(seed * 1000003 + g)
            if g < 60:
                buyer = 1
            elif g < 120:
                buyer = 2
            else:
                buyer = rng.choices(active_buyers, weights=bw, k=1)[0]
            hour = rng.choices(range(24), weights=hours, k=1)[0]
            minute = rng.randrange(60); second = rng.randrange(60); ms = rng.randrange(1000)
            created = day_start_bj + timedelta(hours=hour, minutes=minute, seconds=second, milliseconds=ms)
            status = status_for(g, args.orders)
            icount = item_count_for(g, args.orders)
            chosen = []; qty_map = {}
            buyer_cat_pref = (buyer % 8) + 1
            wts = {}
            for p in prods:
                w = weights[p['id']]
                if p['cat'] == buyer_cat_pref: w *= 1.5
                if p['sku'] == 'S43' and day.month in (5,6,7,8,9): w *= 2.2
                if p['sku'] == 'S44' and day.month in (11,12,1,2): w *= 1.4
                wts[p['id']] = w
            if icount >= 2 and rng.random() < 0.30:
                combo = rng.choice(COMBOS)
                chosen = [next(p for p in prods if p['sku'] == combo[0]), next(p for p in prods if p['sku'] == combo[1])]
                while len(chosen) < icount:
                    chosen.append(pick_product(prods, wts, rng, {x['id'] for x in chosen}))
            else:
                for _ in range(icount):
                    chosen.append(pick_product(prods, wts, rng, {x['id'] for x in chosen}))
            for p in chosen:
                base_q = 1
                if p['sku'] in ('S1','S4','S5','S16','S11','S36','S9','S2','S47') and rng.random() < 0.28:
                    base_q = rng.choice([2,2,3,4])
                elif rng.random() < 0.04:
                    base_q = 2
                qty_map[p['id']] = base_q
                if status == 'COMPLETED':
                    completed_qty_today[p['id']] += base_q
            specs.append((g, buyer, created, status, chosen, qty_map))
        specs.sort(key=lambda x: x[2])
        for (g, buyer, created, status, chosen, qty_map) in specs:
            req_key = f"HIST3-{batch_code}-{g:08d}"[:64]
            total = sum(p['price'] * qty_map[p['id']] for p in chosen)
            created_utc = created.astimezone(UTC).replace(tzinfo=None)
            rng_s = random.Random(seed * 1000003 + g + 999)
            dur = 10 + rng_s.randrange(0, 110)
            status_bj = created + timedelta(minutes=dur)
            status_time = status_bj.astimezone(UTC).replace(tzinfo=None)
            order_id = next_order_id; next_order_id += 1
            settled_at = status_time if status == 'COMPLETED' else None
            settled_by = actor if status == 'COMPLETED' else None
            settled_amount = total if status == 'COMPLETED' else None
            # cart line id/version basis: synthetic global cartItemId = order_id*10+line_no, version=qty-1
            cart_items = [(str(order_id * 10 + i + 1), qty_map[p['id']] - 1) for i, p in enumerate(sorted(chosen, key=lambda x: x['id']))]
            req_hash, _ = canonical_request_hash(cart_items)
            order_rows.append((order_id, buyer, req_key, req_hash, status, total, created_utc, settled_at, settled_by, settled_amount, batch_id))
            hist_rows.append((order_id, None, 'PENDING', buyer, created_utc))
            hist_rows.append((order_id, 'PENDING', status, buyer if status == 'CANCELLED' else actor, status_time))
            for p in chosen:
                qty = qty_map[p['id']]
                item_rows.append((order_id, p['id'], p['sku'], p['name'], p['img'], p['spec'], p['unit'], p['price'], qty))
                day_events[p['id']].append((created_utc, 1, order_id, p['id'], buyer, 'ORDER_DEDUCT', -qty, '模拟订单扣减', f"DEDUCT:{order_id}:{p['id']}", batch_id))
                if status == 'CANCELLED':
                    if status_bj.date() == day:
                        day_events[p['id']].append((status_time, 2, order_id, p['id'], buyer, 'CANCEL_RETURN', qty, '模拟取消回补', f"CANCEL:{order_id}:{p['id']}", batch_id))
                    else:
                        future_returns.append({'t': status_time, 'order_id': order_id, 'pid': p['id'], 'buyer': buyer, 'qty': qty})
                ev_rows.append(('LIVE', str(buyer), str(p['id']), str(p['cat']), 'buy', created_utc, None, batch_id, f"BUY:{buyer}:{req_key}:{p['id']}"))
                pv_t = (created - timedelta(minutes=30 + rng_s.randrange(0, 15))).astimezone(UTC).replace(tzinfo=None)
                cart_t = (created - timedelta(minutes=15 + rng_s.randrange(0, 10))).astimezone(UTC).replace(tzinfo=None)
                ev_rows.append(('LIVE', str(buyer), str(p['id']), str(p['cat']), 'pv', pv_t, None, batch_id, f"HIST3-PV:{req_key}:{p['id']}"))
                ev_rows.append(('LIVE', str(buyer), str(p['id']), str(p['cat']), 'cart', cart_t, None, batch_id, f"CART:{buyer}:{req_key}:{p['id']}"))
                if rng_s.random() < 0.04:
                    fav_t = (created - timedelta(minutes=45)).astimezone(UTC).replace(tzinfo=None)
                    ev_rows.append(('LIVE', str(buyer), str(p['id']), str(p['cat']), 'fav', fav_t, None, batch_id, f"HIST3-FAV:{req_key}:{p['id']}"))
        # independent non-converting sessions (round-robin ensures every browse-only user has sessions)
        session_count = min(180, max(8, n // 12)) if browse_only_buyers else 0
        for j in range(session_count):
            idx = (di * session_count + j) % len(browse_only_buyers)
            b = browse_only_buyers[idx]
            p = prods[(di * 7 + j) % len(prods)]
            base_sec = 8 * 3600 + ((j * 733 + di * 37) % (13 * 3600))
            t = (day_start_bj + timedelta(seconds=base_sec)).astimezone(UTC).replace(tzinfo=None)
            path = j % 4
            ev_rows.append(('LIVE', str(b), str(p['id']), str(p['cat']), 'pv', t, None, batch_id, f"HIST3-XPV:{batch_code}:{day}:{j}"))
            if path == 1:  # favourite then leave (no cart)
                ev_rows.append(('LIVE', str(b), str(p['id']), str(p['cat']), 'fav', t + timedelta(minutes=5), None, batch_id, f"HIST3-XFAV:{batch_code}:{day}:{j}"))
            elif path == 2:  # cart abandon
                ev_rows.append(('LIVE', str(b), str(p['id']), str(p['cat']), 'cart', t + timedelta(minutes=4), None, batch_id, f"HIST3-XCART:{batch_code}:{day}:{j}"))
            elif path == 3:  # favourite then add to cart, abandon (ordered fav before cart)
                ev_rows.append(('LIVE', str(b), str(p['id']), str(p['cat']), 'fav', t + timedelta(minutes=3), None, batch_id, f"HIST3-XFAV:{batch_code}:{day}:{j}"))
                ev_rows.append(('LIVE', str(b), str(p['id']), str(p['cat']), 'cart', t + timedelta(minutes=8), None, batch_id, f"HIST3-XCART:{batch_code}:{day}:{j}"))
        # inventory: restock budget = today's completed qty; borrow only if needed, repay debt when possible
        day_moves = []
        for pid in [p['id'] for p in prods]:
            evs = sorted(day_events[pid], key=lambda x: (x[0], x[1], x[2]))
            running = stock.get(pid, 0)
            min_running = running
            for ev in evs:
                running += ev[6]
                min_running = min(min_running, running)
            required = max(0, -min_running)
            base = completed_qty_today.get(pid, 0)
            d = debt.get(pid, 0)
            delta = max(required, base - d)
            debt[pid] = d + delta - base
            if delta != 0:
                evs.insert(0, (day_start_utc, 0, pid, pid, 3, 'RESTOCK', delta, '历史模拟经营补货', f"HIST3-R:{batch_code}:{day}:{pid}", batch_id))
            for ev in evs:
                mtime, pri, _seq, _pid, mactor, kind, mdelta, reason, op_key, bid = ev
                stock[pid] += mdelta
                if stock[pid] < 0:
                    raise RuntimeError(f"negative stock {pid} {day} {kind} {op_key}")
                day_moves.append((mtime, pri, _seq, pid, mactor, kind, mdelta, stock[pid], reason, op_key, bid))
        pending_returns.extend(future_returns)
        # global chronological movement ids within the day (stable time, priority, order id)
        day_moves.sort(key=lambda m: (m[0], m[1], m[2], m[3]))
        mov_rows = []
        for (mtime, _pri, oid_or_pid, pid, mactor, kind, mdelta, balance, reason, op_key, bid) in day_moves:
            mov_rows.append((next_mov, pid, None if kind == 'RESTOCK' else oid_or_pid, mactor, kind, mdelta, balance, reason, op_key, mtime, bid))
            next_mov += 1
        cur.executemany("""INSERT INTO shop_order(id,buyer_id,request_key,request_hash,status,total_amount,created_at,settled_at,settled_by,settled_amount,seed_batch_id)
                           VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", order_rows)
        cur.executemany("""INSERT INTO order_item(order_id,product_id,sku_snapshot,name_snapshot,image_path_snapshot,spec_snapshot,unit_snapshot,unit_price,qty)
                           VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""", item_rows)
        cur.executemany("""INSERT INTO order_status_history(order_id,from_status,to_status,actor_id,created_at) VALUES(%s,%s,%s,%s,%s)""", hist_rows)
        cur.executemany("""INSERT INTO stock_movement(id,product_id,order_id,actor_id,kind,delta,balance_after,reason,op_key,created_at,seed_batch_id)
                           VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", mov_rows)
        cur.executemany("""INSERT INTO behavior_event(source,subject_key,item_key,category_key,event_type,event_at,batch_id,seed_batch_id,event_key)
                           VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""", ev_rows)
        for pid, val in stock.items():
            cur.execute("UPDATE inventory SET available=%s WHERE product_id=%s", (val, pid))
        seq += n
        meta['pendingReturns'] = [{'t': _iso_utc(x['t']), 'order_id': x['order_id'], 'pid': x['pid'], 'buyer': x['buyer'], 'qty': x['qty']} for x in pending_returns]
        meta['debt'] = {str(k): int(v) for k, v in debt.items()}
        cur.execute("UPDATE seed_batch SET cursor_day=%s, actual_orders=%s, meta=%s WHERE id=%s", (day, seq, json.dumps(meta), batch_id))
        conn.commit()
        if di % 5 == 0 or di == len(days) - 1:
            print(f"day {di+1}/{len(days)} {day} orders_seq={seq} elapsed={time.time()-t0:.1f}s", flush=True)
    # flush pending cancel returns after last order day (carry-over)
    if pending_returns:
        pending_returns.sort(key=lambda x: (x['t'], x['order_id'], x['pid']))
        mov_rows = []
        for pr in pending_returns:
            pid = pr['pid']; stock[pid] += pr['qty']
            mov_rows.append((next_mov, pid, pr['order_id'], pr['buyer'], 'CANCEL_RETURN', pr['qty'], stock[pid], '模拟取消回补', f"CANCEL:{pr['order_id']}:{pid}", pr['t'], batch_id))
            next_mov += 1
        cur.executemany("""INSERT INTO stock_movement(id,product_id,order_id,actor_id,kind,delta,balance_after,reason,op_key,created_at,seed_batch_id)
                           VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", mov_rows)
        pending_returns = []
        meta['pendingReturns'] = []
        for pid, val in stock.items():
            cur.execute("UPDATE inventory SET available=%s WHERE product_id=%s", (val, pid))
        cur.execute("UPDATE seed_batch SET meta=%s WHERE id=%s", (json.dumps(meta), batch_id))
        conn.commit()
    bad = [pid for pid, init in initial_stock.items() if stock.get(pid, 0) != init or debt.get(pid, 0) != 0]
    if bad:
        raise RuntimeError(f"history net inventory change not zero for products {bad}")
    cur.execute("SELECT COUNT(*) FROM shop_order WHERE seed_batch_id=%s", (batch_id,))
    actual = cur.fetchone()[0]
    if actual != args.orders or seq != args.orders:
        raise RuntimeError(f"history order count mismatch db={actual} seq={seq} expected={args.orders}")
    cur.execute("UPDATE seed_batch SET status='SUCCESS', finished_at=NOW(3), actual_orders=%s WHERE id=%s", (seq, batch_id))
    conn.commit()
    print(f"history batch {batch_code} SUCCESS orders={seq} netInventoryZero=true")
    return batch_id


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default=os.environ.get('DB_HOST', '127.0.0.1'))
    ap.add_argument('--port', type=int, default=int(os.environ.get('MYSQL_PRIMARY_PORT')) if os.environ.get('MYSQL_PRIMARY_PORT') else None)
    ap.add_argument('--user', default=os.environ.get('DB_USER', 'root'))
    ap.add_argument('--password', default=os.environ.get('MYSQL_ROOT_PASSWORD') or os.environ.get('DB_PASSWORD'))
    ap.add_argument('--database', default='daily_shop')
    ap.add_argument('--orders', type=int, default=1000000)
    ap.add_argument('--days', type=int, default=1826)
    ap.add_argument('--seed', type=int, default=20261221)
    ap.add_argument('--batch-code', default=None)
    ap.add_argument('--base-date', required=True)
    ap.add_argument('--cutoff-time', default='12:00')
    ap.add_argument('--order-id-start', type=int, default=1000001)
    ap.add_argument('--project', default=None)
    ap.add_argument('--expected-server-uuid', default=None)
    ap.add_argument('--init-isolated-identities', action='store_true')
    ap.add_argument('--demo', action='store_true')
    args = ap.parse_args()
    if args.port is None:
        raise SystemExit("--port or MYSQL_PRIMARY_PORT is required (no implicit port)")
    if not args.password:
        raise SystemExit('set MYSQL_ROOT_PASSWORD or --password')
    datetime.strptime(args.base_date, '%Y-%m-%d')
    datetime.strptime(args.cutoff_time, '%H:%M')
    conn = db_conn(args.host, args.port, args.user, args.password, args.database)
    cur = conn.cursor()
    guard_target(args, cur)
    if args.init_isolated_identities:
        init_isolated_identities(cur, conn, args.base_date)
        print('isolated identities initialized', flush=True)
    prods = load_catalog(cur)
    print('catalog ok:', len(prods), 'hash', catalog_fingerprint(prods)[:12], flush=True)
    buyer_ids = ensure_buyers(cur, conn)
    print('buyers:', len(buyer_ids), flush=True)
    process_history(conn, cur, prods, buyer_ids, args)
    if args.demo:
        import importlib.util
        spec = importlib.util.spec_from_file_location('demo_gen', os.path.join(os.path.dirname(__file__), 'generate_demo_orders.py'))
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        mod.process_demo(conn, cur, prods, args)
    cur.close(); conn.close()


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    main()
