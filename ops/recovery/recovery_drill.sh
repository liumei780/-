#!/usr/bin/env bash
# 时间点恢复演练（隔离实例，不触碰主库/从库）
# 1) InnoDB 一致性全备（记录 binlog 文件与位置）
# 2) 备份后写入 3 行演练标记，记录“误删前”快照；误删 2 行
# 3) 在隔离实例恢复全备，用 mysqlbinlog 重放到误删事务之前
# 4) 校验 3 行均在、TIANCHI 基线行数一致
# 用法：bash ops/recovery/recovery_drill.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
source scripts/lab_guard.sh
require_lab_shell "recovery_drill.sh"

ROOT_PW="${MYSQL_ROOT_PASSWORD:-CHANGE_ME_BEFORE_USE}"
PREFIX="daily-shop-lab"
PRIMARY="${PREFIX}-mysql-primary"
RECOVERY="${PREFIX}-mysql-recovery"
PROJECT="daily-shop-lab"
OUT="${EVIDENCE_DIR:-evidence}/recovery"
BACKUP="$OUT/full-backup.sql"
LOG="$OUT/recovery_drill.txt"
mkdir -p "$OUT"
: > "$LOG"

log() { printf '%s\n' "$*" | tee -a "$LOG"; }
show() { docker exec -i "$RECOVERY" mysql -uroot -p"$ROOT_PW" -N -e "$1" 2>/dev/null; }

wait_healthy() {
  local name="$1"
  for _ in $(seq 1 90); do
    local status
    status=$(docker inspect -f '{{.State.Health.Status}}' "$name" 2>/dev/null || echo missing)
    [ "$status" = "healthy" ] && return 0
    sleep 2
  done
  echo "container $name not healthy" >&2
  return 1
}

log "== Recovery drill $(date -u +%Y-%m-%dT%H:%M:%SZ) =="
if ! docker image inspect daily-shop-binlog:1.0 >/dev/null 2>&1; then
  log "building mysqlbinlog tool image (official mysql images do not ship it)"
  docker build -f ops/recovery/Dockerfile.binlog -t daily-shop-binlog:1.0 ops/recovery >/dev/null
fi
docker compose -p "$PROJECT" --profile recovery up -d mysql-recovery >/dev/null 2>&1
# 清除上一轮演练标记，确保全备中不包含 recovery_probe
docker exec -i "$PRIMARY" mysql -uroot -p"$ROOT_PW" -e "DROP TABLE IF EXISTS daily_shop.recovery_probe" 2>/dev/null
wait_healthy "$RECOVERY"
python -I -B scripts/lab_guard.py recovery --recovery
wait_healthy "$PRIMARY"

log "[1/6] full backup (single transaction, source-data=2)"
docker exec -i "$PRIMARY" mysqldump -uroot -p"$ROOT_PW" \
  --single-transaction --source-data=2 --set-gtid-purged=OFF \
  --databases daily_shop 2>/dev/null > "$BACKUP"
log "backup size: $(du -h "$BACKUP" | cut -f1)"

HEADER=$(grep -m1 -E "SOURCE_LOG_FILE|MASTER_LOG_FILE" "$BACKUP" || true)
if [ -z "$HEADER" ]; then
  echo "cannot find binlog position in backup header" >&2
  exit 1
fi
BACKUP_FILE=$(printf '%s' "$HEADER" | sed -E "s/.*(SOURCE|MASTER)_LOG_FILE='([^']+)'.*/\2/")
BACKUP_POS=$(printf '%s' "$HEADER" | sed -E "s/.*(SOURCE|MASTER)_LOG_POS=([0-9]+).*/\2/")
log "backup position: $BACKUP_FILE:$BACKUP_POS"
printf '%s\n' "$HEADER" | tee -a "$LOG"

TIANCHI_BEFORE=$(docker exec -i "$PRIMARY" mysql -uroot -p"$ROOT_PW" -N -e \
  "SELECT COUNT(*) FROM daily_shop.behavior_event WHERE source='TIANCHI'" 2>/dev/null)
log "TIANCHI baseline before drill: $TIANCHI_BEFORE"

log "[2/6] post-backup changes: create recovery_probe and insert 3 rows"
docker exec -i "$PRIMARY" mysql -uroot -p"$ROOT_PW" 2>/dev/null <<'SQL'
USE daily_shop;
CREATE TABLE IF NOT EXISTS recovery_probe (
  id BIGINT NOT NULL AUTO_INCREMENT,
  probe_key VARCHAR(32) NOT NULL UNIQUE,
  note VARCHAR(64) NOT NULL,
  created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id)
) ENGINE=InnoDB;
TRUNCATE TABLE recovery_probe;
INSERT INTO recovery_probe(probe_key, note) VALUES
  ('probe-1','backup 后应保留'),
  ('probe-2','待误删批次'),
  ('probe-3','待误删批次');
SQL
BEFORE=$(docker exec -i "$PRIMARY" mysql -uroot -p"$ROOT_PW" -N -e \
  "SELECT CONCAT(COUNT(*),'|',GROUP_CONCAT(probe_key ORDER BY probe_key)) FROM daily_shop.recovery_probe" 2>/dev/null)
log "before delete: $BEFORE"
log "sample rows:"
docker exec -i "$PRIMARY" mysql -uroot -p"$ROOT_PW" -e \
  "SELECT * FROM daily_shop.recovery_probe ORDER BY id" 2>/dev/null | tee -a "$LOG"

