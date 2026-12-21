import hashlib
import uuid
import json
from pathlib import Path
import os
import subprocess
import sys
import urllib.request

DAILY_PORTS = {"3308", "3309", "3310", "6380", "8080", "5173"}


def _die(msg):
    print(f"[REFUSE] {msg}", file=sys.stderr)
    sys.exit(2)


def _docker(*args, check=True):
    r = subprocess.run(["docker", *args], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if check and r.returncode != 0:
        _die(f"docker {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def _label(container, key):
    return _docker("inspect", "-f", "{{index .Config.Labels \"" + key + "\"}}", container)


def require_lab(script):
    """只读校验实验环境身份；任何缺项/冲突/指向日常实例均在写操作前退出。"""
    if os.environ.get("DAILY_SHOP_ENV") != "lab":
        _die(f"{script}: requires DAILY_SHOP_ENV=lab")
    project = os.environ.get("COMPOSE_PROJECT_NAME", "")
    prefix = os.environ.get("INSTANCE_PREFIX", "")
    instance = os.environ.get("INSTANCE_ID", "")
    if project != "daily-shop-lab" or prefix != "daily-shop-lab" or instance != "daily-shop-lab":
        _die(f"{script}: lab identity mismatch project={project!r} prefix={prefix!r} instance={instance!r}")
    host = os.environ.get("DB_HOST", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost"):
        _die(f"{script}: DB_HOST must be loopback for lab, got {host!r}")
    pri = os.environ.get("MYSQL_PRIMARY_PORT", "")
    rep = os.environ.get("MYSQL_REPLICA_PORT", "")
    red = os.environ.get("REDIS_PORT", "")
    srv = os.environ.get("SERVER_PORT", "")
    if (pri, rep, red, srv) != ("4308", "4309", "4379", "48080"):
        _die(f"{script}: lab port mapping mismatch: primary={pri} replica={rep} redis={red} server={srv} "
             f"(expected 4308/4309/4379/48080)")
    rec = os.environ.get("MYSQL_RECOVERY_PORT")
    if rec is not None and rec != "4310":
        _die(f"{script}: recovery port must be 4310 in lab, got {rec}")
    api = os.environ.get("API_BASE") or f"http://localhost:{srv}/api/v1"
    if api not in ("http://127.0.0.1:48080/api/v1", "http://localhost:48080/api/v1"):
        _die(f"{script}: unexpected API endpoint")
    try:
        with urllib.request.urlopen(api + "/health", timeout=5) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if body.get("data", {}).get("instanceId") != "daily-shop-lab":
            _die(f"{script}: API instanceId is not daily-shop-lab: {body.get('data', {}).get('instanceId')}")
    except SystemExit:
        raise
    except Exception as e:
        _die(f"{script}: cannot verify lab API at {api}: {e}")
    try:
        import pymysql
        c = pymysql.connect(host="127.0.0.1", port=int(pri),
                            user=os.environ.get("DB_USER", "shop"),
                            password=os.environ.get("DB_PASSWORD", "CHANGE_ME_BEFORE_USE"),
                            database="daily_shop", connect_timeout=5)
        with c.cursor() as cur:
            cur.execute("SELECT @@server_uuid")
            api_uuid = cur.fetchone()[0]
        c.close()
    except SystemExit:
        raise
    except Exception as e:
        _die(f"{script}: cannot verify lab MySQL: {e}")
    primary = "daily-shop-lab-mysql-primary"
    replica = "daily-shop-lab-mysql-replica"
    redis_c = "daily-shop-lab-redis"
    for container in (primary, replica, redis_c):
        if _label(container, "com.docker.compose.project") != "daily-shop-lab":
            _die(f"{script}: container {container} is not in daily-shop-lab project")
    disk_uuid = _docker("exec", primary, "mysql", "-uroot", f"-p{os.environ.get('MYSQL_ROOT_PASSWORD', 'CHANGE_ME_BEFORE_USE')}",
                        "-N", "-e", "SELECT @@server_uuid", check=False)
    # 容器内密码告警在 stderr；stdout 最后一行即 UUID
    disk_uuid = disk_uuid.splitlines()[-1].strip() if disk_uuid else ""
    if not disk_uuid or disk_uuid != api_uuid:
        _die(f"{script}: MySQL server_uuid mismatch api={api_uuid} container={disk_uuid}")
    return {"uuid": api_uuid, "project": project,
            "fingerprint": body["data"].get("labDbFingerprint")}


def verify_container(service):
    project = "daily-shop-lab"
    container = f"{project}-{service}"
    data = json.loads(_docker("inspect", container))[0]
    labels = data["Config"]["Labels"]
    volume = f"{project}_{service}-data"
    dest = "/data" if service == "redis" else "/var/lib/mysql"
    mounts = [m.get("Name") for m in data["Mounts"] if m["Destination"] == dest]
    host_port = {"mysql-primary": "4308", "mysql-replica": "4309", "mysql-recovery": "4310", "redis": "4379"}[service]
    port = "6379/tcp" if service == "redis" else "3306/tcp"
    mapping = data["NetworkSettings"]["Ports"].get(port)
    port_ok = mapping == [{"HostIp": "127.0.0.1", "HostPort": host_port}]
    if service == "mysql-recovery":
        port_ok = not mapping and data["HostConfig"]["NetworkMode"] == "none"
    if (labels.get("com.docker.compose.project") != project or
            labels.get("com.docker.compose.service") != service or mounts != [volume] or
            not port_ok):
        _die(f"unexpected project, service, port or volume: {container}")


_lab_uuid = None


def reset_lab():
    """Run the shared reset transaction on a connection whose identity was checked."""
    import pymysql
    if not _lab_uuid:
        _die("reset requires live preflight")
    with pymysql.connect(host="127.0.0.1", port=4308, database="daily_shop",
                         user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
                         autocommit=False) as conn, conn.cursor() as cur:
        cur.execute("SELECT @@server_uuid")
        if cur.fetchone()[0] != _lab_uuid:
            _die("target changed before reset")
        script = Path(__file__).with_name("lab_reset.sql").read_text(encoding="utf-8")
        statements = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("--"))
        for statement in statements.split(";"):
            if statement.strip():
                cur.execute(statement)
        conn.commit()


def verified_lab(script):
    global _lab_uuid
    # The lightweight guard and the live topology check are both mandatory for writes.
    info = require_lab(script)
    for service in ("mysql-primary", "mysql-replica", "redis"):
        verify_container(service)
    expected = str(uuid.UUID(bytes=hashlib.md5(info["uuid"].encode("ascii")).digest(), version=3))
    if info["fingerprint"] != expected:
        _die("backend datasource is not the verified lab primary")
    _lab_uuid = info["uuid"]
    return info


if __name__ == "__main__":
    verified_lab(sys.argv[1] if len(sys.argv) > 1 else "shell")
    if "--reset" in sys.argv:
        reset_lab()
    if "--recovery" in sys.argv:
        verify_container("mysql-recovery")
