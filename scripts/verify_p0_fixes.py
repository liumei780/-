#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 专项验收（仅 DAILY_SHOP_ENV=lab）：04A/04B/05/06 修复证据。"""
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pymysql
import requests

BASE = os.environ.get("API_BASE", f"http://localhost:{os.environ.get('SERVER_PORT', '8080')}/api/v1")
PORT = int(os.environ.get("MYSQL_PRIMARY_PORT", "3308"))
PREFIX = os.environ.get("INSTANCE_PREFIX", "daily-shop")
REDIS = f"{PREFIX}-redis"
DB = dict(host="127.0.0.1", port=PORT, user="root",
          password=os.environ.get("MYSQL_ROOT_PASSWORD", "CHANGE_ME_BEFORE_USE"),
          database="daily_shop", charset="utf8mb4", autocommit=True)
OUT = Path(os.environ.get("EVIDENCE_DIR", "evidence")) / "p0_fixes.txt"


def log(msg=""):
    print(msg)
    LINES.append(str(msg))


LINES = []


def api(method, path, token=None, body=None):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    r = requests.request(method, BASE + path, headers=h, json=body, timeout=60)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {"raw": r.text}


def login(name):
    s, b = api("POST", "/auth/login", body={"loginName": name, "password": "Passw0rd!"})
    assert s == 200, b
    return b["data"]["token"]


def db():
    return pymysql.connect(**DB)


def reset():
    from lab_guard import reset_lab
    reset_lab()


def scalar(sql, args=None):
    with db() as c, c.cursor() as cur:
        cur.execute(sql, args or ())
        r = cur.fetchone()
        return r[0] if r else None


def add(token, product, qty, key=None):
    return api("POST", "/cart/items", token,
               {"productId": product, "qty": qty, "requestKey": key or ("k-" + uuid.uuid4().hex)})


