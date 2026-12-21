#!/usr/bin/env bash
# Git Bash / Linux 启动入口（与 start.ps1 等价）
set -euo pipefail
cd "$(dirname "$0")"
MODE="${1:-dev}"
ENV_FILE="${2:-.env}"
mkdir -p logs
[ -f "$ENV_FILE" ] || { echo "env file missing: $ENV_FILE" >&2; exit 1; }
set -a; source "$ENV_FILE"; set +a
PROJECT="${COMPOSE_PROJECT_NAME:-daily-shop}"
PREFIX="${INSTANCE_PREFIX:-daily-shop}"
[ "$PROJECT" = "$PREFIX" ] || exit 2
export INSTANCE_ID="${INSTANCE_ID:-$PROJECT}"
if [ "$MODE" = "app" ]; then
  docker compose --env-file "$ENV_FILE" -p "$PROJECT" --profile app up -d --build
  echo "全栈模式已启动；等待健康检查..."
  bid=$(docker compose --env-file "$ENV_FILE" -p "$PROJECT" --profile app ps -q backend | tr -d '\r\n')
  fid=$(docker compose --env-file "$ENV_FILE" -p "$PROJECT" --profile app ps -q frontend | tr -d '\r\n')
  iid=$(docker compose --env-file "$ENV_FILE" -p "$PROJECT" --profile app ps -a -q mysql-replica-init | tr -d '\r\n')
  [ -n "$bid" ] && [ -n "$fid" ] && [ -n "$iid" ] || { echo "缺少应用/初始化容器" >&2; exit 1; }
  [ "$(docker inspect -f '{{.State.ExitCode}}' "$iid")" = "0" ] || { echo "mysql-replica-init 失败" >&2; exit 1; }
  for i in $(seq 1 90); do
    b=$(docker inspect -f '{{.State.Health.Status}}' "$bid" 2>/dev/null || echo starting)
    f=$(docker inspect -f '{{.State.Health.Status}}' "$fid" 2>/dev/null || echo starting)
    [ "$b" = healthy ] && [ "$f" = healthy ] && break
    sleep 2
  done
  [ "$b" = healthy ] && [ "$f" = healthy ] || { echo "全栈未就绪 backend=$b frontend=$f" >&2; exit 1; }
  curl -fsS "http://localhost:${APP_FRONTEND_PORT:-5173}/" | grep -q "日常优选"
  curl -fsS "http://localhost:${APP_FRONTEND_PORT:-5173}/api/v1/health" | grep -Fq "\"instanceId\":\"${INSTANCE_ID:-daily-shop}\""
  curl -fsS -H 'Content-Type: application/json' -d '{"loginName":"buyer_a","password":"Passw0rd!"}' "http://127.0.0.1:${APP_FRONTEND_PORT:-5173}/api/v1/auth/login" | grep -q '"token"'
  echo "全栈就绪 http://localhost:${APP_FRONTEND_PORT:-5173}"; exit 0
fi

echo "== 1/4 启动 MySQL 主从与 Redis =="
docker compose --env-file "$ENV_FILE" -p "$PROJECT" up -d mysql-primary mysql-replica redis

wait_healthy() {
  local name="$1"
  for _ in $(seq 1 90); do
    [ "$(docker inspect -f '{{.State.Health.Status}}' "$name" 2>/dev/null)" = "healthy" ] && return 0
    sleep 2
  done
  echo "$name not healthy" >&2
  return 1
}
wait_healthy "${PREFIX}-mysql-primary"
wait_healthy "${PREFIX}-mysql-replica"
wait_healthy "${PREFIX}-redis"

echo "== 2/4 初始化主从复制 =="
bash ops/mysql/setup-replication.sh "$ENV_FILE" "$PROJECT"

port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null && exec 3>&- && return 0 || return 1; }

SERVER_PORT="${SERVER_PORT:-8080}"
if ! port_open "$SERVER_PORT"; then
  echo "== 3/4 启动后端 :$SERVER_PORT =="
  LOGROOT="$(pwd)/logs/$PROJECT"; mkdir -p "$LOGROOT"
  (cd backend && nohup mvn -q -DskipTests spring-boot:run > "$LOGROOT/backend.log" 2>&1 & echo $! > "$LOGROOT/backend.pid")
  for i in $(seq 1 90); do curl -fsS "http://localhost:$SERVER_PORT/api/v1/health" >/dev/null 2>&1 && break; sleep 2; done
  curl -fsS "http://localhost:$SERVER_PORT/api/v1/health" | grep -q '"checks"' || { echo "后端未就绪，见 logs/backend.log" >&2; exit 1; }
else
  curl -fsS "http://localhost:$SERVER_PORT/api/v1/health" | grep -q '"checks"' || { echo "端口 $SERVER_PORT 被其他应用占用" >&2; exit 1; }
  echo "== 3/4 后端 $SERVER_PORT 已就绪 =="
fi

VITE_PORT="${VITE_PORT:-5173}"
if ! port_open "$VITE_PORT"; then
  echo "== 4/4 启动前端 :$VITE_PORT =="
  LOGROOT="$(pwd)/logs/$PROJECT"; mkdir -p "$LOGROOT"
  (cd frontend && ([ -d node_modules ] || npm install --no-audit --no-fund) && nohup npm run dev > "$LOGROOT/frontend.log" 2>&1 & echo $! > "$LOGROOT/frontend.pid")
  for i in $(seq 1 60); do curl -fsS "http://localhost:$VITE_PORT/" 2>/dev/null | grep -q "日常优选" && break; sleep 2; done
  curl -fsS "http://localhost:$VITE_PORT/" | grep -q "日常优选" || { echo "前端未就绪，见 logs/frontend.log" >&2; exit 1; }
else
  curl -fsS "http://localhost:$VITE_PORT/" | grep -q "日常优选" || { echo "端口 $VITE_PORT 被其他应用占用" >&2; exit 1; }
  echo "== 4/4 前端 $VITE_PORT 已就绪 =="
fi

echo "前端 http://localhost:${VITE_PORT}"
echo "后端 http://localhost:${SERVER_PORT}/api/v1"
echo "Swagger http://localhost:8080/swagger-ui.html"
echo "账号 buyer_a / buyer_b / clerk / ops，口令 Passw0rd!"
