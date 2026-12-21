#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
验证 AI 工具在从库不可用时的降级路径：应使用主库上的 analytics_ro 只读账号，
而不是主应用 shop 账号。输出 evidence/assistant/readonly_fallback.txt。
"""
import os
import subprocess
import sys
import time

import pymysql
import requests

API = os.environ.get("API_BASE", f"http://localhost:{os.environ.get('SERVER_PORT', '8080')}/api/v1")
ROOT_PW = os.environ.get("MYSQL_ROOT_PASSWORD", "CHANGE_ME_BEFORE_USE")
OUT = os.path.join(os.environ.get("EVIDENCE_DIR", "evidence"), "assistant", "readonly_fallback.txt")
PROJECT = os.environ.get("COMPOSE_PROJECT_NAME", "daily-shop")
PREFIX = os.environ.get("INSTANCE_PREFIX", "daily-shop")
PRIMARY_PORT = int(os.environ.get("MYSQL_PRIMARY_PORT", "3308"))
LINES = []


def log(msg=""):
    print(msg)
    LINES.append(str(msg))


def docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def health():
    r = requests.get(API + "/health", timeout=10)
    return r.json()["data"]


def wait_replica(expected, timeout=90):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = health()
        if last["checks"]["replica"]["available"] is expected:
            return last
        time.sleep(2)
    raise AssertionError(f"replica available != {expected}, last={last}")


def login(name):
    r = requests.post(API + "/auth/login", json={"loginName": name, "password": "Passw0rd!"}, timeout=20)
    return r.json()["data"]["token"]


def main():

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lab_guard import verified_lab as require_lab
    identity = require_lab("verify_analytics_fallback.py")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    log("== Analytics fallback with replica down ==")
    log("expected: AssistantToolService falls back to primary analytics_ro (column-level SELECT), not shop")
    compose = subprocess.run(["docker", "compose", "--env-file", ".env.lab", "-p", PROJECT, "stop", "mysql-replica"], capture_output=True, text=True)
    if compose.returncode != 0:
        raise RuntimeError(compose.stderr)
    try:
        h1 = wait_replica(False)
        log(f"replica stopped, health available={h1['checks']['replica']['available']}")
        token = login("ops")
        r = requests.post(API + "/ops/assistant/query",
                          headers={"Authorization": "Bearer " + token},
                          json={"question": "2017年12月1日真实样本加购多少次？", "source": "TIANCHI"},
                          timeout=60)
        body = r.json()
        data = body.get("data", {})
        log(f"assistant HTTP {r.status_code}, engine={data.get('engine')}, tool={data.get('tool')}, "
            f"rows={data.get('rows')}, degraded={data.get('degraded')}")
        assert r.status_code == 200 and data.get("tool") == "countByType"
        assert data["rows"][0]["count"] == 6202

        # Verify the same tool call using its unique response ID, not an unrelated login.
        request_id = body["requestId"]
        expected = f"LAB_ANALYTICS request={request_id} account=analytics_ro@% server={identity['uuid']}"
        if os.environ.get("BACKEND_LOG"):
            with open(os.environ["BACKEND_LOG"], encoding="utf-8", errors="replace") as f:
                tail = f.read()
        else:
            logs = docker("compose", "--env-file", ".env.lab", "-p", PROJECT, "--profile", "app",
                          "logs", "--tail", "300", "backend")
            logs.check_returncode()
            tail = logs.stdout
        assert expected in tail, "No matching tool connection audit for the current request"
        log(f"requestId={request_id} CURRENT_USER()=analytics_ro@% server_uuid=matched_lab_primary")
        log("[PASS] same request, same connection, expected account and primary UUID")
    finally:
        subprocess.run(["docker", "compose", "--env-file", ".env.lab", "-p", PROJECT, "start", "mysql-replica"], capture_output=True)
        for _ in range(90):
            if docker("inspect", "-f", "{{.State.Health.Status}}", f"{PREFIX}-mysql-replica").stdout.strip() == "healthy":
                break
            time.sleep(1)
        status = docker("exec", f"{PREFIX}-mysql-replica", "mysql", "-uroot", f"-p{ROOT_PW}",
                        "-e", "SHOW REPLICA STATUS\\G")
        if "Replica_SQL_Running: Yes" not in status.stdout:
            docker("exec", f"{PREFIX}-mysql-replica", "mysql", "-uroot", f"-p{ROOT_PW}",
                   "-e", "START REPLICA")
            time.sleep(3)
        h2 = wait_replica(True)
        log(f"replica restarted, available={h2['checks']['replica']['available']}, "
            f"lag={h2['checks']['replica']['lagSeconds']}")
        with open(OUT, "w", encoding="utf-8") as f:
            f.write("\n".join(LINES) + "\n")
        print(f"evidence -> {OUT}")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
