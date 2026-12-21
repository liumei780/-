#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""B2 反例：故障期间不访问概览，恢复后不清 Redis，旧缓存不得重新生效。"""
import os, subprocess, sys, time, uuid
import pymysql, requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lab_guard import verified_lab as require_lab

API = os.environ.get("API_BASE", f"http://localhost:{os.environ.get('SERVER_PORT', '8080')}/api/v1")
PORT = int(os.environ.get("MYSQL_PRIMARY_PORT", "3308"))
PREFIX = os.environ.get("INSTANCE_PREFIX", "daily-shop")
REPLICA = f"{PREFIX}-mysql-replica"
REDIS = f"{PREFIX}-redis"
DB = dict(host="127.0.0.1", port=PORT, user="root",
          password=os.environ.get("MYSQL_ROOT_PASSWORD", "CHANGE_ME_BEFORE_USE"),
          database="daily_shop", charset="utf8mb4", autocommit=True)
OUT = os.path.join(os.environ.get("EVIDENCE_DIR", "evidence"), "b2_cache_recovery.txt")
LINES = []


def log(m):
    print(m); LINES.append(str(m))


def api(method, path, token=None, body=None):
    h = {"Content-Type": "application/json"}
    if token: h["Authorization"] = "Bearer " + token
    r = requests.request(method, API + path, headers=h, json=body, timeout=30)
    return r.status_code, r.json()


def login(u):
    return api("POST", "/auth/login", body={"loginName": u, "password": "Passw0rd!"})[1]["data"]["token"]


def reset():
    from lab_guard import reset_lab
    reset_lab()


def wait_health(pred, timeout=35):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        last = api("GET", "/health")[1]["data"]
        if pred(last): return last
        time.sleep(1)
    raise AssertionError(f"health timeout: {last}")


def wait_replica_has(event_key, timeout=25):
    end = time.time() + timeout
    c = pymysql.connect(host="127.0.0.1", port=int(os.environ["MYSQL_REPLICA_PORT"]), user="root",
                        password=os.environ.get("MYSQL_ROOT_PASSWORD", "CHANGE_ME_BEFORE_USE"),
                        database="daily_shop", charset="utf8mb4", autocommit=True)
    try:
        while time.time() < end:
            with c.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_key=%s", (event_key,))
                if cur.fetchone()[0] == 1: return
            time.sleep(1)
        raise AssertionError("replica did not catch up")
    finally:
        c.close()


def clear_overview_keys():
    # 只删除本次实验命名空间下 ops:overview 键，不使用 FLUSHDB
    out = subprocess.run(["docker", "exec", REDIS, "redis-cli", "--scan", "--pattern", "ops:overview:v2:*"],
                         capture_output=True, text=True).stdout.split()
    if out:
        subprocess.run(["docker", "exec", REDIS, "redis-cli", "DEL", *out], capture_output=True)


def main():
    require_lab("verify_b2_cache_recovery.py")
    reset(); clear_overview_keys()
    buyer, ops = login("buyer_a"), login("ops")
    log("== B2 cache generation recovery counterexample ==")
    v1 = uuid.uuid4().hex
    k1 = f"PV:1:1:{v1}"
    api("POST", "/products/1/views", buyer, {"viewId": v1})
    wait_replica_has(k1)
    wait_health(lambda d: d["checks"]["replica"]["usable"] is True)
    s, b = api("GET", "/ops/overview?source=LIVE&topK=9", ops)
    d1 = b["data"]
    log(f"warm: pv={d1['eventTypeCounts']['pv']} cached={d1['cached']} readPath={d1['readPath']} asOf={d1['asOf']}")
    assert d1["eventTypeCounts"]["pv"] == 1 and d1["readPath"] == "DB_REPLICA"

    subprocess.run(["docker", "exec", REPLICA, "mysql", "-uroot", f"-p{os.environ.get('MYSQL_ROOT_PASSWORD')}",
                    "-e", "STOP REPLICA SQL_THREAD"], capture_output=True)
    try:
        h = wait_health(lambda d: d["checks"]["replica"]["usable"] is False)
        log(f"replica paused; health usable={h['checks']['replica']['usable']} (no overview request during outage)")
        v2 = uuid.uuid4().hex
        k2 = f"PV:1:1:{v2}"
        api("POST", "/products/1/views", buyer, {"viewId": v2})
        time.sleep(2)
    finally:
        subprocess.run(["docker", "exec", REPLICA, "mysql", "-uroot", f"-p{os.environ.get('MYSQL_ROOT_PASSWORD')}",
                        "-e", "START REPLICA SQL_THREAD"], capture_output=True)
    wait_replica_has(k2)
    wait_health(lambda d: d["checks"]["replica"]["usable"] is True)
    # 关键：不清 Redis，不手工 bump 代次
    s, b = api("GET", "/ops/overview?source=LIVE&topK=9", ops)
    d2 = b["data"]
    log(f"after recovery (no cache clear): pv={d2['eventTypeCounts']['pv']} cached={d2['cached']} "
        f"readPath={d2['readPath']} originDb={d2['originDb']} asOf={d2['asOf']}")
    assert d2["eventTypeCounts"]["pv"] == 2, d2
    assert d2["readPath"] == "DB_REPLICA" and d2["cached"] is False
    # 再请求一次才允许命中新代次缓存
    s, b = api("GET", "/ops/overview?source=LIVE&topK=9", ops)
    d3 = b["data"]
    log(f"second after recovery: pv={d3['eventTypeCounts']['pv']} cached={d3['cached']} readPath={d3['readPath']}")
    assert d3["eventTypeCounts"]["pv"] == 2 and d3["cached"] is True and d3["readPath"] == "REDIS"
    log("[PASS] 故障期间不访问、恢复后不清 Redis：自动切换代次并包含故障期新事件")
    reset()
    with open(OUT, "w", encoding="utf-8") as f: f.write("\n".join(LINES) + "\n")
    print("evidence ->", OUT)


if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8")
    except Exception: pass
    main()
