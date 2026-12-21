#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M2 交易闭环验收脚本：直接调用 REST API，并用 SQL 核对库存、流水、状态历史与事件。

覆盖：
- 浏览 pv 的 viewId 幂等
- 单件结算、同请求键重放、取消回补
- 两件商品逆序重放保持原单
- S2+S3 缺货预检（整笔不进入扣减；真正回滚由 verify_rollback.py 故障注入证明）
- 两买家并发抢最后一件 S1（只准一笔成功）
- 补货请求键幂等
- 角色越权 403
- 运行结束后重置演示状态

用法：python -I scripts/verify_m2.py
输出：控制台 + evidence/concurrency/m2_acceptance.txt
"""
import json
import os
import sys
import threading
import time
import uuid
from datetime import datetime, timezone

import pymysql
import requests

BASE = os.environ.get("API_BASE", f"http://localhost:{os.environ.get('SERVER_PORT', '8080')}/api/v1")
DB = dict(host=os.environ.get("DB_HOST", "127.0.0.1"),
          port=int(os.environ.get("MYSQL_PRIMARY_PORT", "3308")),
          user=os.environ.get("DB_USER", "shop"),
          password=os.environ.get("DB_PASSWORD", "CHANGE_ME_BEFORE_USE"),
          database="daily_shop", charset="utf8mb4", autocommit=True)
EVIDENCE = os.path.join(os.environ.get("EVIDENCE_DIR", "evidence"), "concurrency", "m2_acceptance.txt")
LINES = []


def log(msg=""):
    print(msg)
    LINES.append(msg)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def api(method, path, token=None, body=None, timeout=60):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    response = requests.request(method, BASE + path, headers=headers,
                                json=body, timeout=timeout)
    try:
        payload = response.json()
    except Exception:
        payload = {"raw": response.text}
    return response.status_code, payload


def login(name):
    status, body = api("POST", "/auth/login", body={"loginName": name, "password": "Passw0rd!"})
    assert status == 200, (name, status, body)
    return body["data"]["token"]


def db():
    return pymysql.connect(**DB)


def reset():
    from lab_guard import reset_lab
    reset_lab()


def scalar(sql, args=None):
    with db() as conn, conn.cursor() as cur:
        cur.execute(sql, args or ())
        row = cur.fetchone()
        return row[0] if row else None


def rows(sql, args=None):
    with db() as conn, conn.cursor() as cur:
        cur.execute(sql, args or ())
        return cur.fetchall()


def key(prefix):
    return prefix + "-" + uuid.uuid4().hex


def add_cart(token, product_id, qty, request_key=None):
    status, body = api("POST", "/cart/items", token,
                       {"productId": product_id, "qty": qty,
                        "requestKey": request_key or key("cart")})
    assert status == 200, (status, body)
    return body["data"]


def item_of(cart, product_id):
    for item in cart["items"]:
        if item["productId"] == str(product_id):
            return item
    raise AssertionError(f"product {product_id} not in cart")


def checkout(token, cart_item, request_key, extra=None):
    items = [{"cartItemId": cart_item["id"], "version": cart_item["version"]}]
    if extra:
        items += [{"cartItemId": extra["id"], "version": extra["version"]}]
    return api("POST", "/orders", token, {"requestKey": request_key, "items": items})


def main():

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lab_guard import verified_lab as require_lab
    require_lab("verify_m2.py")
    os.makedirs(os.path.dirname(EVIDENCE), exist_ok=True)
    reset()
    log(f"== M2 acceptance {now()} ==")
    log(f"API={BASE} DB={DB['host']}:{DB['port']}")
    ta = login("buyer_a")
    tb = login("buyer_b")
    tc = login("clerk")
    to = login("ops")

    # 种子核对
    status, body = api("GET", "/products", ta)
    assert status == 200 and len(body["data"]) == 3
    products = {p["id"]: p for p in body["data"]}
    assert products["1"]["available"] == 1 and products["2"]["available"] == 10 and products["3"]["available"] == 0
    log("[PASS] 种子商品与初始库存 1/10/0")

    # 1. pv 幂等
    view_id = uuid.uuid4().hex
    api("GET", "/products/1", ta)
    status1, _ = api("POST", "/products/1/views", ta, {"viewId": view_id})
    status2, _ = api("POST", "/products/1/views", ta, {"viewId": view_id})
    pv_count = scalar("SELECT COUNT(*) FROM behavior_event "
                      "WHERE source='LIVE' AND event_type='pv' AND event_key=%s",
                      (f"PV:1:1:{view_id}",))
    assert status1 == 200 and status2 == 200 and pv_count == 1
    api("POST", "/products/1/views", ta, {"viewId": uuid.uuid4().hex})
    assert scalar("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_type='pv'") == 2
    log("[PASS] 同一 viewId 重发只写 1 条 pv；重新打开换 viewId 再写 1 条")

    # 2. 单件结算 + 重放 + 取消
    reset()
    cart = add_cart(ta, 1, 1)
    s1 = item_of(cart, 1)
    ck_key = key("checkout")
    status, body = checkout(ta, s1, ck_key)
    assert status == 200, (status, body)
    order = body["data"]
    assert order["status"] == "PENDING" and order["total"] == "9.90"
    status, replay = checkout(ta, s1, ck_key)
    assert status == 200 and replay["data"]["id"] == order["id"]
    assert scalar("SELECT available FROM inventory WHERE product_id=1") == 0
    assert scalar("SELECT COUNT(*) FROM stock_movement WHERE kind='ORDER_DEDUCT'") == 1
    assert scalar("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_type='buy'") == 1
    assert scalar("SELECT COUNT(*) FROM cart_item WHERE cart_id=1") == 0
    log(f"[PASS] S1 结算生成订单 #{order['id']}，库存归零、1 条扣减流水、1 条 buy；同键重放返回原单")

    status, _ = api("POST", f"/orders/{order['id']}/cancel", ta)
    status2, again = api("POST", f"/orders/{order['id']}/cancel", ta)
    assert status == 200 and status2 == 200 and again["data"]["status"] == "CANCELLED"
    assert scalar("SELECT available FROM inventory WHERE product_id=1") == 1
    assert scalar("SELECT COUNT(*) FROM stock_movement WHERE kind='CANCEL_RETURN'") == 1
    assert scalar("SELECT status FROM shop_order WHERE id=%s", (order["id"],)) == "CANCELLED"
    assert scalar("SELECT COUNT(*) FROM order_status_history WHERE order_id=%s AND to_status='CANCELLED'",
                  (order["id"],)) == 1
    log("[PASS] 取消两次幂等：余额回补到 1，只写 1 条回补流水")

    # 3. 两件商品逆序重放
    reset()
    cart = add_cart(ta, 1, 1)
    s1 = item_of(cart, 1)
    cart = add_cart(ta, 2, 1)
    s2 = item_of(cart, 2)
    ck_key = key("checkout")
    status, body = checkout(ta, s1, ck_key, s2)
    assert status == 200, (status, body)
    oid = body["data"]["id"]
    # 逆序：先 S2 再 S1
    status, replay = api("POST", "/orders", ta, {
        "requestKey": ck_key,
        "items": [{"cartItemId": s2["id"], "version": s2["version"]},
                  {"cartItemId": s1["id"], "version": s1["version"]}]
    })
    assert status == 200 and replay["data"]["id"] == oid
    assert scalar("SELECT COUNT(*) FROM shop_order") == 1
    assert scalar("SELECT COUNT(*) FROM order_item WHERE order_id=%s", (oid,)) == 2
    assert float(scalar("SELECT total_amount FROM shop_order WHERE id=%s", (oid,))) == 49.80
    log("[PASS] 两件商品逆序重放命中同一 request_hash，返回原单，金额 49.80")

    # 4. 缺货预检：整笔不进入扣减
    reset()
    cart = add_cart(ta, 2, 1)
    s2 = item_of(cart, 2)
    cart = add_cart(ta, 3, 1)
    s3 = item_of(cart, 3)
    status, body = checkout(ta, s2, key("checkout"), s3)
    assert status == 409 and body.get("code") == "STOCK_SHORTAGE", (status, body)
    shortages = body["data"]["shortages"]
    assert any(s["productId"] == "3" for s in shortages)
    assert scalar("SELECT available FROM inventory WHERE product_id=2") == 10
    assert scalar("SELECT available FROM inventory WHERE product_id=3") == 0
    assert scalar("SELECT COUNT(*) FROM shop_order") == 0
    assert scalar("SELECT COUNT(*) FROM stock_movement WHERE kind <> 'INIT'") == 0
    assert scalar("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_type='buy'") == 0
    assert scalar("SELECT COUNT(*) FROM cart_item WHERE cart_id=1") == 2
    log("[PASS] S2+S3 结算返回 409 STOCK_SHORTAGE，S2 仍为 10、S3 为 0，购物车行保留，无订单/流水/buy")

    # 5. 并发抢最后一件 S1
    reset()
    ca = add_cart(ta, 1, 1)
    cb = add_cart(tb, 1, 1)
    ia = item_of(ca, 1)
    ib = item_of(cb, 1)
    barrier = threading.Barrier(2)
    results = {}

    def worker(name, token, item):
        barrier.wait()
        results[name] = checkout(token, item, key("concurrent"))

    t1 = threading.Thread(target=worker, args=("A", ta, ia))
    t2 = threading.Thread(target=worker, args=("B", tb, ib))
    t1.start(); t2.start(); t1.join(); t2.join()
    statuses = sorted([results["A"][0], results["B"][0]])
    assert statuses == [200, 409], results
    loser = results["A"] if results["A"][0] == 409 else results["B"]
    assert loser[1].get("code") == "STOCK_SHORTAGE"
    assert scalar("SELECT available FROM inventory WHERE product_id=1") == 0
    assert scalar("SELECT COUNT(*) FROM shop_order") == 1
    assert scalar("SELECT COUNT(*) FROM stock_movement WHERE kind='ORDER_DEDUCT'") == 1
    assert scalar("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_type='buy'") == 1
    log("[PASS] 两买家屏障并发结算 S1：一笔 200、一笔 409；余额 0，仅 1 单/1 扣减流水/1 buy")

    # 6. 补货幂等
    reset()
    rk = key("restock")
    status, body = api("POST", "/staff/restocks", tc,
                       {"productId": 3, "qty": 5, "reason": "验收补货", "requestKey": rk})
    assert status == 200 and body["data"]["available"] == 5
    movement_id = body["data"]["movementId"]
    status, body2 = api("POST", "/staff/restocks", tc,
                        {"productId": 3, "qty": 5, "reason": "验收补货", "requestKey": rk})
    assert status == 200 and body2["data"]["movementId"] == movement_id
    assert scalar("SELECT available FROM inventory WHERE product_id=3") == 5
    assert scalar("SELECT COUNT(*) FROM stock_movement WHERE op_key=%s", ("RESTOCK:" + rk,)) == 1
    log("[PASS] 补货请求键幂等：S3 仅入账一次，余额 5，返回同一流水号")

    # 7. 越权
    assert api("GET", "/staff/inventory", ta)[0] == 403
    assert api("GET", "/ops/overview", tc)[0] == 403
    assert api("GET", "/orders", to)[0] == 403
    log("[PASS] 角色越权访问均返回 403")

    # 8. 运营概览与明细
    status, body = api("GET", "/ops/overview?source=LIVE", to)
    assert status == 200 and set(body["data"]["eventTypeCounts"]) == {"pv", "fav", "cart", "buy"}
    status, body = api("GET", "/ops/events?source=LIVE&limit=5", to)
    assert status == 200 and "items" in body["data"]
    log("[PASS] 运营概览四类口径与行为明细游标接口可用")

    # 复位演示状态
    reset()
    assert scalar("SELECT available FROM inventory WHERE product_id=1") == 1
    assert scalar("SELECT COUNT(*) FROM shop_order") == 0
    log("[PASS] 验收结束，演示状态已复位（S1=1, S2=10, S3=0, 无订单）")
    log("ALL CHECKS PASSED")

    with open(EVIDENCE, "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")
    print(f"evidence -> {EVIDENCE}")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    try:
        main()
    except AssertionError as e:
        log(f"[FAIL] {e}")
        with open(EVIDENCE, "w", encoding="utf-8") as f:
            f.write("\n".join(LINES) + "\n")
        raise
