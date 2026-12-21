#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仅限 daily-shop-lab 的跨文件 PITR 验收。
要求 LIVE 为零且 TIANCHI 已发布。全备后通过 API 跨三个日志写入三条事件，
误删其中两条，在无网络的独立实例重放到删除前，逐键对照。成功后清理剩余测试行。
运行 pwsh -NoProfile -File scripts/run-lab.ps1 -Suite recovery。
"""
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pymysql
import requests

ROOT = Path(__file__).resolve().parent.parent
API = os.environ.get("API_BASE", f"http://localhost:{os.environ.get('SERVER_PORT', '8080')}/api/v1")
ROOT_PW = os.environ.get("MYSQL_ROOT_PASSWORD", "CHANGE_ME_BEFORE_USE")
PREFIX = os.environ.get("INSTANCE_PREFIX", "daily-shop")
PRIMARY = f"{PREFIX}-mysql-primary"
RECOVERY = f"{PREFIX}-mysql-recovery"
PRIMARY_PORT = int(os.environ.get("MYSQL_PRIMARY_PORT", "3308"))
PROJECT = os.environ.get("COMPOSE_PROJECT_NAME", "daily-shop")
OUT = ROOT / os.environ.get("EVIDENCE_DIR", "evidence") / "recovery"
LOG = OUT / "recovery_live.txt"
BACKUP = OUT / "full-backup-live.sql"
REPLAY = OUT / "replay-live.sql"
LINES = []


def log(msg=""):
    print(msg)
    LINES.append(str(msg))


def run(args, **kwargs):
    return subprocess.run(args, capture_output=True, text=True, **kwargs)


def docker(args, **kwargs):
    return run(["docker", *args], **kwargs)


def wait_healthy(name, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = docker(["inspect", "-f", "{{.State.Health.Status}}", name])
        if status.stdout.strip() == "healthy":
            return
        time.sleep(2)
    raise RuntimeError(f"{name} not healthy")


def primary_sql(statement):
    result = docker(["exec", "-i", PRIMARY, "mysql", "-uroot", f"-p{ROOT_PW}",
                     "-N", "-e", statement])
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return [line for line in result.stdout.splitlines() if line.strip()]


def recovery_sql(statement):
    result = docker(["exec", "-i", RECOVERY, "mysql", "-uroot", f"-p{ROOT_PW}",
                     "-N", "-e", statement])
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return [line for line in result.stdout.splitlines() if line.strip()]


def login():
    r = requests.post(API + "/auth/login", json={"loginName": "buyer_a", "password": "Passw0rd!"},
                      timeout=20)
    r.raise_for_status()
    return r.json()["data"]["token"]


def create_live_view(token, view_id):
    r = requests.post(API + "/products/1/views", headers={"Authorization": "Bearer " + token},
                      json={"viewId": view_id}, timeout=20)
    r.raise_for_status()
    return f"PV:1:1:{view_id}"


def binlog_interval(available, first, last):
    if not all(re.fullmatch(r"mysql-bin\.[0-9]+", n) for n in (first, last)):
        raise ValueError("unexpected file names")
    files = available[available.index(first):available.index(last)+1]
    numbers = [int(name.rsplit(".", 1)[1]) for name in files]
    if not files or numbers != list(range(numbers[0], numbers[-1]+1)):
        raise ValueError("incomplete binlog interval")
    return files


def main():

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lab_guard import verified_lab as require_lab, verify_container
    require_lab("recovery_live_drill.py")
    OUT.mkdir(parents=True, exist_ok=True)
    LOG.write_text("", encoding="utf-8")

    log("== LIVE behavior PITR drill ==")
    log("requires a clean lab LIVE baseline")
    tianchi_before = primary_sql("SELECT COUNT(*) FROM daily_shop.behavior_event WHERE source='TIANCHI'")[0]
    live_before = primary_sql("SELECT COUNT(*) FROM daily_shop.behavior_event WHERE source='LIVE'")[0]
    log(f"before backup: TIANCHI={tianchi_before}, LIVE={live_before}")
    assert tianchi_before == "1000000" and live_before == "0"

    global _started_here
    if docker(["inspect", "-f", "{{.State.Running}}", RECOVERY]).stdout.strip() == "true":
        raise RuntimeError("recovery is already in use")
    up = docker(["compose", "--env-file", ".env.lab", "-p", PROJECT, "--profile", "recovery", "up", "-d", "mysql-recovery"], cwd=ROOT)
    if up.returncode:
        raise RuntimeError(up.stderr)
    _started_here = True
    wait_healthy(RECOVERY)
    verify_container("mysql-recovery")

    log("[1/7] full backup with source position")
    with open(BACKUP, "wb") as f:
        result = subprocess.run(
            ["docker", "exec", "-i", PRIMARY, "mysqldump", "-uroot", f"-p{ROOT_PW}",
             "--single-transaction", "--source-data=2", "--set-gtid-purged=OFF",
             "--databases", "daily_shop"],
            stdout=f, stderr=subprocess.DEVNULL, cwd=ROOT)
    if result.returncode != 0:
        raise RuntimeError("mysqldump failed")
    log(f"backup size: {BACKUP.stat().st_size / 1024 / 1024:.1f} MB")

    header = ""
    with open(BACKUP, encoding="utf-8", errors="replace") as f:
        for _ in range(200):
            line = f.readline()
            if "SOURCE_LOG_FILE" in line or "MASTER_LOG_FILE" in line:
                header = line.strip()
                break
    if not header:
        raise RuntimeError("binlog position not found in backup header")
    backup_file = re.search(r"(?:SOURCE|MASTER)_LOG_FILE='([^']+)'", header).group(1)
    backup_pos = re.search(r"(?:SOURCE|MASTER)_LOG_POS=(\d+)", header).group(1)
    log(f"backup position: {backup_file}:{backup_pos}")
    log(header)

    log("[2/7] create 3 LIVE pv events through API")
    token = login()
    keys = []
    for seq in range(3):
        if seq:
            primary_sql("FLUSH BINARY LOGS")
        keys.append(create_live_view(token, uuid.uuid4().hex))
        log(f"event {seq+1} binlog={primary_sql('SHOW BINARY LOG STATUS')[0].split()[0]}")
    live_count = primary_sql("SELECT COUNT(*) FROM daily_shop.behavior_event WHERE source='LIVE'")[0]
    log(f"LIVE after API writes: {live_count}; keys={keys}")
    assert live_count == "3"

    log("[3/7] record delete boundary and delete 2 LIVE events")
    status = primary_sql("SHOW BINARY LOG STATUS")[0]
    delete_file, delete_pos = status.split("\t")[:2]
    log(f"delete boundary: {delete_file}:{delete_pos}")
    db = pymysql.connect(host="127.0.0.1", port=PRIMARY_PORT, user="root", password=ROOT_PW,
                         database="daily_shop", charset="utf8mb4", autocommit=True)
    try:
        with db.cursor() as cur:
            cur.execute("DELETE FROM behavior_event WHERE source='LIVE' "
                        "AND event_key IN (%s,%s)", (keys[0], keys[1]))
    finally:
        db.close()
    remaining = primary_sql("SELECT event_key FROM daily_shop.behavior_event "
                            "WHERE source='LIVE' ORDER BY event_key")
    log(f"after mistaken delete: LIVE count={len(remaining)}, remaining={remaining}")
    assert remaining == [keys[2]]

    log("[4/7] restore full backup into isolated instance")
    docker(["exec", "-i", RECOVERY, "mysql", "-uroot", f"-p{ROOT_PW}",
            "-e", "DROP DATABASE IF EXISTS daily_shop"])
    with open(BACKUP, "rb") as f:
        result = subprocess.run(["docker", "exec", "-i", RECOVERY, "mysql", "-uroot", f"-p{ROOT_PW}"],
                                stdin=f, capture_output=True, cwd=ROOT)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode(errors="replace"))
    live_after_restore = recovery_sql(
        "SELECT COUNT(*) FROM daily_shop.behavior_event WHERE source='LIVE'")[0]
    tianchi_restored = recovery_sql(
        "SELECT COUNT(*) FROM daily_shop.behavior_event WHERE source='TIANCHI'")[0]
    log(f"after full restore: LIVE={live_after_restore} (expected 0), "
        f"TIANCHI={tianchi_restored} (expected 1000000)")
    assert live_after_restore == "0" and tianchi_restored == "1000000"

    log("[5/7] copy binlogs and replay from backup position to before delete")
    if docker(["image", "inspect", "daily-shop-binlog:1.0"]).returncode != 0:
        log("building daily-shop-binlog:1.0 (mysqlbinlog tool image)")
        build = docker(["build", "-f", "ops/recovery/Dockerfile.binlog",
                        "-t", "daily-shop-binlog:1.0", "ops/recovery"], cwd=ROOT)
        if build.returncode != 0:
            raise RuntimeError(build.stderr)
    available = [row.split()[0] for row in primary_sql("SHOW BINARY LOGS")]
    interval = binlog_interval(available, backup_file, delete_file)
    if len(interval) < 3:
        raise RuntimeError("rotation did not span three logs")
    log(f"replay files in order: {interval}")
    primary_sql("FLUSH BINARY LOGS")  # seal the last file before copying
    copied = []
    for name in interval:
        target = OUT / name
        result = docker(["cp", f"{PRIMARY}:/var/lib/mysql/{name}", str(target)])
        if result.returncode != 0:
            raise RuntimeError(result.stderr)
        copied.append(name)
    replay_paths = [f"/recovery/{name}" for name in copied]
    mount = f"{OUT.as_posix()}:/recovery"
    result = subprocess.run(
        ["docker", "run", "--rm", "-v", mount, "daily-shop-binlog:1.0",
         "mysqlbinlog", "--no-defaults", f"--start-position={backup_pos}",
         f"--stop-position={delete_pos}", "--skip-gtids", *replay_paths],
        capture_output=True, cwd=ROOT)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode(errors="replace"))
    REPLAY.write_bytes(result.stdout)
    log(f"replay.sql size: {len(result.stdout) / 1024:.1f} KB")
    apply = subprocess.run(["docker", "exec", "-i", RECOVERY, "mysql", "-uroot", f"-p{ROOT_PW}"],
                           input=result.stdout, capture_output=True, cwd=ROOT)
    if apply.returncode != 0:
        raise RuntimeError(apply.stderr.decode(errors="replace"))

    log("[6/7] verify recovered LIVE events and TIANCHI baseline")
    recovered_keys = recovery_sql(
        "SELECT event_key FROM daily_shop.behavior_event WHERE source='LIVE' ORDER BY event_key")
    recovered_tianchi = recovery_sql(
        "SELECT COUNT(*) FROM daily_shop.behavior_event WHERE source='TIANCHI'")[0]
    log(f"after PITR: LIVE count={len(recovered_keys)}; keys={recovered_keys}")
    log(f"after PITR: TIANCHI={recovered_tianchi}")
    assert len(recovered_keys) == 3
    assert set(recovered_keys) == set(keys)
    assert recovered_tianchi == "1000000"
    log("[PASS] LIVE 3 条行为全部恢复，误删未生效，TIANCHI 1,000,000 未受影响")

    log("[7/7] cleanup")
    primary_sql("DELETE FROM daily_shop.behavior_event WHERE source='LIVE' AND event_key='" + keys[2] + "'")
    for name in copied:
        (OUT / name).unlink(missing_ok=True)
    BACKUP.unlink(missing_ok=True)
    docker(["compose", "--env-file", ".env.lab", "-p", PROJECT, "--profile", "recovery", "stop", "mysql-recovery"], cwd=ROOT).check_returncode()
    _started_here = False
    log("primary demo state reset; large backup/binlog removed; recovery instance stopped")
    log(f"kept: {LOG.name}, {REPLAY.name}")
    LOG.write_text("\n".join(LINES) + "\n", encoding="utf-8")
    print(f"evidence -> {LOG}")


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    try:
        main()
    finally:
        if globals().get("_started_here"):
            docker(["compose", "--env-file", ".env.lab", "-p", PROJECT, "--profile", "recovery",
                    "stop", "mysql-recovery"], cwd=ROOT).check_returncode()
