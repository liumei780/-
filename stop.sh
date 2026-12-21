#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
ENV_FILE="${1:-.env}"
[ -f "$ENV_FILE" ] || exit 2
set -a; source "$ENV_FILE"; set +a
PREFIX="${INSTANCE_PREFIX:-daily-shop}"
PROJECT="${COMPOSE_PROJECT_NAME:-daily-shop}"
for name in backend frontend; do
  f="logs/$PROJECT/${name}.pid"
  if [ -f "$f" ]; then
    pid=$(head -1 "$f")
    cmd=$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)
    case "$cmd" in
      *"$PWD"*) kill "$pid" 2>/dev/null || true ;;
      "") ;;
      *) echo "PID $pid not confirmed for project, skip: $cmd" ;;
    esac
    rm -f "$f"
  fi
done
docker compose --env-file "$ENV_FILE" -p "$PROJECT" --profile app stop
