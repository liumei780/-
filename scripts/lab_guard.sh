#!/usr/bin/env bash
# 统一 Shell 实验环境守卫：只读核验，任何缺项/冲突立即 exit 2。
require_lab_shell() {
  local script="${1:-shell}"
  [ "${DAILY_SHOP_ENV:-}" = "lab" ] || { echo "[REFUSE] $script: DAILY_SHOP_ENV must be lab" >&2; exit 2; }
  [ "${COMPOSE_PROJECT_NAME:-}" = "daily-shop-lab" ] || { echo "[REFUSE] $script: COMPOSE_PROJECT_NAME must be daily-shop-lab" >&2; exit 2; }
  [ "${INSTANCE_PREFIX:-}" = "daily-shop-lab" ] || { echo "[REFUSE] $script: INSTANCE_PREFIX must be daily-shop-lab" >&2; exit 2; }
  [ "${INSTANCE_ID:-}" = "daily-shop-lab" ] || { echo "[REFUSE] $script: INSTANCE_ID must be daily-shop-lab" >&2; exit 2; }
  case "${DB_HOST:-127.0.0.1}" in 127.0.0.1|localhost) ;; *) echo "[REFUSE] $script: DB_HOST must be loopback" >&2; exit 2;; esac
  [ "${MYSQL_PRIMARY_PORT:-}" = "4308" ] || { echo "[REFUSE] $script: MYSQL_PRIMARY_PORT must be 4308" >&2; exit 2; }
  [ "${MYSQL_REPLICA_PORT:-}" = "4309" ] || { echo "[REFUSE] $script: MYSQL_REPLICA_PORT must be 4309" >&2; exit 2; }
  [ "${REDIS_PORT:-}" = "4379" ] || { echo "[REFUSE] $script: REDIS_PORT must be 4379" >&2; exit 2; }
  [ "${SERVER_PORT:-}" = "48080" ] || { echo "[REFUSE] $script: SERVER_PORT must be 48080" >&2; exit 2; }
  if [ -n "${MYSQL_RECOVERY_PORT:-}" ] && [ "${MYSQL_RECOVERY_PORT}" != "4310" ]; then
    echo "[REFUSE] $script: MYSQL_RECOVERY_PORT must be 4310" >&2; exit 2
  fi
  python -I -B scripts/lab_guard.py "$script" || exit 2
}
