#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性专用隔离环境的主从暂停/回主/恢复/追平演练（加固版）。"""
import argparse, json, os, subprocess, sys, time, urllib.request
from urllib.parse import urlparse
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from generate_shop_history import guard_target
import pymysql

PROTECTED = {'daily-shop','daily-shop-demo','daily-shop-lab','daily-shop-v2full','daily-shop-v2final',
             'daily-shop-v3final','daily-shop-v3sample','daily-shop-v4final','daily-shop-v4smoke2',
             'daily-shop-v4smoke','daily-shop-v4con'}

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
    lines = []
    def log(s): print(s); lines.append(str(s))
    path = Path(a.out); path.parent.mkdir(parents=True, exist_ok=True)
    def save(): path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    if a.project in PROTECTED or 'drill' not in a.project or not a.project.startswith('daily-shop-'):
        raise SystemExit(f'refused: dedicated disposable drill project required, got {a.project}')
    conn = pymysql.connect(host='127.0.0.1', port=a.port, user='root', password=a.password, database='daily_shop', charset='utf8mb4', autocommit=True)
    cur = conn.cursor()
    guard_target(argparse.Namespace(host='127.0.0.1', port=a.port, project=a.project, expected_server_uuid=a.expected_server_uuid, database='daily_shop'), cur)
    def docker(args): return subprocess.run(['docker', *args], capture_output=True, text=True)
    def replica_sql(sql):
        r = docker(['exec', a.replica_container, 'mysql', '-uroot', f'-p{a.password}', '-N', '-e', sql])
        if r.returncode: raise RuntimeError(r.stderr.strip())
        return r.stdout.strip()
    def primary_sql(sql):
        r = docker(['exec', f'{a.project}-mysql-primary', 'mysql', '-uroot', f'-p{a.password}', '-N', '-e', sql])
        if r.returncode: raise RuntimeError(r.stderr.strip())
        return r.stdout.strip()
    def replica_status():
        r = docker(['exec', a.replica_container, 'mysql', '-uroot', f'-p{a.password}', '-e', 'SHOW REPLICA STATUS' + chr(92) + 'G'])
        if r.returncode: raise RuntimeError(r.stderr.strip())
        return r.stdout
    def cport(name, cp):
        r = docker(['inspect', '-f', f'{{{{(index (index .NetworkSettings.Ports "{cp}/tcp") 0).HostPort}}}}', name])
        if r.returncode: raise RuntimeError(r.stderr.strip())
        return int(r.stdout.strip())
    def cproj(name):
        r = docker(['inspect', '-f', '{{index .Config.Labels "com.docker.compose.project"}}', name])
        if r.returncode: raise RuntimeError(r.stderr.strip())
        return r.stdout.strip()
    api_port = urlparse(a.api).port
    project = os.environ.get('COMPOSE_PROJECT_NAME', '')
    if project != a.project: raise SystemExit(f'project env mismatch {project} != {a.project}')
    for name, cp, hp in [(f'{project}-backend-1', 8080, api_port), (f'{project}-mysql-primary', 3306, a.port), (a.replica_container, 3306, int(os.environ.get('MYSQL_REPLICA_PORT', '0')))]:
        if cproj(name) != project or cport(name, cp) != hp:
            raise SystemExit(f'identity mismatch {name} project={cproj(name)} port={cport(name,cp)} expected={project}:{hp}')
    if not a.replica_container.startswith(project + '-'):
        raise SystemExit('replica container does not belong to project')
    h = call(a.api, '/health')[1]
    if (h.get('data') or {}).get('instanceId') != project: raise SystemExit(f'API instanceId mismatch: {h}')
    st, body = call(a.api, '/auth/login', {'loginName': 'ops', 'password': 'Passw0rd!'})
    assert st == 200, body; ops = body['data']['token']
    st, body = call(a.api, '/auth/login', {'loginName': 'buyer_a', 'password': 'Passw0rd!'})
    assert st == 200, body; buyer = body['data']['token']
    verify_id = 'repl-drill-' + str(int(time.time()))
    st, body = call(a.api, '/products/1/views', {'viewId': verify_id}, buyer)
    assert st in (200, 201), body
    caught = False
    for _ in range(30):
        if replica_sql(f"SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key='PV:1:1:{verify_id}'") == '1':
            caught = True; break
        time.sleep(1)
    assert caught, 'replica did not receive marker event before drill'
    for _ in range(25):
        st, ov1 = call(a.api, '/ops/overview', token=ops)
        d1 = ov1.get('data', {})
        if d1.get('originDb') == 'REPLICA': break
        time.sleep(1)
    log(f'baseline: http={st} readPath={d1.get("readPath")} originDb={d1.get("originDb")} marker_on_replica=1')
    assert d1.get('originDb') == 'REPLICA', d1
    status0 = replica_status()
    assert 'Replica_SQL_Running: Yes' in status0 and 'Replica_IO_Running: Yes' in status0, status0[:300]
    stopped = False
    try:
        replica_sql('STOP REPLICA SQL_THREAD'); stopped = True
        status_stop = replica_status()
        assert 'Replica_SQL_Running: No' in status_stop, 'STOP assertion failed'
        log('STOP assertion: Replica_SQL_Running=No')
        # second unique marker written AFTER pause: primary must have 1, replica must still have 0
        verify_id2 = 'repl-drill2-' + str(int(time.time()))
        st2, body2 = call(a.api, '/products/1/views', {'viewId': verify_id2}, buyer)
        assert st2 in (200, 201), body2
        key2 = f'PV:1:1:{verify_id2}'
        p1 = primary_sql(f"SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key='{key2}'")
        r0 = replica_sql(f"SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key='{key2}'")
        log(f'second marker during pause: key={key2} primary={p1} replica={r0}')
        assert p1 == '1' and r0 == '0', (p1, r0)
        d2 = {}; lag = None
        for i in range(25):
            time.sleep(2)
            st, ov2 = call(a.api, '/ops/overview', token=ops)
            d2 = ov2.get('data', {})
            if d2.get('readPath') == 'DB_PRIMARY' and d2.get('originDb') == 'PRIMARY':
                lag = i; break
        log(f'during outage: http={st} readPath={d2.get("readPath")} originDb={d2.get("originDb")} replica={d2.get("replica")} waited_cycles={lag}')
        assert d2.get('originDb') == 'PRIMARY' and d2.get('readPath') == 'DB_PRIMARY', d2
        st_a, ans_fault = call(a.api, '/ops/assistant/query', {'question': '2026年12月1日抽纸加购多少次？', 'source': 'LIVE'}, ops)
        df = ans_fault.get('data', {})
        log(f'assistant DURING outage: http={st_a} degraded={df.get("degraded")} tool={df.get("tool")} dataReadPath={(df.get("filters") or {}).get("dataReadPath")}')
        assert st_a == 200 and df.get('degraded') is False and (df.get('filters') or {}).get('dataReadPath') == 'DB_PRIMARY', df
    finally:
        if stopped:
            replica_sql('START REPLICA SQL_THREAD')
            log('finally: START REPLICA SQL_THREAD executed')
    recovered = False
    for _ in range(45):
        sec = replica_status()
        marker = replica_sql(f"SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key='PV:1:1:{verify_id}'")
        marker2 = replica_sql(f"SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key='PV:1:1:{verify_id2}'")
        p2 = primary_sql(f"SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key='PV:1:1:{verify_id2}'")
        if 'Replica_SQL_Running: Yes' in sec and 'Replica_IO_Running: Yes' in sec and 'Seconds_Behind_Source: 0' in sec and marker == '1' and marker2 == '1' and p2 == '1':
            recovered = True; break
        time.sleep(1)
    log(f'RECOVERY assertion: threads_yes={recovered} lag0={recovered} first_marker_replica=1 second_marker_primary={p2} second_marker_replica={marker2}')
    assert recovered, 'replica threads/lag/catch-up not restored within timeout'
    d3 = {}
    for _ in range(25):
        time.sleep(2)
        st, ov3 = call(a.api, '/ops/overview', token=ops)
        d3 = ov3.get('data', {})
        if d3.get('originDb') == 'REPLICA' and d3.get('readPath') == 'DB_REPLICA': break
    log(f'after catch-up: http={st} readPath={d3.get("readPath")} originDb={d3.get("originDb")} cached={d3.get("cached")} replica={d3.get("replica")}')
    st, ans = call(a.api, '/ops/assistant/query', {'question': '2026年12月1日抽纸加购多少次？', 'source': 'LIVE'}, ops)
    af = ans.get('data', {})
    log(f'assistant_after: http={st} tool={af.get("tool")} degraded={af.get("degraded")} dataReadPath={(af.get("filters") or {}).get("dataReadPath")}')
    assert d3.get('originDb') == 'REPLICA' and d3.get('readPath') == 'DB_REPLICA', d3
    assert st == 200 and af.get('degraded') is False and (af.get('filters') or {}).get('dataReadPath') == 'DB_REPLICA', af
    log('PASS: dedicated drill project identity, STOP, fallback, assistant PRIMARY evidence, finally START, catch-up and replica recovery verified')
    save()
    print('written', a.out)

if __name__ == '__main__':
    main()
