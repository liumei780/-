"""Offline manifest and project-specific consistency checks. No API server needed."""
import re
from pathlib import Path
import yaml

root = Path(__file__).resolve().parents[1]
files = sorted((root / "ops/k8s").glob("*.yaml"))
objects = {}
for path in files:
    for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
        if not doc:
            continue
        kind, meta = doc["kind"], doc["metadata"]
        key = kind, meta["name"]
        assert key not in objects, key
        if kind != "Namespace":
            assert meta["namespace"] == "daily-shop-lab"
        objects[key] = doc
assert ("Namespace","daily-shop-lab") in objects
for (kind,name),obj in objects.items():
    if kind not in ["Deployment","Pod"]:
        continue
    if kind == "Deployment":
        template = obj["spec"]["template"]
        svc = objects["Service",name]["spec"]
        assert svc["selector"] == template["metadata"]["labels"]
        spec = template["spec"]
        assert svc["ports"][0]["targetPort"] == spec["containers"][0]["ports"][0]["containerPort"]
    else:
        spec = obj["spec"]
    volumes = {v["name"]:v for v in spec.get("volumes",[])}
    for volume in volumes.values():
        if "persistentVolumeClaim" in volume:
            assert ("PersistentVolumeClaim",volume["persistentVolumeClaim"]["claimName"]) in objects
        if "configMap" in volume:
            assert ("ConfigMap",volume["configMap"]["name"]) in objects
    for container in spec["containers"]:
        for mount in container.get("volumeMounts",[]):
            assert mount["name"] in volumes
            assert mount["mountPath"] not in ("/samples","/data/prepared"), (name, mount["mountPath"])
            if mount["mountPath"] == "/var/lib/mysql":
                pvc = volumes[mount["name"]]["persistentVolumeClaim"]["claimName"]
                assert name == "mysql" and pvc == "mysql-data-pvc"
        for ref in container.get("envFrom",[]):
            if "configMapRef" in ref:
                assert ("ConfigMap",ref["configMapRef"]["name"]) in objects
            if "secretRef" in ref:
                secret = objects["Secret",ref["secretRef"]["name"]]["stringData"]
                assert name == "mysql" or "MYSQL_ROOT_PASSWORD" not in secret
        if name=="backend":
            assert container["readinessProbe"]["httpGet"]["path"] == "/api/v1/health"
            assert container["livenessProbe"]["httpGet"]["path"] == "/api/v1/health/live"
sql = objects["ConfigMap","mysql-init-sql"]["data"]
for path in sorted((root/"db/migrations").glob("V*.sql")):
    assert path.read_text(encoding="utf-8-sig").strip() == sql[path.name].strip(), path.name
params = objects["Secret","app-secret"]["stringData"]
for k in ["DB_USER","DB_PASSWORD","ANALYTICS_DB_USER","ANALYTICS_DB_PASSWORD","REPL_PASSWORD"]:
    assert k in params and params[k], k
assert "CREATE USER IF NOT EXISTS '${DB_USER}'" in sql["V999__grants.sh"]
assert "IDENTIFIED BY '${DB_PASSWORD}'" in sql["V999__grants.sh"]
assert "IDENTIFIED BY '${ANALYTICS_DB_PASSWORD}'" in sql["V999__grants.sh"]
assert "CHANGE_ME" not in sql["V003__grants.sql"]
init_script = root / "ops/mysql/init-grants.sh"
assert init_script.read_text(encoding="utf-8-sig").strip() == sql.get("V999__grants.sh", "").strip()
mysql_dep = objects["Deployment","mysql"]["spec"]["template"]["spec"]
mysql_c = mysql_dep["containers"][0]
mounts = {m["mountPath"]: m["name"] for m in mysql_c.get("volumeMounts", [])}
assert mounts.get("/docker-entrypoint-initdb.d") == "init-sql" and mounts.get("/var/lib/mysql") == "data"
mysql_vols = {v["name"]: v for v in mysql_dep.get("volumes", [])}
assert mysql_vols["init-sql"]["configMap"]["name"] == "mysql-init-sql"
assert mysql_vols["data"]["persistentVolumeClaim"]["claimName"] == "mysql-data-pvc"
assert ("PersistentVolumeClaim","mysql-data-pvc") in objects
assert ("PersistentVolumeClaim","samples-pvc") not in objects
env_names = {e["name"] for e in mysql_c.get("env", [])}
for k in ("MYSQL_ROOT_PASSWORD","DB_USER","DB_PASSWORD","ANALYTICS_DB_USER","ANALYTICS_DB_PASSWORD","REPL_PASSWORD"):
    assert k in env_names, k
assert "V999__grants.sh" in sql and "V003__grants.sql" in sql
assert not any("samples" in (v.get("name","")) or "samples-pvc" in str(v) for v in objects["Deployment","backend"]["spec"]["template"]["spec"].get("volumes", []))
print(f"PASS offline only: {len(files)} YAML files, {len(objects)} objects. V001-V011, env-driven V003 grants, probes, mounts, credentials checked. No cluster test.")
