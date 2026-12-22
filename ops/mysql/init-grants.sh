#!/bin/sh
# First-init DB accounts/grants from environment (single source of truth; no passwords stored in source).
# Sourced/executed by the MySQL docker-entrypoint-initdb.d hook after V001/V002.
validate() {
  name="$1"; value="$2"
  case "$value" in ''|*[!A-Za-z0-9_@.,+=:-]*) echo "init-grants: invalid $name" >&2; return 1;; esac
}
validate DB_USER "${DB_USER:-shop}" || return 1 2>/dev/null || exit 1
validate DB_PASSWORD "${DB_PASSWORD:-}" || return 1 2>/dev/null || exit 1
validate ANALYTICS_DB_USER "${ANALYTICS_DB_USER:-analytics_ro}" || return 1 2>/dev/null || exit 1
validate ANALYTICS_DB_PASSWORD "${ANALYTICS_DB_PASSWORD:-}" || return 1 2>/dev/null || exit 1
validate REPL_PASSWORD "${REPL_PASSWORD:-}" || return 1 2>/dev/null || exit 1
DB_USER="${DB_USER:-shop}"
ANALYTICS_DB_USER="${ANALYTICS_DB_USER:-analytics_ro}"
mysql --protocol=socket -uroot -p"${MYSQL_ROOT_PASSWORD}" <<SQL
CREATE DATABASE IF NOT EXISTS daily_shop DEFAULT CHARACTER SET utf8mb4 DEFAULT COLLATE utf8mb4_0900_ai_ci;
CREATE USER IF NOT EXISTS '${DB_USER}'@'%' IDENTIFIED BY '${DB_PASSWORD}';
ALTER USER '${DB_USER}'@'%' IDENTIFIED BY '${DB_PASSWORD}';
CREATE USER IF NOT EXISTS 'repl'@'%' IDENTIFIED BY '${REPL_PASSWORD}';
ALTER USER 'repl'@'%' IDENTIFIED BY '${REPL_PASSWORD}';
CREATE USER IF NOT EXISTS '${ANALYTICS_DB_USER}'@'%' IDENTIFIED BY '${ANALYTICS_DB_PASSWORD}';
ALTER USER '${ANALYTICS_DB_USER}'@'%' IDENTIFIED BY '${ANALYTICS_DB_PASSWORD}';
GRANT ALL PRIVILEGES ON daily_shop.* TO '${DB_USER}'@'%';
GRANT REPLICATION CLIENT ON *.* TO '${DB_USER}'@'%';
GRANT REPLICATION SLAVE, REPLICATION CLIENT ON *.* TO 'repl'@'%';
GRANT SELECT (id, source, subject_key, item_key, category_key, event_type, event_at, batch_id, event_key)
  ON daily_shop.behavior_event TO '${ANALYTICS_DB_USER}'@'%';
GRANT SELECT (id, status, total_amount, settled_at, settled_by, settled_amount, created_at)
  ON daily_shop.shop_order TO '${ANALYTICS_DB_USER}'@'%';
GRANT SELECT (order_id, product_id, unit_price, qty)
  ON daily_shop.order_item TO '${ANALYTICS_DB_USER}'@'%';
GRANT SELECT (id, category_id, name, spec, unit, image_path, price, active)
  ON daily_shop.product TO '${ANALYTICS_DB_USER}'@'%';
GRANT SELECT (id, name) ON daily_shop.category TO '${ANALYTICS_DB_USER}'@'%';
FLUSH PRIVILEGES;
SQL
