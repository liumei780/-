#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在全新一次性隔离环境运行事务并发/回滚演练（不触碰日常、旧 demo、v2full 或正式样本）。

覆盖：两人抢末件、重复结算、收款与取消竞争、扣减后触发器故障回滚。
要求：目标 DB 为新建隔离项目（guard_target）、API 指向同一隔离后端；本脚本会写入测试订单，
只允许在一次性演练环境执行。
"""
import argparse
import json
import os
import sys
import threading
import time
import uuid
from pathlib import Path

import pymysql
import requests
import subprocess
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from generate_shop_history import guard_target  # noqa: E402

LINES = []


def log(msg=''):
    print(msg)
    LINES.append(str(msg))


def api(base, method, path, token=None, body=None, timeout=60):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    r = requests.request(method, base + path, headers=headers, json=body, timeout=timeout)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {'raw': r.text}


def login(base, name):
    st, body = api(base, 'POST', '/auth/login', body={'loginName': name, 'password': 'Passw0rd!'})
    assert st == 200, (st, body)
    return body['data']['token']


def add_cart(base, token, pid, qty=1):
    st, body = api(base, 'POST', '/cart/items', token,
                   {'productId': pid, 'qty': qty, 'requestKey': 'drill-' + uuid.uuid4().hex})
    assert st == 200, (st, body)
    return next(i for i in body['data']['items'] if str(i['productId']) == str(pid))


def checkout(base, token, item):
    return api(base, 'POST', '/orders', token, {'requestKey': 'drill-co-' + uuid.uuid4().hex,
               'items': [{'cartItemId': item['id'], 'version': item['version']}]})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--api', default=os.environ.get('API_BASE'))
    ap.add_argument('--host', default=os.environ.get('DB_HOST', '127.0.0.1'))
    ap.add_argument('--port', type=int, default=int(os.environ['MYSQL_PRIMARY_PORT']) if os.environ.get('MYSQL_PRIMARY_PORT') else None)
    ap.add_argument('--project', default=None)
    ap.add_argument('--expected-server-uuid', default=None)
    ap.add_argument('--password', default=os.environ.get('MYSQL_ROOT_PASSWORD', ''))
    ap.add_argument('--out', default=str(ROOT / 'evidence' / 'v3-concurrency-drill.txt'))
    args = ap.parse_args()
    if not args.port or not args.password:
        raise SystemExit('port and MYSQL_ROOT_PASSWORD required')
    conn = pymysql.connect(host=args.host, port=args.port, user='root', password=args.password,
                           database='daily_shop', charset='utf8mb4', autocommit=True)
    cur = conn.cursor()
    ns = argparse.Namespace(host=args.host, port=args.port, project=args.project,
                            expected_server_uuid=args.expected_server_uuid)
    guard_target(ns, cur)
    if not args.api:
        raise SystemExit('--api is required (no implicit sample/default port)')
    project = os.environ.get('COMPOSE_PROJECT_NAME', '')
    api_port = urlparse(args.api).port
    def container_port(container, cport):
        r = subprocess.run(['docker','inspect','-f',f'{{{{(index (index .NetworkSettings.Ports "{cport}/tcp") 0).HostPort}}}}',container],capture_output=True,text=True)
        if r.returncode: raise RuntimeError(r.stderr)
        return int(r.stdout.strip())
    def container_project(container):
        r = subprocess.run(['docker','inspect','-f','{{index .Config.Labels "com.docker.compose.project"}}',container],capture_output=True,text=True)
        if r.returncode: raise RuntimeError(r.stderr)
        return r.stdout.strip()
    for c, cp, hp in [(f'{project}-backend-1',8080,api_port),(f'{project}-mysql-primary',3306,args.port)]:
        if container_project(c) != project or container_port(c,cp) != hp:
            raise SystemExit(f'identity mismatch container={c} label={container_project(c)} port_map={container_port(c,cp)} expected_project={project} expected_host_port={hp}')
    base = args.api.rsplit('/api/v1',1)[0]
    try:
        h = requests.get(base + '/api/v1/health', timeout=10).json()
        inst = (h.get('data') or {}).get('instanceId')
    except Exception as ex:
        raise SystemExit(f'health identity check failed: {ex}')
    if inst != project:
        raise SystemExit(f'API instanceId mismatch: {inst} != {project}')
    cur.execute('SELECT COUNT(*) FROM shop_order')
    if cur.fetchone()[0] != 0:
        raise SystemExit('drill requires a fresh disposable schema with zero orders')
    out_lines = []

    def scalar(sql, params=()):
        cur.execute(sql, params); return cur.fetchone()[0]

    try:
        log('== v3 isolated concurrency / rollback drill ==')
        log(f'api={args.api} port={args.port} project={os.environ.get("COMPOSE_PROJECT_NAME")}')
        buyer_a = login(args.api, 'buyer_a'); buyer_b = login(args.api, 'buyer_b'); clerk = login(args.api, 'clerk')
        # 1. two buyers race for last unit of product 3
        cur.execute('UPDATE inventory SET available=1 WHERE product_id=3')
        ia = add_cart(args.api, buyer_a, 3)
        ib = add_cart(args.api, buyer_b, 3)
        res = {}
        def run_checkout(k, tok, item):
            res[k] = checkout(args.api, tok, item)
        ts = [threading.Thread(target=run_checkout, args=('a', buyer_a, ia)), threading.Thread(target=run_checkout, args=('b', buyer_b, ib))]
        [t.start() for t in ts]; [t.join() for t in ts]
        codes = sorted(v[0] for v in res.values())
        stock3 = scalar('SELECT available FROM inventory WHERE product_id=3')
        log(f'last-unit race: http={codes} stock3={stock3} orders_product3={scalar("SELECT COUNT(*) FROM order_item WHERE product_id=3")}')
        assert codes == [200, 409], res
        assert stock3 == 0
        assert scalar('SELECT COUNT(*) FROM order_item WHERE product_id=3') == 1
        ok_key = [k for k, v in res.items() if v[0] == 200][0]
        order3 = res[ok_key][1]['data']['id']
        # 1b. same requestKey replay: same payload returns original order; different payload rejected; no side effects
        cur.execute('UPDATE inventory SET available=10 WHERE product_id=2')
        iid = add_cart(args.api, buyer_a, 2, 1)
        idem_key = 'drill-idem-' + uuid.uuid4().hex
        payload_same = {'requestKey': idem_key, 'items': [{'cartItemId': iid['id'], 'version': iid['version']}]}
        st1, b1 = api(args.api, 'POST', '/orders', buyer_a, payload_same); assert st1 == 200, b1
        first_id = b1['data']['id']; stock2 = scalar('SELECT available FROM inventory WHERE product_id=2')
        c_orders = scalar('SELECT COUNT(*) FROM shop_order'); c_items = scalar('SELECT COUNT(*) FROM order_item')
        c_moves = scalar('SELECT COUNT(*) FROM stock_movement'); c_buy = scalar("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_type='buy'")
        st2, b2 = api(args.api, 'POST', '/orders', buyer_a, payload_same)
        log(f'idempotent checkout same payload: http={[st1,st2]} first={first_id} replay={(b2.get("data") or {}).get("id")} stock2={scalar("SELECT available FROM inventory WHERE product_id=2")}')
        assert st2 == 200 and str((b2.get('data') or {}).get('id')) == str(first_id)
        assert scalar('SELECT available FROM inventory WHERE product_id=2') == stock2
        assert (scalar('SELECT COUNT(*) FROM shop_order'), scalar('SELECT COUNT(*) FROM order_item'), scalar('SELECT COUNT(*) FROM stock_movement'), scalar("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_type='buy'")) == (c_orders,c_items,c_moves,c_buy)
        payload_diff = {'requestKey': idem_key, 'items': [{'cartItemId': iid['id'], 'version': iid['version'] + 1}]}
        st3, b3 = api(args.api, 'POST', '/orders', buyer_a, payload_diff)
        log(f'idempotent checkout different payload: http={st3} code={b3.get("code")} state_unchanged={scalar("SELECT COUNT(*) FROM shop_order")==c_orders and scalar("SELECT available FROM inventory WHERE product_id=2")==stock2}')
        assert st3 == 409 and b3.get('code') == 'IDEMPOTENCY_CONFLICT', (st3, b3)
        assert scalar('SELECT COUNT(*) FROM shop_order') == c_orders and scalar('SELECT available FROM inventory WHERE product_id=2') == stock2
        # 2. duplicate settlement of the pending order
        cur.execute('UPDATE inventory SET available=5 WHERE product_id=1')
        i1 = add_cart(args.api, buyer_a, 1, 2)
        st, body = checkout(args.api, buyer_a, i1)
        assert st == 200, body
        pending_id = body['data']['id']
        settle_res = {}
        def do_settle(k):
            settle_res[k] = api(args.api, 'POST', f'/staff/orders/{pending_id}/complete', clerk, {'receivedAmount': '19.80'})
        ts = [threading.Thread(target=do_settle, args=(i,)) for i in range(2)]
        [t.start() for t in ts]; [t.join() for t in ts]
        scodes = sorted(v[0] for v in settle_res.values())
        hist_completed = scalar("SELECT COUNT(*) FROM order_status_history WHERE order_id=%s AND to_status='COMPLETED'", (pending_id,))
        log(f'duplicate settle order={pending_id}: http={scodes} completed_history={hist_completed} status={scalar("SELECT status FROM shop_order WHERE id=%s", (pending_id,))} (idempotent 200/200 or 200/409 both accepted only if exactly one completion history)')
        assert all(c in (200, 409) for c in scodes) and 200 in scodes, settle_res
        assert hist_completed == 1
        assert scalar('SELECT status FROM shop_order WHERE id=%s', (pending_id,)) == 'COMPLETED'
        assert scalar("SELECT COUNT(*) FROM order_status_history WHERE order_id=%s", (pending_id,)) == 2
        # 3. settle vs cancel race on another pending order
        i2 = add_cart(args.api, buyer_b, 1, 1)
        st, body = checkout(args.api, buyer_b, i2)
        assert st == 200, body
        race_id = body['data']['id']
        race_res = {}
        def cancel_it(): race_res['cancel'] = api(args.api, 'POST', f'/orders/{race_id}/cancel', buyer_b)
        def settle_it(): race_res['settle'] = api(args.api, 'POST', f'/staff/orders/{race_id}/complete', clerk, {'receivedAmount': '9.90'})
        ts = [threading.Thread(target=cancel_it), threading.Thread(target=settle_it)]
        [t.start() for t in ts]; [t.join() for t in ts]
        rcodes = sorted(v[0] for v in race_res.values())
        final = scalar('SELECT status FROM shop_order WHERE id=%s', (race_id,))
        log(f'settle-vs-cancel order={race_id}: http={rcodes} final={final} histories={scalar("SELECT COUNT(*) FROM order_status_history WHERE order_id=%s AND to_status IN (\'COMPLETED\',\'CANCELLED\')", (race_id,))}')
        assert rcodes == [200, 409], race_res
        assert final in ('COMPLETED', 'CANCELLED')
        # 4. fault injection after both inventory deductions
        cur.execute('UPDATE inventory SET available=1 WHERE product_id=1')
        cur.execute('UPDATE inventory SET available=10 WHERE product_id=2')
        cur.execute('SELECT product_id, available FROM inventory WHERE product_id IN (1,2)'); before = {r[0]: r[1] for r in cur.fetchall()}
        orders_before = scalar('SELECT COUNT(*) FROM shop_order')
        c1 = add_cart(args.api, buyer_a, 1, 1); c2 = add_cart(args.api, buyer_a, 2, 1)
        cur.execute('DROP TRIGGER IF EXISTS fail_stock_movement_v3')
        cur.execute("""CREATE TRIGGER fail_stock_movement_v3 BEFORE INSERT ON stock_movement FOR EACH ROW
                       BEGIN IF NEW.product_id=2 AND NEW.kind='ORDER_DEDUCT' THEN DO SLEEP(4);
                       SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='drill fault after both deductions'; END IF; END""")
        try:
            rollback_res = {}
            def do_rb():
                rollback_res['v'] = api(args.api, 'POST', '/orders', buyer_a, {'requestKey': 'drill-rb-' + uuid.uuid4().hex,
                    'items': [{'cartItemId': c1['id'], 'version': c1['version']}, {'cartItemId': c2['id'], 'version': c2['version']}]})
            t = threading.Thread(target=do_rb); t.start()
            during = None; deadline = time.time() + 15
            ru = pymysql.connect(host=args.host, port=args.port, user='root', password=args.password,
                                 database='daily_shop', charset='utf8mb4', autocommit=True)
            try:
                ruc = ru.cursor()
                while time.time() < deadline and t.is_alive():
                    ruc.execute('SET SESSION TRANSACTION ISOLATION LEVEL READ UNCOMMITTED')
                    ruc.execute('START TRANSACTION')
                    ruc.execute('SELECT product_id, available FROM inventory WHERE product_id IN (1,2) ORDER BY product_id')
                    during = ruc.fetchall(); ruc.execute('COMMIT')
                    if during == ((1, 0), (2, 9)): break
                    time.sleep(0.05)
            finally:
                ru.close()
            t.join(timeout=20)
            cur.execute('SELECT product_id, available FROM inventory WHERE product_id IN (1,2)'); after = {r[0]: r[1] for r in cur.fetchall()}
            log(f'fault-injection rollback: http={rollback_res["v"][0]} during={during} before={before} after={after} orders_unchanged={scalar("SELECT COUNT(*) FROM shop_order")==orders_before}')
            assert rollback_res['v'][0] >= 500
            assert during == ((1, 0), (2, 9)), during
            assert after == before, (after, before)
            assert scalar('SELECT COUNT(*) FROM shop_order') == orders_before
            assert scalar("SELECT COUNT(*) FROM stock_movement WHERE op_key LIKE 'DEDUCT:%%' AND order_id NOT IN (SELECT id FROM shop_order)") == 0
        finally:
            cur.execute('DROP TRIGGER IF EXISTS fail_stock_movement_v3')
        trig_left = scalar("SELECT COUNT(*) FROM information_schema.triggers WHERE trigger_schema='daily_shop' AND trigger_name='fail_stock_movement_v3'")
        health = requests.get(args.api.rsplit('/api/v1',1)[0] + '/api/v1/health/live', timeout=10)
        log(f'post-fault recovery: trigger_removed={trig_left==0} health_live_http={health.status_code} inventory={after}')
        assert trig_left == 0 and health.status_code == 200
        log('[PASS] all four isolated concurrency/rollback drills + idempotent checkout completed')
        log('note: this script wrote test rows only inside disposable isolated target; never run on daily/demo/v2full/final sample.')
        args.out = Path(args.out); args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text('\n'.join(LINES) + '\n', encoding='utf-8')
        print('written', args.out)
    finally:
        conn.close()


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    main()
