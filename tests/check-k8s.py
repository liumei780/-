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
            if mount["mountPath"] in ("/samples","/data/prepared","/var/lib/mysql"):
                pvc = volumes[mount["name"]]["persistentVolumeClaim"]["claimName"]
                assert pvc == ("mysql-data-pvc" if name=="mysql" else "samples-pvc")
                if name=="backend":
                    assert mount["readOnly"]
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
for label in ["DB","ANALYTICS_DB"]:
    name = params[label+"_USER"]
    match = re.search("CREATE USER IF NOT EXISTS '"+name+"'.*?IDENTIFIED BY '([^']+)'",sql["V003__grants.sql"])
    assert match and match.group(1) == params[label+"_PASSWORD"]
print(f"PASS offline only: {len(files)} YAML files, {len(objects)} objects. Services, probes, mounts, separate PVCs, credentials and SQL checked. No cluster test.")
