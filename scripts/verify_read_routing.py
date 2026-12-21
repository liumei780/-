#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
读路由证据：暂停从库 SQL 线程，让从库不可用；此时写主库并调用运营接口，
应返回 replica.usedReplica=false 且能看到主库刚写入的事件；恢复线程后
应回到从库读取并追平。输出 evidence/replica/read_routing.txt。
"""
import json
import os
import subprocess
import sys
import time
import uuid

import pymysql
import requests

API = os.environ.get("API_BASE", f"http://localhost:{os.environ.get('SERVER_PORT', '8080')}/api/v1")
ROOT_PW = os.environ.get("MYSQL_ROOT_PASSWORD", "CHANGE_ME_BEFORE_USE")
PREFIX = os.environ.get("INSTANCE_PREFIX", "daily-shop")
PRIMARY = f"{PREFIX}-mysql-primary"
REPLICA = f"{PREFIX}-mysql-replica"
REDIS = f"{PREFIX}-redis"
PRIMARY_PORT = int(os.environ.get("MYSQL_PRIMARY_PORT", "3308"))
REPLICA_PORT = int(os.environ.get("MYSQL_REPLICA_PORT", "3309"))
DB = dict(host="127.0.0.1", port=PRIMARY_PORT, user="root", password=ROOT_PW,
          database="daily_shop", charset="utf8mb4", autocommit=True)
OUT = os.path.join(os.environ.get("EVIDENCE_DIR", "evidence"), "replica", "read_routing.txt")
LINES = []


def log(msg=""):
    print(msg)
    LINES.append(str(msg))


def docker(*args, check=True):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check)


def sql(port, statement):
    c = pymysql.connect(host="127.0.0.1", port=port, user="root", password=ROOT_PW,
                        database="daily_shop", charset="utf8mb4", autocommit=True)
    try:
        with c.cursor() as cur:
            cur.execute(statement)
            return cur.fetchall()
    finally:
        c.close()


def reset():
    from lab_guard import reset_lab
    reset_lab()


def api(method, path, token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    r = requests.request(method, API + path, headers=headers, json=body, timeout=30)
    return r.status_code, r.json()


def health():
    r = requests.get(API + "/health", timeout=10)
    return r.json()["data"]


def wait_health_available(expected, timeout=35):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = health()
        if last["checks"]["replica"]["available"] is expected:
            return last
        time.sleep(2)
    raise AssertionError(f"replica available != {expected}, last={last}")


_paused = False


def main():
    global _paused

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lab_guard import verified_lab as require_lab
    require_lab("verify_read_routing.py")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    reset()
    docker("exec", REDIS, "sh", "-c", "redis-cli --scan --pattern 'ops:overview:v2:*' | xargs -r redis-cli del >/dev/null")
    buyer = api("POST", "/auth/login", body={"loginName": "buyer_a", "password": "Passw0rd!"})[1]["data"]["token"]
    ops = api("POST", "/auth/login", body={"loginName": "ops", "password": "Passw0rd!"})[1]["data"]["token"]
    log("== Read routing drill: replica unavailable -> primary fallback ==")

    # 先写一条事件，确保复制暂停前从库有基线
    before_view = uuid.uuid4().hex
    api("POST", "/products/1/views", buyer, {"viewId": before_view})

    docker("exec", REPLICA, "mysql", "-uroot", f"-p{ROOT_PW}", "-e", "STOP REPLICA SQL_THREAD")
    _paused = True
    h1 = wait_health_available(False)
    log(f"replica paused, backend health: available={h1['checks']['replica']['available']}, "
        f"lag={h1['checks']['replica']['lagSeconds']}")

    # 暂停后写主库；只有回落主库才能立刻读到
    after_view = uuid.uuid4().hex
    status, body = api("POST", "/products/1/views", buyer, {"viewId": after_view})
    assert status == 200, body
    event_key = f"PV:1:1:{after_view}"
    log(f"wrote LIVE event on primary after pause: {event_key}")

    status, body = api("GET", "/ops/overview?source=LIVE&topK=7", ops)
    overview = body["data"]
    log(f"overview while replica paused: status={status}, "
        f"usedReplica={overview['replica']['usedReplica']}, "
        f"pv={overview['eventTypeCounts']['pv']}, cached={overview['cached']}")
    assert status == 200 and overview["replica"]["usedReplica"] is False
    assert overview["eventTypeCounts"]["pv"] == 2 and overview["readPath"] == "DB_PRIMARY"

    status, body = api("GET", "/ops/events?source=LIVE&limit=20", ops)
    items = body["data"]["items"]
    keys = [x["eventKey"] for x in items]
    log(f"events while replica paused: status={status}, "
        f"usedReplica={body['data']['replica']['usedReplica']}, count={len(items)}, "
        f"contains_after_view={event_key in keys}")
    assert status == 200 and body["data"]["replica"]["usedReplica"] is False
    assert event_key in keys

    docker("exec", REPLICA, "mysql", "-uroot", f"-p{ROOT_PW}", "-e", "START REPLICA SQL_THREAD")
    _paused = False
    h2 = wait_health_available(True)
    # 等待从库应用完成后从从库读，保留 Redis 原状
    for _ in range(30):
        if sql(REPLICA_PORT, f"SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND event_key='{event_key}'")[0][0] == 1:
            break
        time.sleep(1)
    time.sleep(1)
    status, body = api("GET", "/ops/overview?source=LIVE&topK=7", ops)
    overview2 = body["data"]
    status2, body2 = api("GET", "/ops/events?source=LIVE&limit=20", ops)
    keys2 = [x["eventKey"] for x in body2["data"]["items"]]
    log(f"replica resumed, health available={h2['checks']['replica']['available']}, lag={h2['checks']['replica']['lagSeconds']}")
    log(f"overview after resume: status={status}, usedReplica={overview2['replica']['usedReplica']}, "
        f"pv={overview2['eventTypeCounts']['pv']}, cached={overview2['cached']}")
    log(f"events after resume: status={status2}, usedReplica={body2['data']['replica']['usedReplica']}, "
        f"contains_after_view={event_key in keys2}")
    assert status == 200 and overview2["replica"]["usedReplica"] is True
    assert status2 == 200 and body2["data"]["replica"]["usedReplica"] is True
    assert event_key in keys2

    log("[PASS] 暂停复制时运营接口回落主库并读到新事件；恢复后回到从库且追平")
    reset()
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")
    print(f"evidence -> {OUT}")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    try:
        main()
    finally:
        if _paused:
            docker("exec", REPLICA, "mysql", "-uroot", f"-p{ROOT_PW}", "-e", "START REPLICA SQL_THREAD")