def item_of(cart, product):
    return next(i for i in cart["items"] if i["productId"] == str(product))


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lab_guard import verified_lab as require_lab
    require_lab("verify_p0_fixes.py")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    ta, tb, tc, to = login("buyer_a"), login("buyer_b"), login("clerk"), login("ops")
    log("== P0 fixes acceptance (lab) ==")

    # 1. 同买家同键并发结算 S1
    reset()
    cart = add(ta, 1, 1)[1]["data"]
    s1 = item_of(cart, 1)
    key = "same-" + uuid.uuid4().hex
    barrier = threading.Barrier(2)
    results = {}

    def worker(i):
        barrier.wait()
        results[i] = api("POST", "/orders", ta, {
            "requestKey": key,
            "items": [{"cartItemId": s1["id"], "version": s1["version"]}]})

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    statuses = [results[0][0], results[1][0]]
    ids = [results[0][1].get("data", {}).get("id"), results[1][1].get("data", {}).get("id")]
    log(f"same buyer same key: statuses={statuses}, orderIds={ids}")
    assert statuses == [200, 200] and ids[0] == ids[1] and ids[0], results
    assert scalar("SELECT COUNT(*) FROM shop_order") == 1
    assert scalar("SELECT COUNT(*) FROM stock_movement WHERE kind='ORDER_DEDUCT'") == 1
    assert scalar("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_type='buy'") == 1
    assert scalar("SELECT available FROM inventory WHERE product_id=1") == 0
    log("[PASS] 同买家同键并发：两个 200 同订单号，1 单/1 扣减/1 buy，余额 0")

    # 2. 同键异载荷
    reset()
    cart = add(ta, 1, 1)[1]["data"]; a1 = item_of(cart, 1)
    cart = add(ta, 2, 1)[1]["data"]; a2 = item_of(cart, 2)
    k2 = "payload-" + uuid.uuid4().hex
    s, b = api("POST", "/orders", ta, {"requestKey": k2,
               "items": [{"cartItemId": a1["id"], "version": a1["version"]}]})
    assert s == 200, b
    s, b = api("POST", "/orders", ta, {"requestKey": k2,
               "items": [{"cartItemId": a2["id"], "version": a2["version"]}]})
    log(f"same key different payload: HTTP {s}, code={b.get('code')}")
    assert s == 409 and b.get("code") == "IDEMPOTENCY_CONFLICT"
    log("[PASS] 同键异载荷返回 409 IDEMPOTENCY_CONFLICT")

    # 3. 取消与完结竞争
    protected = True
    for round_no in range(1, 9):
        reset()
        cart = add(ta, 1, 1)[1]["data"]; it = item_of(cart, 1)
        s, b = api("POST", "/orders", ta, {"requestKey": "race-" + uuid.uuid4().hex,
                   "items": [{"cartItemId": it["id"], "version": it["version"]}]})
        assert s == 200, b
        oid = b["data"]["id"]
        barrier = threading.Barrier(2)
        r = {}

        def do_cancel():
            barrier.wait(); r["cancel"] = api("POST", f"/orders/{oid}/cancel", ta)

        def do_complete():
            barrier.wait(); r["complete"] = api("POST", f"/staff/orders/{oid}/complete", tc)

        t1 = threading.Thread(target=do_cancel); t2 = threading.Thread(target=do_complete)
        t1.start(); t2.start(); t1.join(); t2.join()
        code_sum = sorted([r["cancel"][0], r["complete"][0]])
        if code_sum != [200, 409]:
            # 同一终态重复操作可能同为 200；仅接受首次竞争一成一败
            protected = False
            log(f"round {round_no}: unexpected statuses {code_sum} {r}")
            break
        st = scalar("SELECT status FROM shop_order WHERE id=%s", (oid,))
        hist = scalar("SELECT COUNT(*) FROM order_status_history WHERE order_id=%s", (oid,))
        returns = scalar("SELECT COUNT(*) FROM stock_movement WHERE kind='CANCEL_RETURN' AND order_id=%s", (oid,))
        inv = scalar("SELECT available FROM inventory WHERE product_id=1")
        assert hist == 2
        if st == "CANCELLED":
            assert inv == 1 and returns == 1
        else:
            assert st == "COMPLETED" and inv == 0 and returns == 0
    assert protected
    log("[PASS] 取消/完结竞争 8 轮：每轮一成一败，终态、库存、状态历史与回补流水一致")

    # 4. 加购幂等与 999 上限
    reset()
    kadd = "cartkey-" + uuid.uuid4().hex
    s, b = add(ta, 1, 1, kadd); assert s == 200
    s, b = add(ta, 1, 1, kadd); assert s == 200
    assert item_of(b["data"], 1)["qty"] == 1
    assert scalar("SELECT COUNT(*) FROM cart_add_request WHERE request_key=%s", (kadd,)) == 1
    assert scalar("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_key=%s",
                  (f"CART:1:{kadd}",)) == 1
    s, b = add(ta, 1, 2, kadd)
    assert s == 409 and b.get("code") == "IDEMPOTENCY_CONFLICT", b
    s, b = add(ta, 2, 1, kadd)
    assert s == 409 and b.get("code") == "IDEMPOTENCY_CONFLICT", b
    s, b = add(ta, 1, 999, "cartlimit-" + uuid.uuid4().hex)
    log(f"merge 1+999: HTTP {s}, code={b.get('code')}")
    assert s == 409 and b.get("code") == "CART_QTY_LIMIT", b
    assert scalar("SELECT qty FROM cart_item WHERE cart_id=1 AND product_id=1") == 1
    assert scalar("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_type='cart'") == 1
    log("[PASS] 加购同键同载荷不重复；异数量/异商品 409；合并超 999 拒绝且不写事件")

    # 5. 助手购买榜类型过滤 + 独立 SQL
    s, b = api("POST", "/ops/assistant/query", to,
               {"question": "2017年12月1日购买次数最多的前3个类目", "source": "TIANCHI"})
    data = b["data"]
    expected = [{"categoryKey": "4145813", "count": 37},
                {"categoryKey": "4756105", "count": 36},
                {"categoryKey": "2885642", "count": 33}]
    log(f"assistant buy top3: tool={data['tool']}, filters={data['filters']}, rows={data['rows']}")
    assert s == 200 and data["tool"] == "topCategories"
    assert data["filters"]["type"] == "buy" and data["rows"] == expected, data
    with db() as c, c.cursor() as cur:
        cur.execute("""SELECT category_key, COUNT(*) n FROM behavior_event
            WHERE source='TIANCHI' AND event_at >= '2017-11-30 16:00:00'
              AND event_at < '2017-12-01 16:00:00' AND category_key IS NOT NULL
              AND event_type='buy' GROUP BY category_key ORDER BY n DESC, category_key ASC LIMIT 3""")
        sql_rows = [{"categoryKey": str(r[0]), "count": r[1]} for r in cur.fetchall()]
    assert sql_rows == expected, sql_rows
    assert "来源 TIANCHI" in data["answer"] and "统计类型 buy" in data["answer"]
    log("[PASS] 助手 topCategories 使用 type=bind；buy 前3与独立 SQL 完全一致：4145813/37, 4756105/36, 2885642/33")

    # 6. 缓存元数据与读路径（等待 ReplicaHealth 探测刷新为可用）
    for _ in range(25):
        h = api("GET", "/health")[1]["data"]
        if h["checks"]["replica"]["usable"] is True:
            break
        time.sleep(1)
    subprocess.run(["docker", "exec", REDIS, "sh", "-c", "redis-cli --scan --pattern 'ops:overview:v2:*' | xargs -r redis-cli del >/dev/null"], capture_output=True)
    s, b1 = api("GET", "/ops/overview?source=TIANCHI&topK=5", to)
    d1 = b1["data"]
    time.sleep(0.05)
    s, b2 = api("GET", "/ops/overview?source=TIANCHI&topK=5", to)
    d2 = b2["data"]
    log(f"overview 1: cached={d1['cached']} readPath={d1['readPath']} originDb={d1['originDb']} asOf={d1['asOf']}")
    log(f"overview 2: cached={d2['cached']} readPath={d2['readPath']} originDb={d2['originDb']} "
        f"asOf={d2['asOf']} servedAt={d2['servedAt']}")
    assert d1["cached"] is False and d1["readPath"] == "DB_REPLICA" and d1["originDb"] == "REPLICA"
    assert d2["cached"] is True and d2["readPath"] == "REDIS" and d2["originDb"] == "REPLICA"
    assert d2["asOf"] == d1["asOf"], "cache hit must preserve generation asOf"
    assert d2["servedAt"] >= d1["servedAt"]
    assert d2["replica"]["usedReplica"] is False
    log("[PASS] 缓存命中保留原 asOf，readPath=REDIS/originDb=REPLICA，usedReplica=false")

    reset()
    log("ALL P0 CHECKS PASSED")
    OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8")
    print(f"evidence -> {OUT}")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    try:
        main()
    except Exception:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8")
        raise
