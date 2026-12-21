import os,sys,types,io,importlib.util,json
from unittest.mock import patch,MagicMock
from contextlib import redirect_stderr
from pathlib import Path
project=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location("g",project/"scripts/lab_guard.py")
g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
lab="daily-shop-lab"
base=dict(DAILY_SHOP_ENV="lab",COMPOSE_PROJECT_NAME=lab,INSTANCE_PREFIX=lab,INSTANCE_ID=lab,MYSQL_PRIMARY_PORT="4308",MYSQL_REPLICA_PORT="4309",REDIS_PORT="4379",SERVER_PORT="48080")
# All Docker, HTTP and MySQL I/O used by lab_guard.py in the reviewed version is simulated.
failures=[]
for case,over in [('normal',{}),('flag only',{}),('daily port',dict(MYSQL_PRIMARY_PORT='3308')),('wrong UUID',{}),('wrong label',{}),('wrong API id',{}),('unexpected DB_HOST',dict(DB_HOST="other.invalid")),('unknown Redis port',dict(REDIS_PORT="6301")),('unknown replica port',dict(MYSQL_REPLICA_PORT="4300")),('recovery uses daily port',dict(MYSQL_RECOVERY_PORT="3310"))]:
    conn=MagicMock();conn.cursor.return_value.__enter__.return_value.fetchone.return_value=('abc',)
    def connect(**kwargs):
        assert kwargs['host']=="127.0.0.1"
        return conn
    fakedb=types.SimpleNamespace(connect=connect)
    def inspect(*args,**kwargs):
        if args[0]=="inspect":return "daily-shop" if case=='wrong label' else lab
        assert args[-1]=='SELECT @@server_uuid'
        return "bad" if case=='wrong UUID' else 'abc'
    with patch.dict(os.environ,dict(DAILY_SHOP_ENV="lab") if case=="flag only" else {**base,**over},clear=True),patch.dict(sys.modules,{'pymysql':fakedb}),patch.object(g,'_docker',inspect),patch.object(g.urllib.request,'urlopen',return_value=io.BytesIO(json.dumps(dict(data=dict(instanceId="not-lab" if case=="wrong API id" else lab))).encode())),redirect_stderr(io.StringIO()):
        try:
            g.require_lab('mock-only')
            print(case,'ACCEPT')
            if case!='normal': failures.append(case)
        except SystemExit as e:
            print(case,'REFUSE',e.code)
            if case=='normal' or e.code!=2: failures.append(case)
if failures: raise SystemExit('Unexpected decisions: '+', '.join(failures))