DELETE_STATUS=$(docker exec -i "$PRIMARY" mysql -uroot -p"$ROOT_PW" -N -e "SHOW BINARY LOG STATUS" 2>/dev/null)
DELETE_FILE=$(printf '%s\n' "$DELETE_STATUS" | awk '{print $1}')
DELETE_POS=$(printf '%s\n' "$DELETE_STATUS" | awk '{print $2}')
log "delete boundary: $DELETE_FILE:$DELETE_POS"

log "[3/6] simulate mistaken delete: remove probe-2 and probe-3"
docker exec -i "$PRIMARY" mysql -uroot -p"$ROOT_PW" -e \
  "DELETE FROM daily_shop.recovery_probe WHERE probe_key IN ('probe-2','probe-3')" 2>/dev/null
AFTER=$(docker exec -i "$PRIMARY" mysql -uroot -p"$ROOT_PW" -N -e \
  "SELECT CONCAT(COUNT(*),'|',GROUP_CONCAT(probe_key ORDER BY probe_key)) FROM daily_shop.recovery_probe" 2>/dev/null)
log "after mistaken delete: $AFTER"

log "[4/6] restore full backup into isolated instance"
docker exec -i "$RECOVERY" mysql -uroot -p"$ROOT_PW" -e "DROP DATABASE IF EXISTS daily_shop" 2>/dev/null
docker exec -i "$RECOVERY" mysql -uroot -p"$ROOT_PW" < "$BACKUP"
PROBE_AFTER_RESTORE=$(show "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='daily_shop' AND table_name='recovery_probe'")
log "recovery_probe exists after full restore (expected 0): $PROBE_AFTER_RESTORE"
TIANCHI_RESTORED=$(show "SELECT COUNT(*) FROM daily_shop.behavior_event WHERE source='TIANCHI'")
log "TIANCHI rows after full restore: $TIANCHI_RESTORED"

log "[5/6] copy binlogs and replay from backup position to just before delete"
rm -f "$OUT"/mysql-bin.[0-9]* "$OUT"/replay.sql
for f in $(docker exec "$PRIMARY" sh -c 'ls /var/lib/mysql/mysql-bin.[0-9]* 2>/dev/null'); do
  docker cp "$PRIMARY:$f" "$OUT/" >/dev/null
done
ALL_FILES=($(ls "$OUT"/mysql-bin.[0-9]* | sort))
START_IDX=-1
END_IDX=-1
for i in "${!ALL_FILES[@]}"; do
  base=$(basename "${ALL_FILES[$i]}")
  if [ "$base" = "$BACKUP_FILE" ]; then START_IDX=$i; fi
  if [ "$base" = "$DELETE_FILE" ]; then END_IDX=$i; fi
done
if [ "$START_IDX" -lt 0 ] || [ "$END_IDX" -lt 0 ] || [ "$END_IDX" -lt "$START_IDX" ]; then
  echo "binlog files for replay not found (backup=$BACKUP_FILE delete=$DELETE_FILE)" >&2
  ls -l "$OUT"/mysql-bin.* >&2 || true
  exit 1
fi
REPLAY_PATHS=()
for i in $(seq "$START_IDX" "$END_IDX"); do
  REPLAY_PATHS+=("/recovery/$(basename "${ALL_FILES[$i]}")")
done
log "replay files: ${REPLAY_PATHS[*]}"
MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd)/$OUT:/recovery" daily-shop-binlog:1.0 \
  mysqlbinlog --no-defaults --start-position="$BACKUP_POS" --stop-position="$DELETE_POS" \
  --skip-gtids "${REPLAY_PATHS[@]}" > "$OUT/replay.sql"
log "replay.sql size: $(du -h "$OUT/replay.sql" | cut -f1)"
docker exec -i "$RECOVERY" mysql -uroot -p"$ROOT_PW" < "$OUT/replay.sql"

log "[6/6] verify point-in-time recovery"
RECOVERED=$(show "SELECT CONCAT(COUNT(*),'|',GROUP_CONCAT(probe_key ORDER BY probe_key)) FROM daily_shop.recovery_probe")
log "after PITR: $RECOVERED"
show "SELECT * FROM daily_shop.recovery_probe ORDER BY id" | tee -a "$LOG"
RECOVERED_TIANCHI=$(show "SELECT COUNT(*) FROM daily_shop.behavior_event WHERE source='TIANCHI'")
log "TIANCHI rows after PITR: $RECOVERED_TIANCHI"

if [ "$RECOVERED" != "3|probe-1,probe-2,probe-3" ]; then
  echo "recovery verification FAILED: $RECOVERED" >&2
  exit 2
fi
if [ "$TIANCHI_BEFORE" != "$RECOVERED_TIANCHI" ]; then
  echo "TIANCHI baseline mismatch: $TIANCHI_BEFORE vs $RECOVERED_TIANCHI" >&2
  exit 3
fi
log "PASS: backup 后 3 行全部恢复，误删未生效，TIANCHI 基线行数一致"
# 清理主库演练标记表，保持业务库整洁；恢复实例保留 3 行用于现场展示
docker exec -i "$PRIMARY" mysql -uroot -p"$ROOT_PW" -e "DROP TABLE IF EXISTS daily_shop.recovery_probe" 2>/dev/null || true
