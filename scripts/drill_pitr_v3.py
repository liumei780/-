#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性隔离环境 binlog PITR 演练（加固版）。

先做全部前置校验（专用项目/Compose/容器标签/端口/API 实例/UUID/恢复卷必须为全新/
AIO 异步读写余量/工具镜像与 mysqlbinlog/恢复实例健康且可查询），任何失败立即写日志退出，
且在写标记数据前失败时保证 0 写入。成功后才执行：
全备 -> 写 3 条标记行为 -> 仅删 2 条 -> 独立恢复库还原 0 -> 重放到删除前恢复 3；
断言全部事件键、主库仍为 1。绝不指向已保留样本/日常库。
"""
import argparse, json, os, re, subprocess, sys, time, urllib.request, uuid
from pathlib import Path
import pymysql
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from generate_shop_history import guard_target

PROTECTED = {'daily-shop','daily-shop-demo','daily-shop-lab','daily-shop-v2full','daily-shop-v2final',
             'daily-shop-v3final','daily-shop-v3sample','daily-shop-v4final','daily-shop-v4smoke2',
             'daily-shop-v4smoke','daily-shop-v4con','daily-shop-v4drill'}

def docker(args, **kw):
    return subprocess.run(['docker', *args], capture_output=True, text=True, **kw)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--api', required=True)
    ap.add_argument('--port', type=int, required=True)
    ap.add_argument('--project', required=True)
    ap.add_argument('--expected-server-uuid', required=True)
    ap.add_argument('--env-file', required=True)
    ap.add_argument('--password', default=os.environ.get('MYSQL_ROOT_PASSWORD',''))
    ap.add_argument('--out-dir', default=str(ROOT/'evidence'/'pitr-v3'))
    ap.add_argument('--health-timeout', type=int, default=120)
    a=ap.parse_args()
    out=Path(a.out_dir).resolve(); out.mkdir(parents=True, exist_ok=True)
    logpath=out/'pitr-drill.log'; lines=[]
    def log(s):
        print(s); lines.append(str(s)); logpath.write_text('\n'.join(lines)+'\n', encoding='utf-8')
    stage='init'; writes=0
    try:
        envp=Path(a.env_file)
        if not envp.exists(): raise RuntimeError(f'env file missing: {envp}')
        envtxt=envp.read_text(encoding='utf-8')
        envkv={}
        for line in envtxt.splitlines():
            if '=' in line and not line.strip().startswith('#'):
                k,v=line.split('=',1); envkv[k.strip()]=v.strip()
        project=a.project
        if project in PROTECTED or not re.search(r'(drill|pitr)',project) or not project.startswith('daily-shop-'):
            raise RuntimeError(f'refused: dedicated disposable drill project required, got {project}')
        if envkv.get('COMPOSE_PROJECT_NAME')!=project or envkv.get('DAILY_SHOP_ENV')!='isolated':
            raise RuntimeError('refused: env file project/DAILY_SHOP_ENV mismatch')
        if int(envkv.get('MYSQL_PRIMARY_PORT','0'))!=a.port:
            raise RuntimeError('refused: env file primary port mismatch')
        prim=f'{project}-mysql-primary'; rec=f'{project}-mysql-recovery'
        log('== hardened PITR drill ==')
        log(f'project={project} primary={prim} recovery={rec} api={a.api} port={a.port} mode={envkv.get("DAILY_SHOP_ENV")}')
        # identity of API, primary container/label/port, server uuid
        base=a.api.rsplit('/api/v1',1)[0]
        try:
            h=json.load(urllib.request.urlopen(base+'/api/v1/health', timeout=10)).get('data',{})
        except Exception as ex:
            raise RuntimeError(f'API health failed: {ex}')
        if h.get('instanceId')!=project: raise RuntimeError(f'API instanceId mismatch {h.get("instanceId")} != {project}')
        def inspect(fmt,name):
            r=docker(['inspect','-f',fmt,name])
            if r.returncode: raise RuntimeError(f'container inspect failed {name}: {r.stderr.strip()}')
            return r.stdout.strip()
        label=inspect('{{index .Config.Labels "com.docker.compose.project"}}',prim)
        port=inspect('{{(index (index .NetworkSettings.Ports "3306/tcp") 0).HostPort}}',prim)
        if label!=project or int(port)!=a.port: raise RuntimeError(f'primary identity/port mismatch label={label} port={port}')
        # recovery volume must not already exist (fresh dedicated drive/volume)
        vol=inspect('{{range .Mounts}}{{if eq .Destination "/var/lib/mysql"}}{{.Name}}{{end}}{{end}}',rec) if docker(['inspect',rec]).returncode==0 else ''
        rv=docker(['volume','inspect',f'{project}_mysql-recovery-data'])
        if rv.returncode==0: raise RuntimeError('refused: recovery volume already exists; use a new project/new volume')
        # AIO async IO headroom (kernel shared by containers)
        r=docker(['exec',prim,'sh','-c','cat /proc/sys/fs/aio-nr /proc/sys/fs/aio-max-nr'])
        if r.returncode: raise RuntimeError('cannot read aio resources: '+r.stderr.strip())
        nr,mx=[int(x) for x in r.stdout.split()[:2]]
        log(f'aio_nr={nr} aio_max_nr={mx} headroom={mx-nr}')
        if mx-nr < 256: raise RuntimeError(f'insufficient AIO async IO headroom: {mx-nr} < 256; refusing before any write')
        # mysqlbinlog tool image available before any write
        if docker(['image','inspect','daily-shop-binlog:1.0']).returncode!=0:
            raise RuntimeError('required tool image daily-shop-binlog:1.0 missing; prebuild ops/recovery/Dockerfile.binlog')
        ti=docker(['run','--rm','daily-shop-binlog:1.0','mysqlbinlog','--version'])
        if ti.returncode: raise RuntimeError('mysqlbinlog unavailable: '+ti.stderr.strip())
        log('tool='+ti.stdout.strip().splitlines()[0])
        # start isolated recovery instance, fail fast on restart/exit or timeout; still before any marker writes
        stage='recovery-start'
        up=docker(['compose','--env-file',str(envp),'--profile','recovery','up','-d','mysql-recovery'], cwd=ROOT)
        if up.returncode: raise RuntimeError('recovery start failed: '+up.stderr.strip()[:500])
        deadline=time.time()+a.health_timeout
        healthy=False
        while time.time()<deadline:
            st=inspect('{{.State.Status}}',rec); health=inspect('{{if .State.Health}}{{.State.Health.Status}}{{end}}',rec)
            if st in ('restarting','exited','dead'):
                lg=docker(['logs','--tail','20',rec]).stdout
                raise RuntimeError(f'recovery container {st}; logs={lg[-500:]}')
            if health=='healthy':
                healthy=True; break
            time.sleep(1)
        if not healthy:
            lg=docker(['logs','--tail','30',rec]).stdout
            raise RuntimeError(f'recovery health timeout after {a.health_timeout}s; logs={lg[-800:]}')
        q=docker(['exec','-i',rec,'mysql','-uroot',f'-p{a.password}','-N','-e','SELECT 1'])
        if q.returncode or q.stdout.strip()!='1': raise RuntimeError('recovery query check failed: '+q.stderr.strip())
        log(f'preflight ok; recovery healthy; writes={writes}')
        # DB target guard
        stage='db-guard'
        conn=pymysql.connect(host='127.0.0.1',port=a.port,user='root',password=a.password,database='daily_shop',charset='utf8mb4',autocommit=True)
        cur=conn.cursor()
        guard_target(argparse.Namespace(host='127.0.0.1',port=a.port,project=project,expected_server_uuid=a.expected_server_uuid,database='daily_shop'),cur)
        def psql(sql):
            r=docker(['exec','-i',prim,'mysql','-uroot',f'-p{a.password}','-N','-e',sql])
            if r.returncode: raise RuntimeError(r.stderr.strip())
            return [l for l in r.stdout.splitlines() if l.strip()]
        def rsql(sql):
            r=docker(['exec','-i',rec,'mysql','-uroot',f'-p{a.password}','-N','-e',sql])
            if r.returncode: raise RuntimeError(r.stderr.strip())
            return [l for l in r.stdout.splitlines() if l.strip()]
        def api(path,obj=None,token=None):
            data=json.dumps(obj).encode() if obj is not None else None
            req=urllib.request.Request(a.api+path,data=data,headers={'Content-Type':'application/json',**({'Authorization':'Bearer '+token} if token else {})})
            with urllib.request.urlopen(req,timeout=30) as r: return json.load(r)
        buyer=api('/auth/login',{'loginName':'buyer_a','password':'Passw0rd!'})['data']['token']
        prefix='pitr-'+uuid.uuid4().hex[:10]
        like=f"SELECT COUNT(*) FROM daily_shop.behavior_event WHERE event_key LIKE 'PV:1:1:{prefix}-%'"
        # 1 backup with source coordinates (read only)
        stage='backup'
        backup=out/f'full-backup-{prefix}.sql'
        with open(backup,'wb') as f:
            r=subprocess.run(['docker','exec','-i',prim,'mysqldump','-uroot',f'-p{a.password}','--single-transaction','--source-data=2','--set-gtid-purged=OFF','--databases','daily_shop'],stdout=f,stderr=subprocess.DEVNULL)
        if r.returncode: raise RuntimeError('mysqldump failed')
        header=''
        for line in backup.read_text(encoding='utf-8',errors='replace').splitlines()[:250]:
            if 'SOURCE_LOG_FILE' in line or 'MASTER_LOG_FILE' in line: header=line; break
        if not header: raise RuntimeError('binlog coordinates missing in backup header')
        bfile=re.search(r"(?:SOURCE|MASTER)_LOG_FILE='([^']+)'",header).group(1)
        bpos=re.search(r"(?:SOURCE|MASTER)_LOG_POS=(\d+)",header).group(1)
        n0=int(psql(like)[0])
        if n0!=0: raise RuntimeError(f'marker baseline not zero: {n0}')
        log(f'backup ok size={backup.stat().st_size} coords={bfile}:{bpos} marker_N={n0}')
        # 2 write 3 marked behavior events
        stage='markers-write'
        keys=[]
        for i in range(3):
            vid=f'{prefix}-{i}'; api('/products/1/views',{'viewId':vid},buyer); keys.append(f'PV:1:1:{vid}'); writes+=1
        n3=int(psql(like)[0]); log(f'after 3 API writes: marker_N+3={n3} keys={keys}')
        if n3!=3: raise RuntimeError(f'expected 3 markers, got {n3}')
        status=psql('SHOW BINARY LOG STATUS')[0].split(); stop_file,stop_pos=status[0],status[1]
        psql('FLUSH BINARY LOGS')
        log(f'delete boundary={stop_file}:{stop_pos}')
        # 3 delete only two marked rows
        stage='markers-delete'
        psql("DELETE FROM daily_shop.behavior_event WHERE source='LIVE' AND event_key IN ('%s','%s')" % (keys[0],keys[1]))
        remain=psql(f"SELECT event_key FROM daily_shop.behavior_event WHERE event_key LIKE 'PV:1:1:{prefix}-%' ORDER BY event_key")
        log(f'after deleting exactly 2 markers: N+1={len(remain)} remaining={remain}')
        if len(remain)!=1 or remain!=[keys[2]]: raise RuntimeError(f'marker delete invariant failed: {remain}')
        # 4 restore backup into isolated recovery instance
        stage='restore'
        rsql('CREATE DATABASE IF NOT EXISTS daily_shop')
        with open(backup,'rb') as f:
            r=subprocess.run(['docker','exec','-i',rec,'mysql','-uroot',f'-p{a.password}'],stdin=f,capture_output=True)
        if r.returncode: raise RuntimeError(r.stderr.decode(errors='replace')[:500])
        restored=int(rsql(like)[0]); log(f'isolated restore marker_N={restored}')
        if restored!=0: raise RuntimeError('restore baseline marker count not zero')
        # 5 replay binlog interval to before deletion
        stage='replay'
        available=[l.split()[0] for l in psql('SHOW BINARY LOGS')]
        if bfile not in available or stop_file not in available: raise RuntimeError('binlog files missing')
        files=available[available.index(bfile):available.index(stop_file)+1]
        log('replay files='+str(files))
        copied=[]
        for name in files:
            dst=out/name
            r=docker(['cp',f'{prim}:/var/lib/mysql/{name}',str(dst)])
            if r.returncode: raise RuntimeError(r.stderr.strip())
            copied.append(dst)
        env=dict(os.environ); env['MSYS_NO_PATHCONV']='1'
        mount=f'{out.as_posix()}:/recovery:ro'
        r=subprocess.run(['docker','run','--rm','-v',mount,'daily-shop-binlog:1.0','mysqlbinlog','--no-defaults',f'--start-position={bpos}',f'--stop-position={stop_pos}','--skip-gtids',*[f'/recovery/{p.name}' for p in copied]],capture_output=True,env=env)
        if r.returncode: raise RuntimeError('mysqlbinlog failed: '+r.stderr.decode(errors='replace')[:500])
        (out/f'replay-{prefix}.sql').write_bytes(r.stdout)
        r=subprocess.run(['docker','exec','-i',rec,'mysql','-uroot',f'-p{a.password}'],input=r.stdout,capture_output=True)
        if r.returncode: raise RuntimeError(r.stderr.decode(errors='replace')[:500])
        got=rsql(f"SELECT event_key FROM daily_shop.behavior_event WHERE event_key LIKE 'PV:1:1:{prefix}-%' ORDER BY event_key")
        prim_now=int(psql(like)[0])
        log(f'after replay: recovery_N+3={len(got)} keys_match={sorted(got)==sorted(keys)} keys={got}')
        log(f'primary still N+1={prim_now} (recovery did not mutate primary)')
        if sorted(got)!=sorted(keys) or len(got)!=3 or prim_now!=1:
            raise RuntimeError('PITR verification failed')
        # 6 verify non-marker primary/recovery baseline untouched? full counts comparison minus marker set
        p_total=int(psql('SELECT COUNT(*) FROM daily_shop.behavior_event')[0]); r_total=int(rsql('SELECT COUNT(*) FROM daily_shop.behavior_event')[0])
        log(f'totals: primary_behavior={p_total} (includes remaining marker), recovery_behavior={r_total} (pre-delete snapshot)')
        log('writes_to_primary_in_this_run=3 (plus 2 marker deletes); preflight_failure_writes=0')
        log('PASS: PITR marker drill 0 -> 3 -> 1 -> restore 0 -> replay 3; primary remains 1')
        conn.close()
    except Exception as ex:
        log(f'FAIL stage={stage} writes_so_far={writes}: {ex}')
        log(f'ZERO_WRITES_ASSERTION={writes==0}')
        sys.exit(1)

if __name__=='__main__':
    main()
