"""Destructive lab-only demo. Requires a running, empty daily-shop-lab."""
import os
import subprocess
import sys
import uuid
from pathlib import Path

import requests

root = Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0, str(root / "scripts"))
from lab_guard import verified_lab, reset_lab

base = "http://127.0.0.1:45173/api/v1"

def request(path, token=None, data=None):
    r = requests.request("POST" if data else "GET", base + path, json=data,
                         headers={"Authorization": "Bearer " + token} if token else {}, timeout=30)
    r.raise_for_status()
    return r.json()["data"]

def login(name):
    return request("/auth/login",data={"loginName":name,"password":"Passw0rd!"})["token"]

def verify():
    info = verified_lab("persistence")
    assert request("/health")["labDbFingerprint"] == info["fingerprint"]
    return info["uuid"]

def check(order):
    detail = request("/orders/" + order["id"],login("buyer_a"))
    assert detail["id"] == order["id"] and detail["status"] == "PENDING"
    assert detail["totalAmount"] == order["total"] and len(detail["items"]) == 1
    counts = request("/ops/overview?source=TIANCHI",login("ops"))["sourceCounts"]
    assert next(int(c["count"]) for c in counts if c["source"] == "TIANCHI") == 1_000_000
    return f"order={detail['id']} status={detail['status']} total={detail['totalAmount']} TIANCHI=1000000"

def main():
    before = verify()
    token = login("buyer_a")
    assert not request("/cart",token)["items"]
    cart = request("/cart/items",token,dict(productId=1,qty=1,requestKey=uuid.uuid4().hex))
    item = cart["items"][0]
    order = request("/orders",token,dict(requestKey=uuid.uuid4().hex,
        items=[dict(cartItemId=item["id"],version=item["version"])]))
    log = ["before: "+check(order)]
    for name,args in [("stop",[]),("start",["-Mode","app"])]:
        subprocess.run(["pwsh","-NoProfile","-File",name+".ps1","-EnvFile",".env.lab",*args],
                       check=True,timeout=420)
    assert before == verify()
    log += ["after: "+check(order),"PASS PowerShell stop/start, same MySQL server UUID and order"]
    reset_lab()
    text = "\n".join(log)+"\n"
    print(text)
    (Path(os.environ["EVIDENCE_DIR"])/"persistence.txt").write_text(text,encoding="utf8")

if __name__ == "__main__":
    main()
