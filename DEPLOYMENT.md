# 日常优选 · 最新版部署说明（2026-12-21）

本项目是「基于 MySQL 的日用百货店订单管理与购物行为分析系统」：Vue 3 + Vite + Element Plus + ECharts / Spring Boot 3.5 + MyBatis + HikariCP / MySQL 8.4 一主一从 / Redis / Docker Compose。页面为中文黄黑风格，仅使用本店 `LIVE` 数据；仓库内数据脚本生成的数据均为**模拟经营数据**，不冒充满真实顾客成交。

## 1. 目录与关键文件

- `backend/`：Spring Boot 后端（商品、购物车、订单、结算、库存、分析、助手）。
- `frontend/`：Vue 3 前端（商品、购物车、我的订单、店员工作台/独立记录页/库存、数据分析中心、数据AI助手）。
- `db/migrations/V001`–`V011`：正式数据库迁移（全新库启动时按文件名顺序自动执行）。
- `docker-compose.yml`：MySQL 主从、Redis、初始化任务、前后端、可选恢复实例。
- `.env.v3.example`、`.env.example`、`.env.lab.example`、`.env.demo.example`：脱敏环境模板（V3 隔离环境推荐复制 `.env.v3.example`；禁止把实际 `.env*` 提交到 git 或打包）。
- `scripts/`：实验室守卫、验证脚本、数据生成器 v3、旧单迁移、数据库实验与演练脚本。
- `docs/evidence-v3/REPORT.md`：本轮实测结果、证据索引与未验证项。

## 2. 环境要求

- Windows/Linux/macOS，Docker Desktop / Docker Engine + Compose v2。
- 空闲端口：默认日常 `3308/3309/6380/8080/5173`；示例 demo `5308/5309/5379/58080/55173`。
- 约 8GB 可用内存与 20GB 以上磁盘（生成百万样本时建议 30GB+）。

## 3. 首次部署（全新空卷）

1. 准备配置：复制一份脱敏模板为本地 `.env`（例如 `cp .env.v3.example .env`；V3 模板使用独立项目名/端口/卷与占位口令）。
2. 在本地 `.env` 修改项目名、端口、数据库密码与 `JWT_SECRET`。首次初始化账号由 `ops/mysql/init-grants.sh` 从 `.env` 的 `DB_USER/DB_PASSWORD/ANALYTICS_DB_USER/ANALYTICS_DB_PASSWORD/REPL_PASSWORD` 统一创建并授权，无需也不应修改静态 SQL 或把真实口令写回源码；`V003__grants.sql` 为只读说明模板。密码与（如启用的）`MODEL_API_KEY` 仅保存在未跟踪的本地环境文件，不进入源码、日志、截图或压缩包。
3. 启动完整栈（首次会初始化 MySQL 并建立一主一从）：

   ```bash
   docker compose --env-file .env --profile app up -d --build
   ```

   说明：空库初始化通常 1–2 分钟内完成；若从大量已有数据克隆从库，`mysql-replica-init` 可能等待超时，此时待主库数据复制追平后执行 `docker start <instance>-mysql-replica-init-1` 重新校验即可。
4. 检查容器与健康状态：

   ```bash
   docker compose --env-file .env --profile app ps
   curl -s http://127.0.0.1:${APP_BACKEND_PORT:-8080}/api/v1/health/live
   ```

5. 访问：
   - 前端：`http://127.0.0.1:${APP_FRONTEND_PORT:-5173}`
   - 后端 Swagger：`http://127.0.0.1:${APP_BACKEND_PORT:-8080}/swagger-ui.html`
   - 初始演示账号见 `db/migrations/V002__demo_seed.sql` 与 README（部署到公网前请修改口令/关闭演示账号）。

6. 在架商品：`V008` 将默认在架商品固定为 25 款（8 个分类），旧 48 款记录保留但下架；商品图片位于 `frontend/public/images/products25/`（其中部分仍为历史检索/占位图，正式展示前建议按 `docs/image-sources-25.json` 替换为真实实物摄影）。

## 4. 开发模式（只起基础设施）

```bash
docker compose --env-file .env up -d mysql-primary mysql-replica redis
# 后端（需设置 DB/Redis 环境变量，默认读取本地 MySQL 3308/3309/6380）
cd backend && mvn spring-boot:run
cd frontend && npm install && npm run dev
```

