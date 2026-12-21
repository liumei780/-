#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性隔离环境主从延迟/回主只读回退演练：停止从库 SQL 线程 -> 概览应回主 -> 追平后恢复读从。"""
import argparse, json, os, subprocess, sys, time, urllib.request
ROOT = __import__('pathlib').Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from generate_shop_history import guard_target
import pymysql

def call(base, path, obj=None, token=None):
    data = json.dumps(obj, ensure_ascii=False).encode() if obj is not None else None
    req = urllib.request.Request(base + path, data=data, headers={'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--api', required=True)
    ap.add_argument('--port', type=int, required=True)
    ap.add_argument('--replica-container', required=True)
    ap.add_argument('--project', required=True)
    ap.add_argument('--expected-server-uuid', required=True)
    ap.add_argument('--password', default=os.environ.get('MYSQL_ROOT_PASSWORD', ''))
    ap.add_argument('--out', default=str(ROOT / 'docs/evidence-v3/replication-fallback.txt'))
    a = ap.parse_args()
    conn = pymysql.connect(host='127.0.0.1', port=a.port, user='root', password=a.password, database='daily_shop', charset='utf8mb4', autocommit=True)
    cur = conn.cursor()
    guard_target(argparse.Namespace(host='127.0.0.1', port=a.port, project=a.project, expected_server_uuid=a.expected_server_uuid), cur)
    lines = []
    def log(s): print(s); lines.append(str(s))
    def docker(args): return subprocess.run(['docker', *args], capture_output=True, text=True)
    def replica_sql(sql):
        r = docker(['exec', a.replica_container, 'mysql', '-uroot', f'-p{a.password}', '-N', '-e', sql])
        if r.returncode: raise RuntimeError(r.stderr)
        return r.stdout.strip()
    st, body = call(a.api, '/auth/login', {'loginName': 'ops', 'password': 'Passw0rd!'})
    assert st == 200, body
    ops = body['data']['token']
    st, body = call(a.api, '/auth/login', {'loginName': 'buyer_a', 'password': 'Passw0rd!'})
    buyer = body['data']['token']
    verify_id = 'repl-drill-' + str(int(time.time()))
    st, body = call(a.api, '/products/1/views', {'viewId': verify_id}, buyer)
    assert st in (200, 201), body
    # wait replication catches event
    for _ in range(30):
        r = replica_sql(f"SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key='PV:1:1:{verify_id}'")
        if r == '1': break
        time.sleep(1)
    time.sleep(11)  # let ReplicaHealth poll fresh healthy state
    st, ov1 = call(a.api, '/ops/overview', token=ops)
    d1 = ov1.get('data', {}); log(f'baseline: http={st} readPath={d1.get("readPath")} originDb={d1.get("originDb")} cached={d1.get("cached")} replica={d1.get("replica")}')
    # stop replica SQL thread to simulate lag/unknown replication; do not touch primary data
    replica_sql('STOP REPLICA SQL_THREAD')
    lag = None
    for i in range(25):
        time.sleep(2)
        st, ov2 = call(a.api, '/ops/overview', token=ops)
        d2 = ov2.get('data', {})
        if d2.get('readPath') == 'DB_PRIMARY' and d2.get('originDb') == 'PRIMARY':
            lag = i; break
    log(f'after STOP REPLICA SQL_THREAD: http={st} readPath={d2.get("readPath")} originDb={d2.get("originDb")} cached={d2.get("cached")} replica={d2.get("replica")} waited_cycles={lag}')
    assert d2.get('originDb') == 'PRIMARY'
    # restore replication and wait catch-up + health
    replica_sql('START REPLICA SQL_THREAD')
    for _ in range(40):
        sec = replica_sql("SHOW REPLICA STATUS\\G")
        if 'Seconds_Behind_Source: 0' in sec and 'Replica_SQL_Running: Yes' in sec: break
        time.sleep(1)
    time.sleep(12)
    st, ov3 = call(a.api, '/ops/overview', token=ops)
    d3 = ov3.get('data', {}); log(f'after catch-up/read-from-replica: http={st} readPath={d3.get("readPath")} originDb={d3.get("originDb")} cached={d3.get("cached")} replica={d3.get("replica")}')
    # assistant still works while fallback (replica healthy now); also query read-only
    st, ans = call(a.api, '/ops/assistant/query', {'question': '2026年12月1日抽纸加购多少次？', 'source': 'LIVE'}, ops)
    log(f'assistant_after: http={st} tool={ans.get("data",{}).get("tool")} degraded={ans.get("data",{}).get("degraded")}')
    assert d3.get('originDb') == 'REPLICA'
    open(a.out, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    print('written', a.out)

if __name__ == '__main__':
    main()
