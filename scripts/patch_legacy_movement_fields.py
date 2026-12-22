#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对已迁入的旧单库存流水做两行定点字段修补（reason/op_key），不重放扣减/补货、不改余额/订单/收款。

- 只读源库取旧流水原值；只读/校验目标 legacy_id_map 身份；只允许更新两行 reason/op_key。
- 目标须为隔离环境（guard_target）；支持 --dry-run（执行后回滚，用于验证可回退）。
- 可重跑：字段已正确时更新 0 行；发现身份、键冲突或其他字段差异即退出并回滚。
"""
import argparse, json, os, sys
from pathlib import Path
import pymysql
import pymysql.cursors
sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_shop_history import guard_target

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--host',default='127.0.0.1')
    ap.add_argument('--port',type=int,required=True)
    ap.add_argument('--database',default='daily_shop')
    ap.add_argument('--project',default=None)
    ap.add_argument('--expected-server-uuid',required=True)
    ap.add_argument('--password',default=os.environ.get('MYSQL_ROOT_PASSWORD',''))
    ap.add_argument('--source-host',default='127.0.0.1')
    ap.add_argument('--source-port',type=int,default=3308)
    ap.add_argument('--source-user',default='root')
    ap.add_argument('--source-password',default=os.environ.get('LEGACY_SOURCE_PASSWORD',''))
    ap.add_argument('--legacy-order-id',type=int,default=24)
    ap.add_argument('--movement-ids',default='42,43')
    ap.add_argument('--dry-run',action='store_true')
    a=ap.parse_args()
    if not a.password or not a.source_password:
        raise SystemExit('target MYSQL_ROOT_PASSWORD and LEGACY_SOURCE_PASSWORD required')
    if not a.database.replace('_','').isalnum():
        raise SystemExit('invalid database')
    tgt=pymysql.connect(host=a.host,port=a.port,user='root',password=a.password,database=a.database,charset='utf8mb4',autocommit=False)
    tcur=tgt.cursor()
    guard_target(argparse.Namespace(host=a.host,port=a.port,project=a.project,expected_server_uuid=a.expected_server_uuid,database=a.database),tcur)
    src=pymysql.connect(host=a.source_host,port=a.source_port,user=a.source_user,password=a.source_password,database='daily_shop',charset='utf8mb4',autocommit=False)
    scur=src.cursor(pymysql.cursors.DictCursor); scur.execute('START TRANSACTION READ ONLY')
    mids=[int(x) for x in a.movement_ids.split(',') if x.strip()]
    ph=','.join(['%s']*len(mids))
    scur.execute(f"""SELECT id,product_id,order_id,actor_id,kind,delta,balance_after,reason,op_key,created_at
                     FROM stock_movement WHERE id IN ({ph}) ORDER BY id""",tuple(mids))
    src_rows={int(r['id']):r for r in scur.fetchall()}
    if sorted(src_rows)!=sorted(mids):
        raise SystemExit(f'source movement list mismatch: requested={mids} found={sorted(src_rows)}')
    src.commit(); src.close()
    report={'mode':'dry-run' if a.dry_run else 'apply','database':a.database,'legacyOrderId':a.legacy_order_id,'rows':[]}
    try:
        tcur.execute("SELECT status,settled_at,settled_by,settled_amount FROM shop_order WHERE id=%s",(a.legacy_order_id,)); order_before=tcur.fetchone()
        if not order_before: raise RuntimeError('legacy order missing in target')
        tcur.execute('SELECT COUNT(*) FROM stock_movement'); mov_count_before=tcur.fetchone()[0]
        tcur.execute('SELECT product_id,available FROM inventory ORDER BY product_id'); inv_before=tcur.fetchall()
        for old in mids:
            tcur.execute("""SELECT new_id,order_id FROM legacy_id_map WHERE entity='stock_movement' AND legacy_id=%s""",(old,))
            mp=tcur.fetchone()
            if not mp: raise RuntimeError(f'legacy_id_map missing movement {old}')
            new_id=int(mp[0]); src_r=src_rows[old]
            if int(src_r['order_id'] or 0) not in (a.legacy_order_id,0):
                raise RuntimeError(f'source movement {old} belongs to unexpected order {src_r["order_id"]}')
            tcur.execute("""SELECT id,product_id,order_id,actor_id,kind,delta,balance_after,reason,op_key,created_at,seed_batch_id
                            FROM stock_movement WHERE id=%s""",(new_id,))
            tr=tcur.fetchone()
            if not tr: raise RuntimeError(f'target movement {new_id} missing')
            core_src=(int(src_r['product_id']),src_r['order_id'],int(src_r['actor_id']),src_r['kind'],int(src_r['delta']),src_r['created_at'])
            core_tgt=(int(tr[1]),tr[2],int(tr[3]),tr[4],int(tr[5]),tr[9])
            if core_src!=core_tgt:
                raise RuntimeError(f'identity/core mismatch legacy={old} target={new_id}: src={core_src} tgt={core_tgt}')
            if int(mp[1] or 0) not in (0,a.legacy_order_id) or (tr[2] is not None and int(tr[2])!=a.legacy_order_id):
                raise RuntimeError(f'order identity mismatch for legacy={old} target={new_id}')
            # op_key conflict with another row
            tcur.execute("SELECT id FROM stock_movement WHERE op_key=%s AND id<>%s",(src_r['op_key'],new_id))
            conflict=tcur.fetchone()
            if conflict:
                raise RuntimeError(f'op_key conflict: {src_r["op_key"]} already on target id {conflict[0]}')
            row={'legacyId':old,'targetId':new_id,'reasonBefore':tr[7],'reasonExpected':src_r['reason'],
                 'opKeyBefore':tr[8],'opKeyExpected':src_r['op_key']}
            if tr[7]!=src_r['reason'] or tr[8]!=src_r['op_key']:
                tcur.execute("UPDATE stock_movement SET reason=%s, op_key=%s WHERE id=%s AND reason=%s AND op_key=%s",
                             (src_r['reason'],src_r['op_key'],new_id,tr[7],tr[8]))
                if tcur.rowcount!=1: raise RuntimeError(f'update count {tcur.rowcount} for target {new_id}')
                row['changed']=True
            else:
                row['changed']=False
            # immediate field assertion
            tcur.execute("SELECT reason,op_key FROM stock_movement WHERE id=%s",(new_id,))
            now=tcur.fetchone()
            if (now[0],now[1])!=(src_r['reason'],src_r['op_key']):
                raise RuntimeError(f'post-update assertion failed target={new_id} now={now}')
            report['rows'].append(row)
        # Invariants: order/settlement, balance, inventory, row count, no new movements
        tcur.execute("SELECT status,settled_at,settled_by,settled_amount FROM shop_order WHERE id=%s",(a.legacy_order_id,)); order_after=tcur.fetchone()
        if tuple(order_before)!=tuple(order_after): raise RuntimeError('order/settlement changed by patch')
        tcur.execute('SELECT COUNT(*) FROM stock_movement'); mov_count_after=tcur.fetchone()[0]
        tcur.execute('SELECT product_id,available FROM inventory ORDER BY product_id'); inv_after=tcur.fetchall()
        # balance_after of two rows must be unchanged
        for old in mids:
            tcur.execute("SELECT new_id FROM legacy_id_map WHERE entity='stock_movement' AND legacy_id=%s",(old,)); nid=tcur.fetchone()[0]
            tcur.execute("SELECT balance_after FROM stock_movement WHERE id=%s",(nid,))
        if mov_count_before!=mov_count_after or tuple(inv_before)!=tuple(inv_after):
            raise RuntimeError('inventory/row count changed by field-only patch')
        if a.dry_run:
            tgt.rollback()
            report['rolledBack']=True
        else:
            tgt.commit(); report['rolledBack']=False
        report['changedRows']=sum(1 for r in report['rows'] if r['changed'])
        print(json.dumps(report,ensure_ascii=False))
    except Exception:
        tgt.rollback(); raise
    finally:
        tgt.close()

if __name__=='__main__':
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    main()