## 5. 可选：生成隔离的百万模拟订单（仅隔离新库）

生成器带目标守卫：必须 `DAILY_SHOP_ENV=isolated`、独立项目名、回环端口、指定 `EXPECTED_MYSQL_SERVER_UUID` 与足够磁盘空间，拒绝日常/旧 demo/已有受保护项目端口。**禁止在已有业务库重跑全量或清库。**

示例（以独立隔离项目 `daily-shop-v3sample` 为例，首次空库）：

```bash
# 确认空库启动并取得 server_uuid
docker exec daily-shop-v3sample-mysql-primary mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N -e "SELECT @@server_uuid"

export DAILY_SHOP_ENV=isolated
export COMPOSE_PROJECT_NAME=daily-shop-v3sample
export INSTANCE_ID=daily-shop-v3sample
export EXPECTED_MYSQL_SERVER_UUID=<上面的 uuid>
export MYSQL_PRIMARY_PORT=5528
export MYSQL_ROOT_PASSWORD=<本地口令>
python scripts/generate_shop_history.py \
  --port 5528 --base-date 2026-12-21 --cutoff-time 12:00 \
  --order-id-start 1000001 --init-isolated-identities \
  --orders 1000000 --days 1826 --seed 20261221 --batch-code HIST3-1000000-V3 --demo
```

- 试跑可先 `--orders 10000`；按天事务 + `seed_batch` 断点可续跑。
- 旧业务订单迁入（只读旧库，保留旧主键与缺失收款事实）：
  `python scripts/migrate_legacy_order.py --port 5528 --project daily-shop-v3sample --expected-server-uuid <uuid> --source-port 3308`（需 `LEGACY_SOURCE_PASSWORD`，仅指向确认为空的隔离库）。
- 只读核验：`python scripts/verify_v3_sample.py --port 5528 --project daily-shop-v3sample --expected-server-uuid <uuid>`。

## 6. 验证与数据库实验脚本

- 单元/组件检查：`cd backend && mvn test`；`python tests/check_guard.py`；`node tests/check_cart.cjs`；`python tests/check_request_hash.py`。
- 浏览器实测（需新款栈运行）：`V3_BASE=http://127.0.0.1:55383 node tools/v3_browser_check.mjs`，截图输出 `docs/evidence-v3/browser/`。
- 索引/深分页/高峰（仅隔离副本，不修改日常）：`python scripts/experiments_v3.py --port <isolated> --project <project> --expected-server-uuid <uuid>`。
- 并发/故障回滚（仅一次性隔离空库）：`python scripts/drill_concurrency_v3.py ...`。
- 主从延迟回主：`python scripts/drill_replication_v3.py ...`。
- binlog 时点恢复：`python scripts/drill_pitr_v3.py ...`（仅一次性隔离库，恢复实例与主库隔离）。
- 详细实测数字与未验证项（真实照片、真实大模型、K8s 实机）见 `docs/evidence-v3/REPORT.md`；无真实模型 Key 时助手使用规则模式，不调用外部模型。

## 7. 回退与数据保护

- 日常/旧 demo/旧实验卷与 `backups/` 不随源码部署，禁止清库、删卷或重跑全量到现有业务库。
- 新版本切换前应先逻辑备份目标库（`mysqldump --single-transaction --set-gtid-purged=OFF`）并验证可恢复到隔离实例。
- 停止新版栈不会删除数据卷；需要回退旧版服务时，保持新版卷不删除，仅停止新版容器并恢复旧版服务与配置即可。旧单缺失收款（如历史 `id=24`）保持 `NULL`，不回填、不覆盖。

## 8. 已知边界

- 旧淘宝/外部导入模块已从源码、配置与 Compose 挂载中移除；K8s 静态清单也不再挂载旧 samples-pvc / sample-loader / data/prepared，本店数据保存在 MySQL 持久卷并通过 Service 读取（仅静态校验，未部署真实集群）。旧环境运行中的旧容器需重启新镜像后才生效。
- 真实大模型、25 款实拍图片替换、Kubernetes 真实集群部署尚未完成/未验证。
- 模拟数据仅用于课程演示与压力/一致性验证。
