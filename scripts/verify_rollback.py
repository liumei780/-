#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
故障注入：证明“库存已经扣减后发生异常”时整笔事务回滚。

做法：在 stock_movement 上创建临时触发器，当订单扣减 S2 的流水插入时 SIGNAL 45000。
结算 S1+S2 时，S1、S2 的 inventory 都已 UPDATE 扣减，触发器在 S2 流水处抛错，
事务应回滚：库存恢复 1/10，订单/订单行/状态历史/流水/buy 事件全部不存在，购物车行保留。

用法：python -I scripts/verify_rollback.py
输出：evidence/concurrency/rollback_fault.txt
"""
import os
import sys
import threading
import time
import uuid

import pymysql
import requests

BASE = os.environ.get("API_BASE", f"http://localhost:{os.environ.get('SERVER_PORT', '8080')}/api/v1")
DB = dict(host=os.environ.get("DB_HOST", "127.0.0.1"),
          port=int(os.environ.get("MYSQL_PRIMARY_PORT", "3308")),
          user=os.environ.get("DB_ADMIN_USER", "root"),
          password=os.environ.get("DB_ADMIN_PASSWORD", "CHANGE_ME_BEFORE_USE"),
          database="daily_shop", charset="utf8mb4", autocommit=True)
OUT = os.path.join(os.environ.get("EVIDENCE_DIR", "evidence"), "concurrency", "rollback_fault.txt")
LINES = []


def log(msg=""):
    print(msg)
    LINES.append(str(msg))


def api(method, path, token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    r = requests.request(method, BASE + path, headers=headers, json=body, timeout=60)
    try:
        return r.status_code, r.json()
    except Exception:
        return r.status_code, {"raw": r.text}


def login(name):
    status, body = api("POST", "/auth/login", body={"loginName": name, "password": "Passw0rd!"})
    assert status == 200, body
    return body["data"]["token"]


def db():
    return pymysql.connect(**DB)


def reset(cur):
    from lab_guard import reset_lab
    reset_lab()


def scalar(cur, sql, args=None):
    cur.execute(sql, args or ())
    row = cur.fetchone()
    return row[0] if row else None


def main():

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lab_guard import verified_lab as require_lab
    require_lab("verify_rollback.py")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    token = login("buyer_a")
    conn = db()
    cur = conn.cursor()
    reset(cur)
    log("== Fault-injection rollback test ==")
    log("trigger: stock_movement BEFORE INSERT, product_id=2 AND kind='ORDER_DEDUCT' -> SIGNAL 45000")
    log("expected: both S1/S2 deducted, then exception; entire transaction rolls back")

    cart = api("POST", "/cart/items", token,
               {"productId": 1, "qty": 1, "requestKey": "rb-" + uuid.uuid4().hex})[1]["data"]
    s1 = next(i for i in cart["items"] if i["productId"] == "1")
    cart = api("POST", "/cart/items", token,
               {"productId": 2, "qty": 1, "requestKey": "rb-" + uuid.uuid4().hex})[1]["data"]
    s2 = next(i for i in cart["items"] if i["productId"] == "2")
    log(f"cart before checkout: S1 id={s1['id']} version={s1['version']}, "
        f"S2 id={s2['id']} version={s2['version']}")

    trigger_created = False
    try:
        cur.execute("DROP TRIGGER IF EXISTS fail_stock_movement")
        cur.execute("""
            CREATE TRIGGER fail_stock_movement
            BEFORE INSERT ON stock_movement
            FOR EACH ROW
            BEGIN
              IF NEW.product_id = 2 AND NEW.kind = 'ORDER_DEDUCT' THEN
                -- 在 S1、S2 都已 UPDATE 扣减后停顿 5 秒，供另一个连接以
                -- READ UNCOMMITTED 观察未提交库存，再抛错触发整笔回滚。
                DO SLEEP(5);
                SIGNAL SQLSTATE '45000'
                  SET MESSAGE_TEXT = 'fault injection after both inventory deductions';
              END IF;
            END
        """)
        trigger_created = True
        result = {}

        def do_checkout():
            result["response"] = api("POST", "/orders", token, {
                "requestKey": "rollback-" + uuid.uuid4().hex,
                "items": [
                    {"cartItemId": s1["id"], "version": s1["version"]},
                    {"cartItemId": s2["id"], "version": s2["version"]}
                ]
            })

        worker = threading.Thread(target=do_checkout)
        worker.start()
        # 不靠固定 sleep：轮询到“两笔都已扣减”的未提交现场再继续，
        # 慢机器/现场负载高时最多等 20 秒；看到 0/9 后立即进入回滚核验。
        expected_during = ((1, 0), (2, 9))
        during = None
        attempts = 0
        deadline = time.time() + 20
        while time.time() < deadline:
            attempts += 1
            ru = pymysql.connect(**DB)
            try:
                with ru.cursor() as ruc:
                    ruc.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ UNCOMMITTED")
                    ruc.execute("START TRANSACTION")
                    ruc.execute("SELECT product_id, available FROM inventory "
                                "WHERE product_id IN (1,2) ORDER BY product_id")
                    during = ruc.fetchall()
            finally:
                ru.close()
            if during == expected_during:
                break
            if not worker.is_alive():
                break
            time.sleep(0.1)
        log(f"inventory DURING in-flight checkout (READ UNCOMMITTED, "
            f"polls={attempts}): {during}")
        worker.join(timeout=30)
        assert not worker.is_alive(), "checkout thread did not finish"
        status, body = result["response"]
        log(f"checkout HTTP {status}, code={body.get('code')}, message={body.get('message')}")
        assert status >= 500 or body.get("code") == "INTERNAL_ERROR", body
        assert during == ((1, 0), (2, 9)), during

        items = {
            1: scalar(cur, "SELECT available FROM inventory WHERE product_id=1"),
            2: scalar(cur, "SELECT available FROM inventory WHERE product_id=2"),
            3: scalar(cur, "SELECT available FROM inventory WHERE product_id=3"),
        }
        counts = {
            "orders": scalar(cur, "SELECT COUNT(*) FROM shop_order"),
            "order_items": scalar(cur, "SELECT COUNT(*) FROM order_item"),
            "status_history": scalar(cur, "SELECT COUNT(*) FROM order_status_history"),
            "non_init_movements": scalar(cur, "SELECT COUNT(*) FROM stock_movement WHERE kind <> 'INIT'"),
            "live_buy_events": scalar(cur, "SELECT COUNT(*) FROM behavior_event "
                                           "WHERE source='LIVE' AND event_type='buy'"),
            "cart_items": scalar(cur, "SELECT COUNT(*) FROM cart_item WHERE cart_id=1"),
        }
        log(f"inventory after failed checkout: {items}")
        log(f"row counts after rollback: {counts}")
        assert items == {1: 1, 2: 10, 3: 0}, items
        assert counts == {"orders": 0, "order_items": 0, "status_history": 0,
                          "non_init_movements": 0, "live_buy_events": 0,
                          "cart_items": 2}, counts
        log("[PASS] inventory 已扣减后触发器抛错，库存/订单/订单行/状态历史/流水/buy 全部回滚，购物车保留")
    finally:
        if trigger_created:
            cur.execute("DROP TRIGGER IF EXISTS fail_stock_movement")
        reset(cur)
        log("trigger dropped; demo state reset (S1=1, S2=10, S3=0, no orders)")
        with open(OUT, "w", encoding="utf-8") as f:
            f.write("\n".join(LINES) + "\n")
        print(f"evidence -> {OUT}")
        cur.close()
        conn.close()


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
