#!/usr/bin/env bash
# 复制延迟演练：暂停从库 SQL 线程 → 主库写入 → 观察从库未应用 → 恢复线程并核对追平
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/lab_guard.sh
require_lab_shell "lag_drill.sh"

ROOT_PW="${MYSQL_ROOT_PASSWORD:-CHANGE_ME_BEFORE_USE}"
PREFIX="daily-shop-lab"
PRIMARY="${PREFIX}-mysql-primary"
REPLICA="${PREFIX}-mysql-replica"
OUT="${EVIDENCE_DIR:-evidence}/replica/lag_drill.txt"
mkdir -p "$(dirname "$OUT")"
: > "$OUT"
log() { printf '%s\n' "$*" | tee -a "$OUT"; }
pq() { docker exec -i "$PRIMARY" mysql -uroot -p"$ROOT_PW" -N -e "$1" 2>/dev/null; }
rq() { docker exec -i "$REPLICA" mysql -uroot -p"$ROOT_PW" -N -e "$1" 2>/dev/null; }
rstatus() { docker exec -i "$REPLICA" mysql -uroot -p"$ROOT_PW" -e "SHOW REPLICA STATUS\G" 2>/dev/null; }
rstatus | grep -Eq 'Replica_SQL_Running:[[:space:]]+Yes' || { echo "SQL thread already stopped" >&2; exit 2; }

log "== Replication lag drill $(date -u +%Y-%m-%dT%H:%M:%SZ) =="

log "[1/5] stop replica SQL thread"
rq "STOP REPLICA SQL_THREAD"
trap 'rq "START REPLICA SQL_THREAD"' EXIT
rstatus | grep -E "Replica_IO_Running|Replica_SQL_Running|Seconds_Behind_Source|Retrieved_Gtid_Set|Executed_Gtid_Set" | tee -a "$OUT" || true

log "[2/5] write marker on primary while apply thread paused"
pq "USE daily_shop; CREATE TABLE IF NOT EXISTS replication_probe (
      id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
      note VARCHAR(64) NOT NULL,
      created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3)
    ) ENGINE=InnoDB;
    INSERT INTO replication_probe(note) VALUES ('lag-drill-1'),('lag-drill-2');"
PRIMARY_COUNT=$(pq "SELECT COUNT(*) FROM daily_shop.replication_probe")
REPLICA_COUNT=$(rq "SELECT COUNT(*) FROM daily_shop.replication_probe" || echo "table-missing")
log "primary replication_probe count = $PRIMARY_COUNT"
log "replica replication_probe count = $REPLICA_COUNT (expected 0 or table-missing)"

log "[3/5] wait 5 seconds, re-check replica status (apply stopped, IO still running)"
sleep 5
rstatus | grep -E "Replica_IO_Running|Replica_SQL_Running|Seconds_Behind_Source|Retrieved_Gtid_Set|Executed_Gtid_Set|Last_SQL_Error" | tee -a "$OUT" || true
REPLICA_COUNT2=$(rq "SELECT COUNT(*) FROM daily_shop.replication_probe" || echo "table-missing")
log "replica count before resume = $REPLICA_COUNT2"

log "[4/5] resume SQL thread and wait for catch-up"
rq "START REPLICA SQL_THREAD"
trap - EXIT
for _ in $(seq 1 30); do
  REPLICA_COUNT3=$(rq "SELECT COUNT(*) FROM daily_shop.replication_probe" 2>/dev/null || echo 0)
  [ "$REPLICA_COUNT3" = "$PRIMARY_COUNT" ] && break
  sleep 1
done
log "replica count after resume = ${REPLICA_COUNT3:-unknown}"

log "[5/5] final replica status"
rstatus | grep -E "Replica_IO_Running|Replica_SQL_Running|Seconds_Behind_Source|Retrieved_Gtid_Set|Executed_Gtid_Set|Last_SQL_Error" | tee -a "$OUT" || true

if [ "${REPLICA_COUNT3:-0}" != "$PRIMARY_COUNT" ]; then
  echo "replica did not catch up" >&2
  exit 2
fi
pq "DROP TABLE IF EXISTS daily_shop.replication_probe"
log "PASS: 暂停/恢复 SQL 线程后从库追平，延迟演练完成"
