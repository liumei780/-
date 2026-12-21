#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性隔离环境 binlog PITR 演练：N -> N+3 -> N+1(误删两条) -> 独立恢复库 N -> 重放 N+3。"""
import argparse, os, re, subprocess, sys, time, urllib.request, uuid, json
from pathlib import Path
import pymysql
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from generate_shop_history import guard_target

def docker(args, **kw):
    return subprocess.run(['docker', *args], capture_output=True, text=True, **kw)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--api', required=True)
    ap.add_argument('--port', type=int, required=True)
    ap.add_argument('--project', required=True)
    ap.add_argument('--expected-server-uuid', required=True)
    ap.add_argument('--password', default=os.environ.get('MYSQL_ROOT_PASSWORD', ''))
    ap.add_argument('--out-dir', default=str(ROOT / 'evidence' / 'v3-pitr'))
    a = ap.parse_args()
    conn = pymysql.connect(host='127.0.0.1', port=a.port, user='root', password=a.password, database='daily_shop', charset='utf8mb4', autocommit=True)
    cur = conn.cursor()
    guard_target(argparse.Namespace(host='127.0.0.1', port=a.port, project=a.project, expected_server_uuid=a.expected_server_uuid), cur)
    prim = f'{a.project}-mysql-primary'; rec = f'{a.project}-mysql-recovery'
    out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    lines = []
    def log(s): print(s); lines.append(str(s))
    def psql(sql):
        r = docker(['exec', '-i', prim, 'mysql', '-uroot', f'-p{a.password}', '-N', '-e', sql])
        if r.returncode: raise RuntimeError(r.stderr)
        return [l for l in r.stdout.splitlines() if l.strip()]
    def rsql(sql):
        r = docker(['exec', '-i', rec, 'mysql', '-uroot', f'-p{a.password}', '-N', '-e', sql])
        if r.returncode: raise RuntimeError(r.stderr)
        return [l for l in r.stdout.splitlines() if l.strip()]
    def api(path, obj=None, token=None):
        data = json.dumps(obj).encode() if obj is not None else None
        req = urllib.request.Request(a.api + path, data=data, headers={'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + token} if token else {})})
        with urllib.request.urlopen(req, timeout=20) as r: return json.load(r)
    # start isolated recovery container for this disposable project
    up = docker(['compose', '--env-file', '.env.v3drill2', '--profile', 'recovery', 'up', '-d', 'mysql-recovery'], cwd=ROOT)
    if up.returncode: raise RuntimeError(up.stderr)
    for _ in range(60):
        h = docker(['inspect', '-f', '{{.State.Health.Status}}', rec]).stdout.strip()
        if h == 'healthy': break
        time.sleep(2)
    log(f'== PITR on disposable {a.project} ==')
    buyer = api('/auth/login', {'loginName': 'buyer_a', 'password': 'Passw0rd!'})['data']['token']
    prefix = 'pitr-' + uuid.uuid4().hex[:10]
    def marked_count(): return int(rsql if False else psql("SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key LIKE 'PV:1:1:%s-%%'" % prefix)[0])
    # full backup with source position
    backup = out / 'full-backup.sql'
    with open(backup, 'wb') as f:
        r = subprocess.run(['docker', 'exec', '-i', prim, 'mysqldump', '-uroot', f'-p{a.password}', '--single-transaction', '--source-data=2', '--set-gtid-purged=OFF', '--databases', 'daily_shop'], stdout=f, stderr=subprocess.DEVNULL)
    if r.returncode: raise RuntimeError('dump failed')
    log(f'backup bytes={backup.stat().st_size}')
    header = ''
    for line in backup.read_text(encoding='utf-8', errors='replace').splitlines()[:200]:
        if 'SOURCE_LOG_FILE' in line or 'MASTER_LOG_FILE' in line: header = line; break
    bfile = re.search(r"(?:SOURCE|MASTER)_LOG_FILE='([^']+)'", header).group(1)
    bpos = re.search(r"(?:SOURCE|MASTER)_LOG_POS=(\d+)", header).group(1)
    n0 = marked_count(); log(f'N(before) marked={n0} backup_pos={bfile}:{bpos}')
    keys = []
    for i in range(3):
        vid = f'{prefix}-{i}'
        api('/products/1/views', {'viewId': vid}, buyer)
        keys.append(f'PV:1:1:{vid}')
    n3 = psql("SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key LIKE 'PV:1:1:%s-%%'" % prefix)[0]
    log(f'N+3 marked={n3} keys={keys}')
    status = psql('SHOW BINARY LOG STATUS')[0].split()
    stop_file, stop_pos = status[0], status[1]
    psql('FLUSH BINARY LOGS')  # seal stop_file
    log(f'stop boundary={stop_file}:{stop_pos}')
    psql("DELETE FROM daily_shop.behavior_event WHERE source='LIVE' AND event_key IN ('%s','%s')" % (keys[0], keys[1]))
    n1 = psql("SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key LIKE 'PV:1:1:%s-%%'" % prefix)[0]
    remain = psql("SELECT event_key FROM daily_shop.behavior_event WHERE event_key LIKE 'PV:1:1:%s-%%'" % prefix)
    log(f'after deleting exactly 2 marked rows: N+1={n1} remaining={remain}')
    assert (n0, int(n3), int(n1)) == (0, 3, 1) and remain == [keys[2]]
    # restore backup into isolated recovery container
    docker(['exec', '-i', rec, 'mysql', '-uroot', f'-p{a.password}', '-e', 'CREATE DATABASE IF NOT EXISTS daily_shop'])
    with open(backup, 'rb') as f:
        r = subprocess.run(['docker', 'exec', '-i', rec, 'mysql', '-uroot', f'-p{a.password}'], stdin=f, capture_output=True)
    if r.returncode: raise RuntimeError(r.stderr.decode(errors='replace'))
    restored = rsql("SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key LIKE 'PV:1:1:%s-%%'" % prefix)[0]
    log(f'isolated restore: marked N={restored}')
    assert restored == '0'
    # collect binlog interval from backup file to stop file
    available = [l.split()[0] for l in psql('SHOW BINARY LOGS')]
    files = available[available.index(bfile):available.index(stop_file) + 1]
    log(f'binlog interval={files}')
    copied = []
    for name in files:
        dst = out / name
        r = docker(['cp', f'{prim}:/var/lib/mysql/{name}', str(dst)])
        if r.returncode: raise RuntimeError(r.stderr)
        copied.append(dst)
    # mysqlbinlog tool image mounted read-only; path via MSYS_NO_PATHCONV in env
    env = dict(os.environ); env['MSYS_NO_PATHCONV'] = '1'
    mount = f'{out.as_posix()}:/recovery:ro'
    replay_paths = [f'/recovery/{p.name}' for p in copied]
    r = subprocess.run(['docker', 'run', '--rm', '-v', mount, 'daily-shop-binlog:1.0', 'mysqlbinlog', '--no-defaults', f'--start-position={bpos}', f'--stop-position={stop_pos}', '--skip-gtids', *replay_paths], capture_output=True, env=env)
    if r.returncode: raise RuntimeError(r.stderr.decode(errors='replace'))
    replay = out / 'replay.sql'; replay.write_bytes(r.stdout)
    log(f'replay bytes={len(r.stdout)}')
    r = subprocess.run(['docker', 'exec', '-i', rec, 'mysql', '-uroot', f'-p{a.password}'], input=r.stdout, capture_output=True)
    if r.returncode: raise RuntimeError(r.stderr.decode(errors='replace'))
    got = rsql("SELECT event_key FROM daily_shop.behavior_event WHERE event_key LIKE 'PV:1:1:%s-%%' ORDER BY event_key" % prefix)
    log(f'after replay: N+3={len(got)} keys_match={sorted(got)==sorted(keys)} keys={got}')
    # verify deleted events are back and primary is still N+1 (recovery did not mutate primary)
    prim_now = psql("SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key LIKE 'PV:1:1:%s-%%'" % prefix)[0]
    log(f'primary after recovery drill unchanged N+1={prim_now}')
    assert sorted(got) == sorted(keys) and len(got) == 3 and prim_now == '1'
    out_txt = ROOT / 'docs/evidence-v3/pitr-drill.txt'
    out_txt.parent.mkdir(parents=True, exist_ok=True)
    out_txt.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('written', out_txt)

if __name__ == '__main__':
    main()
