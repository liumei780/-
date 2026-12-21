# -*- coding: utf-8 -*-
"""近期 7 天 84 笔模拟演示订单 v3（仅隔离演示环境）。

- 冻结 baseDate/cutoffTime/seed/orderIdStart/catalogHash 并校验，不使用 datetime.now 漂移
- 演示订单编号从历史预留段之后开始，避免旧订单 id 冲突
- 时间早于账号建号时拒绝，需先在全新隔离库初始化演示身份建号时间
- 库存按业务事件时间顺序计算 balance_after；期初备货一次入账，不再重复加库存
"""
import hashlib
import json
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

BJ = ZoneInfo('Asia/Shanghai')
UTC = timezone.utc
RULE_VERSION = 'v3'


def sha(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def canonical_request_hash(items):
    norm = []
    for raw_id, version in items:
        nid = raw_id.strip().lstrip('0') or '0'
        norm.append((int(nid), nid, int(version)))
    norm.sort(key=lambda x: x[0])
    payload = json.dumps([[nid, ver] for _, nid, ver in norm], separators=(',', ':'))
    return sha(payload)


def catalog_fingerprint(prods):
    rows = []
    for p in sorted(prods, key=lambda x: x['id']):
        price = str(Decimal(str(p['price'])).quantize(Decimal('0.01')))
        rows.append([p['id'], p['sku'], p['name'], price, p['cat'], p['cat_name'], p['spec'], p['unit']])
    return sha(json.dumps(rows, ensure_ascii=False, separators=(',', ':')))


def process_demo(conn, cur, prods, args):
    code = 'DEMO9-V3'
    cutoff = getattr(args, 'cutoff_time', '12:00')
    order_id_start = getattr(args, 'order_id_start', 1000001)
    demo_start = order_id_start + args.orders
    catalog_hash = catalog_fingerprint(prods)
    meta_obj = {
        'type': 'demo7', 'ruleVersion': RULE_VERSION, 'seed': args.seed,
        'baseDate': args.base_date, 'cutoffTime': cutoff, 'expectedOrders': 84,
        'historyOrderIdStart': order_id_start, 'orderIdStart': demo_start,
        'catalogHash': catalog_hash, 'note': '模拟演示数据',
    }
    cur.execute("SELECT id,status,meta,expected_orders FROM seed_batch WHERE batch_code=%s", (code,))
    row = cur.fetchone()
    if row:
        old = json.loads(row[2]) if row[2] else {}
        mismatches = []
        if old.get('ruleVersion') != RULE_VERSION: mismatches.append('ruleVersion')
        if old.get('seed') != args.seed: mismatches.append('seed')
        if old.get('baseDate') != args.base_date: mismatches.append('baseDate')
        if old.get('cutoffTime') != cutoff: mismatches.append('cutoffTime')
        if old.get('orderIdStart') != demo_start: mismatches.append('orderIdStart')
        if prods and old.get('catalogHash') != catalog_hash: mismatches.append('catalogHash')
        if row[3] != 84: mismatches.append('expectedOrders')
        if mismatches:
            raise SystemExit(f"batch {code} parameter mismatch: {','.join(mismatches)}")
        if row[1] == 'SUCCESS':
            cur.execute("SELECT COUNT(*) FROM shop_order WHERE seed_batch_id=%s", (row[0],))
            if cur.fetchone()[0] == 84:
                print('demo already SUCCESS orders=84'); return row[0]
            raise SystemExit('demo batch marked SUCCESS but order count mismatch')
        raise SystemExit('demo batch exists but incomplete; refusing to overwrite')
    # validate identity timing before any write
    parse_dt = lambda s: datetime.strptime(s, '%Y-%m-%d %H:%M:%S')
    cur.execute("SELECT MIN(created_at) FROM app_user WHERE id IN (1,2,3)")
    min_reg = cur.fetchone()[0]
    today = parse_dt(args.base_date + ' 00:00:00').date()
    cutoff_dt = datetime.strptime(args.base_date + ' ' + cutoff + ':00', '%Y-%m-%d %H:%M:%S').replace(tzinfo=BJ)
    earliest_demo = datetime(today.year, today.month, today.day, tzinfo=BJ) - timedelta(days=6)
    if min_reg is None or parse_dt(str(min_reg)) > earliest_demo.replace(tzinfo=None):
        raise SystemExit('demo accounts registered after demo window; run --init-isolated-identities on fresh isolated DB first')
    cur.execute("SELECT COUNT(*) FROM shop_order WHERE id BETWEEN %s AND %s", (demo_start, demo_start + 83))
    if cur.fetchone()[0] != 0:
        raise SystemExit('demo order id range occupied; reserved order id segment conflict')
    cur.execute("INSERT INTO seed_batch(batch_code,seed,rule_version,status,expected_orders,meta) VALUES(%s,%s,%s,'RUNNING',84,%s)",
                (code, args.seed, RULE_VERSION, json.dumps(meta_obj, ensure_ascii=False)))
    bid = cur.lastrowid
    conn.commit()
    now = cutoff_dt
    safe = now
    day0 = datetime(today.year, today.month, today.day, tzinfo=BJ)

    def tm(frac):
        return day0 + timedelta(seconds=int(max(0, (safe - day0).total_seconds()) * frac))

    rng = random.Random(args.seed + 999)
    dprods = [p for p in prods if p['sku'] not in ('S1', 'S2', 'S3')]
    cur.execute("SELECT product_id,available FROM inventory")
    stock = {int(r[0]): int(r[1]) for r in cur.fetchall()}
    cur.execute("SELECT COALESCE(MAX(id),0) FROM stock_movement")
    mid = cur.fetchone()[0] + 1
    specs = []
    g = 0

    def add(status, created, settled=None):
        nonlocal g
        buyer = 1 if g % 2 == 0 else 2
        n = 1 if rng.random() < 0.7 else 2
        chosen = rng.sample(dprods, n)
        qty = {p['id']: (2 if rng.random() < 0.2 and p['sku'] in ('S4', 'S5', 'S9', 'S11', 'S16', 'S19', 'S20', 'S31', 'S36', 'S47') else 1) for p in chosen}
        specs.append((g, buyer, status, created, settled, chosen, qty))
        g += 1

    cancels = [3, 3, 3, 3, 2, 2]
    for i in range(6, 0, -1):
        d = today - timedelta(days=i)
        dd = datetime(d.year, d.month, d.day, tzinfo=BJ)
        for k in range(8):
            c = dd + timedelta(hours=9 + k % 10, minutes=(k * 7 + rng.randrange(50)) % 60)
            add('COMPLETED', c, c + timedelta(minutes=15 + rng.randrange(90)))
        for k in range(cancels[6 - i]):
            c = dd + timedelta(hours=10 + k % 9, minutes=rng.randrange(60))
            add('CANCELLED', c, c + timedelta(minutes=20 + rng.randrange(60)))
    y = today - timedelta(days=1)
    yd = datetime(y.year, y.month, y.day, tzinfo=BJ)
    for k in range(2):
        add('PENDING', yd + timedelta(hours=20 + k, minutes=15 + k * 10))
    for k in range(6):
        add('PENDING', tm(0.45 + 0.08 * k))
    for k in range(2):
        c = yd + timedelta(hours=22 - k, minutes=20 + k * 5)
        s = day0 + timedelta(minutes=2 + k)
        add('COMPLETED', c, min(safe, max(day0 + timedelta(minutes=1), s)))
    for k in range(6):
        c = tm(0.05 + 0.04 * k)
        add('COMPLETED', c, min(safe, c + timedelta(minutes=8 + k)))
    c = yd + timedelta(hours=21, minutes=10)
    add('CANCELLED', c, min(safe, day0 + timedelta(minutes=1)))
    for k in range(3):
        c = tm(0.02 + 0.05 * k)
        add('CANCELLED', c, min(safe, c + timedelta(minutes=5 + k)))
    assert len(specs) == 84
    orders = []; items = []; hists = []; evs = []; movs = []
    pv = 0; cart = 0
    open_at = (day0 - timedelta(days=7)).astimezone(UTC).replace(tzinfo=None)
    total_qty = {}
    for (_idx, _buyer, _status, _c, _s, chosen, qty) in specs:
        for p in chosen:
            total_qty[p['id']] = total_qty.get(p['id'], 0) + qty[p['id']]
    for p in prods:
        need = total_qty.get(p['id'], 0)
        if need <= 0:
            continue
        movs.append({'t': open_at, 'pri': 0, 'seq': p['id'], 'pid': p['id'], 'oid': None, 'actor': 3,
                     'kind': 'RESTOCK', 'delta': need + 30, 'reason': '演示备货',
                     'op': f'DEMO9-R:{bid}:{p["id"]}', 'bid': bid})
    oid = demo_start
    for (idx, buyer, status, c, s, chosen, qty) in sorted(specs, key=lambda x: x[3]):
        created = c.astimezone(UTC).replace(tzinfo=None)
        stime = s.astimezone(UTC).replace(tzinfo=None) if s else None
        total = sum(p['price'] * qty[p['id']] for p in chosen)
        req = f'DEMO9-{idx+1:04d}'
        order_id = oid; oid += 1
        cart_items = [(str(order_id * 10 + i + 1), qty[p['id']] - 1) for i, p in enumerate(sorted(chosen, key=lambda x: x['id']))]
        orders.append((order_id, buyer, req, canonical_request_hash(cart_items), status, total, created,
                       stime if status == 'COMPLETED' else None, 3 if status == 'COMPLETED' else None,
                       total if status == 'COMPLETED' else None, bid))
        hists.append((order_id, None, 'PENDING', buyer, created))
        if status != 'PENDING':
            hists.append((order_id, 'PENDING', status, buyer if status == 'CANCELLED' else 3, stime))
        for p in chosen:
            q = qty[p['id']]
            items.append((order_id, p['id'], p['sku'], p['name'], p['img'], p['spec'], p['unit'], p['price'], q))
            movs.append({'t': created, 'pri': 1, 'seq': order_id, 'pid': p['id'], 'oid': order_id,
                         'actor': buyer, 'kind': 'ORDER_DEDUCT', 'delta': -q, 'reason': '订单扣减',
                         'op': f'DEDUCT:{order_id}:{p["id"]}', 'bid': bid})
            if status == 'CANCELLED':
                movs.append({'t': stime, 'pri': 2, 'seq': order_id, 'pid': p['id'], 'oid': order_id,
                             'actor': buyer, 'kind': 'CANCEL_RETURN', 'delta': q, 'reason': '取消回补',
                             'op': f'CANCEL:{order_id}:{p["id"]}', 'bid': bid})
            evs.append(('LIVE', str(buyer), str(p['id']), str(p['cat']), 'buy', created, None, bid, f'BUY:{buyer}:{req}:{p["id"]}'))
            if pv < 350:
                t = (c - timedelta(minutes=18)).astimezone(UTC).replace(tzinfo=None)
                evs.append(('LIVE', str(buyer), str(p['id']), str(p['cat']), 'pv', t, None, bid, f'DEMO9-PV:{idx}:{p["id"]}:{pv}')); pv += 1
        if cart < 120:
            p0 = chosen[0]
            t = (c - timedelta(minutes=9)).astimezone(UTC).replace(tzinfo=None)
            evs.append(('LIVE', str(buyer), str(p0['id']), str(p0['cat']), 'cart', t, None, bid, f'CART:{buyer}:{req}:{cart}')); cart += 1
    base = day0 - timedelta(days=6)
    for i in range(pv, 350):
        p = dprods[i % len(dprods)]; b = 1 if i % 2 == 0 else 2
        t = (base + timedelta(hours=(i * 17) % 144, minutes=(i * 7) % 60)).astimezone(UTC).replace(tzinfo=None)
        evs.append(('LIVE', str(b), str(p['id']), str(p['cat']), 'pv', t, None, bid, f'DEMO9-PV-X:{i}'))
    for i in range(cart, 120):
        p = dprods[i % len(dprods)]; b = 1 if i % 2 == 0 else 2
        t = (base + timedelta(hours=(i * 13) % 144, minutes=(i * 11) % 60)).astimezone(UTC).replace(tzinfo=None)
        evs.append(('LIVE', str(b), str(p['id']), str(p['cat']), 'cart', t, None, bid, f'DEMO9-CART-X:{i}'))
    favs = []
    for i in range(35):
        p = dprods[i % len(dprods)]; b = 1 if i % 2 == 0 else 2
        t = (base + timedelta(hours=(i * 19) % 144)).astimezone(UTC).replace(tzinfo=None)
        evs.append(('LIVE', str(b), str(p['id']), str(p['cat']), 'fav', t, None, bid, f'DEMO9-FAV:{i}'))
        favs.append((b, p['id'], t))
    movs.sort(key=lambda m: (m['t'], m['pri'], m['seq'], m['pid']))
    mov_rows = []
    for m in movs:
        pid = m['pid']
        stock[pid] = stock.get(pid, 0) + m['delta']
        if stock[pid] < 0:
            raise RuntimeError(f'negative stock demo {pid}')
        mov_rows.append((mid, pid, m['oid'], m['actor'], m['kind'], m['delta'], stock[pid], m['reason'], m['op'], m['t'], bid))
        mid += 1
    cur.executemany('INSERT INTO product_favorite(buyer_id,product_id,created_at) VALUES(%s,%s,%s) ON DUPLICATE KEY UPDATE created_at=VALUES(created_at)', favs)
    cur.executemany('INSERT INTO shop_order(id,buyer_id,request_key,request_hash,status,total_amount,created_at,settled_at,settled_by,settled_amount,seed_batch_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)', orders)
    cur.executemany('INSERT INTO order_item(order_id,product_id,sku_snapshot,name_snapshot,image_path_snapshot,spec_snapshot,unit_snapshot,unit_price,qty) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)', items)
    cur.executemany('INSERT INTO order_status_history(order_id,from_status,to_status,actor_id,created_at) VALUES(%s,%s,%s,%s,%s)', hists)
    cur.executemany('INSERT INTO stock_movement(id,product_id,order_id,actor_id,kind,delta,balance_after,reason,op_key,created_at,seed_batch_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)', mov_rows)
    cur.executemany('INSERT INTO behavior_event(source,subject_key,item_key,category_key,event_type,event_at,batch_id,seed_batch_id,event_key) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)', evs)
    for pid, val in stock.items():
        cur.execute('UPDATE inventory SET available=%s WHERE product_id=%s', (val, pid))
    cur.execute("SELECT status,COUNT(*) FROM shop_order WHERE seed_batch_id=%s GROUP BY status", (bid,))
    counts = dict(cur.fetchall())
    if counts != {'COMPLETED': 56, 'CANCELLED': 20, 'PENDING': 8}:
        raise RuntimeError(f'demo status count mismatch {counts}')
    cur.execute("SELECT COUNT(*) FROM shop_order WHERE seed_batch_id=%s", (bid,))
    if cur.fetchone()[0] != 84:
        raise RuntimeError('demo order count mismatch')
    cur.execute("UPDATE seed_batch SET status='SUCCESS',actual_orders=84,cursor_day=%s,finished_at=NOW(3) WHERE id=%s", (today, bid))
    conn.commit()
    print('demo batch SUCCESS orders=84 counts=' + str(counts))
    return bid
