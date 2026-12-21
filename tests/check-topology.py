"""Offline guard and recovery interval tests. No network, Docker or database calls."""
import hashlib
import io
import json
import sys
import uuid
from pathlib import Path
from contextlib import redirect_stderr
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import lab_guard as guard
from recovery_live_drill import binlog_interval


def check(case):
    def inspect(action, container):
        assert action == "inspect"
        service = container.removeprefix("daily-shop-lab-")
        recovery = service == "mysql-recovery"
        redis = service == "redis"
        volume = "daily-shop-lab_" + service + "-data"
        port = {"redis": "4379", "mysql-primary": "4308", "mysql-replica": "4309",
                "mysql-recovery": "4310"}[service]
        if case == "wrong volume" and redis:
            volume = "daily-shop_redis-data"
        if case == "wrong port":
            port = "3308"
        label = "wrong" if case == "wrong service" else service
        mapping = {"HostIp": "0.0.0.0" if case == "public" else "127.0.0.1", "HostPort": port}
        return json.dumps([{
            "Config": {"Labels": {"com.docker.compose.project": "daily-shop-lab",
                                  "com.docker.compose.service": label}},
            "Mounts": [{"Name": volume, "Destination": "/data" if redis else "/var/lib/mysql"}],
            "NetworkSettings": {"Ports": {"6379/tcp" if redis else "3306/tcp":
                None if recovery and case != "recovery published" else [mapping]}},
            "HostConfig": {"NetworkMode": "bridge" if case == "recovery online" else "none"}
        }])

    fingerprint = str(uuid.UUID(bytes=hashlib.md5(b"lab").digest(), version=3))
    info = {"uuid": "lab", "fingerprint": "invalid" if case == "wrong backend" else fingerprint}
    with patch.object(guard, "require_lab", return_value=info), patch.object(guard, "_docker", inspect), redirect_stderr(io.StringIO()):
        try:
            guard.verified_lab("offline")
            guard.verify_container("mysql-recovery")
        except SystemExit as err:
            assert err.code == 2 and case != "normal", case
            print("PASS reject", case)
            return
        assert case == "normal", case
        print("PASS accept normal")


for scenario in ("normal", "wrong service", "wrong volume", "public", "wrong port",
                 "wrong backend", "recovery published", "recovery online"):
    check(scenario)
files = [f"mysql-bin.{n:06d}" for n in range(5, 8)]
assert binlog_interval(files, files[0], files[2]) == files
for sequence, first, last in [(files[::2], 0, 2), (files, 2, 0), (files[1:], 0, 2)]:
    try:
        binlog_interval(sequence, files[first], files[last])
    except ValueError:
        continue
    raise AssertionError(sequence)
print("PASS binlogs: valid, gap, reverse, missing first")
