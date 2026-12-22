# 日常优选 · 本店订单管理与购物行为分析系统

Vue 3 + Vite + Element Plus + ECharts / Spring Boot 3.5 + MyBatis + HikariCP /
MySQL 8.4 一主一从 / Redis / Docker Compose。中文黄黑界面，仅使用本店 `LIVE` 数据。
所有生成的本店订单、行为与统计均为**模拟经营数据**，不代表真实顾客成交。

- 最新部署说明：[DEPLOYMENT.md](DEPLOYMENT.md)
- 最新整改证据与未验证项：[docs/evidence-v3/REPORT.md](docs/evidence-v3/REPORT.md)
- 历史旧说明仅作归档：[docs/archive/README-legacy.md](docs/archive/README-legacy.md)

## 快速入口与角色

| 角色 | 入口 | 说明 |
|---|---|---|
| 买家 | `/shop`、`/cart`、`/orders` | 25 款在架商品、购物车、真分页订单（按顾客隔离） |
| 店员 | `/staff/orders`、`/staff/orders/:scope`、`/staff/stock` | 四张工作台卡片、独立待结算/完成/取消/实收页、逐笔实收与缺收款提示、库存补货 |
| 数据运营 | `/ops` | 本店单日/多日概览、正确日期范围、行为明细、热门商品图文榜、购买高峰、数据AI助手 |

初始演示账号定义在 `db/migrations/V002__demo_seed.sql`（仅存 BCrypt 摘要）；部署前请修改或关闭演示账号。商品/角色/权限以迁移文件与后端接口校验为准。

## 一键启动（全新空卷）

```bash
cp .env.v3.example .env            # 演示/日常也可改用 .env.example 或 .env.demo.example
# 编辑 .env：修改项目名、端口、口令与 JWT_SECRET（不要提交实际 .env）
docker compose --env-file .env --profile app up -d --build
curl -s http://127.0.0.1:${APP_BACKEND_PORT:-5173}/api/v1/health/live
```

- 首次数据库账号由 `ops/mysql/init-grants.sh` 从 `.env` 的统一变量 `DB_USER/DB_PASSWORD/ANALYTICS_DB_USER/ANALYTICS_DB_PASSWORD/REPL_PASSWORD` 创建并授权；源码与模板不保存真实口令。`V003__grants.sql` 仅保留说明，不再直接挂载。
- 正式迁移按顺序为 `V001` schema、`V002` 演示种子、`V004`–`V011`（`V003` 由初始化脚本替代）；完整说明见 `DEPLOYMENT.md`。

## 本店百万模拟样本（保留当前样本，禁止在已有库重跑）

当前对照样本环境 `daily-shop-v3sample`（5528/5529/58295/55383）包含：历史 1,000,000 单、近期 84 单、旧单 24 一行额外迁入，共 1,000,085 单；25 款在架商品；历史批次按商品净变动 0；旧单缺失收款保持 NULL。该样本只作只读对照，不重生成、不清库、不删卷。

如需另一个全新隔离小样/实验环境（必须新项目、新端口、新卷）：

```bash
# 1) 全新隔离项目（模板端口/项目名可在本地 .env.v3 修改）
docker compose --env-file .env.v3 --profile app up -d --build

# 2) 小样生成（先 1 万单试跑；DAILY_SHOP_ENV=isolated、server_uuid 必须显式核对）
export DAILY_SHOP_ENV=isolated COMPOSE_PROJECT_NAME=daily-shop-v3 \
  INSTANCE_ID=daily-shop-v3 MYSQL_PRIMARY_PORT=5708 \
  EXPECTED_MYSQL_SERVER_UUID=<目标隔离实例 @@server_uuid>
export MYSQL_ROOT_PASSWORD=<本地口令> DB_PASSWORD=<本地口令>
python scripts/generate_shop_history.py --port 5708 --base-date 2026-12-21 \
  --cutoff-time 12:00 --order-id-start 1000001 --init-isolated-identities \
  --orders 10000 --days 30 --seed 20261221 --batch-code SMOKE10K-V3 --demo

# 3) 只读核验
python scripts/verify_v3_sample.py --port 5708 --project daily-shop-v3 \
  --expected-server-uuid $EXPECTED_MYSQL_SERVER_UUID
```

旧单迁入（只读旧库）使用 `scripts/migrate_legacy_order.py`；若已迁入目标的两条旧流水字段列错位，用 `scripts/patch_legacy_movement_fields.py`（支持 `--dry-run` 回退演练与幂等重跑），仅更新 reason/op_key，不重放扣减/补货。

## 验证与实验脚本

- 单元/组件：`cd backend && mvn test`；`python tests/check_guard.py`；`node tests/check_cart.cjs`；`python tests/check_request_hash.py`；`python tests/check-k8s.py`。
- 浏览器（真实 Chrome）：`V3_BASE=http://127.0.0.1:<前端端口> node tools/v3_browser_check.mjs`。
- 索引/深分页/高峰：`python scripts/experiments_v3.py --port <隔离端口> --project <隔离项目> --expected-server-uuid <uuid>`（每次自动新建实验副本，先移除继承的 V011 目标索引，两次独立复测结果不一致即失败）。
- 工作台深分页对照：`python scripts/verify_deep_pagination_v3.py --api <http://.../api/v1> --port <端口> --project <项目> --expected-server-uuid <uuid>`。
- 一次性隔离演练：`scripts/drill_concurrency_v3.py`、`scripts/drill_replication_v3.py`、`scripts/drill_pitr_v3.py`（均强制项目/容器/端口/实例标识校验；PITR 需显式 `--env-file`；禁止指向样本/日常）。
- 真实模型：未配置 `MODEL_*` 时使用规则规划器；配置本地环境变量后可启用 OpenAI-compatible/DeepSeek，密钥仅保存在本地未跟踪环境文件，不进入源码、截图或压缩包。未实际调用时不得称为已验证。

## 目录

- `backend/` 后端；`frontend/` 前端；`db/migrations/` 正式迁移与 V003 模板；`ops/mysql/` 复制与首次授权脚本；`ops/k8s/` 静态 K8s 清单；`scripts/` 生成/验证/演练脚本；`tests/` 组件与离线检查；`docs/evidence-v3/` 本轮原始证据与报告。

## 未完成/边界

- 25 款真实商品照片逐款替换、来源清单与 5×5 拼图仍未完成；现有部分为历史检索/占位图。
- 收藏状态仅按实际支持范围表述（事件计数 + 部分当前关系），未完整模拟取消收藏/重收藏状态迁移。
- Kubernetes 仅做静态清单一致性检查（本店数据保存在 `mysql-data-pvc`，由 Service 访问；已移除旧 samples-pvc/sample-loader/prepared 挂载，未部署真实集群）。
- 模拟数据仅用于课程演示与一致性/性能验证。

## 第四轮交付前整改（2026-12-21）

- 店员详情请求独立序号防乱序覆盖；收款弹窗固定订单/顾客/金额并在提交前比对选中行与待结算状态；翻页/筛选清理旧详情与弹窗。
- `drill_pitr_v3.py` / `drill_replication_v3.py` 增加专用演练项目校验、恢复前 AIO/工具镜像/身份/全新卷预检、失败零写入日志；复制暂停与恢复放入同一 `try/finally` 并断言追平；证据见 `docs/evidence-v4/`。
- 助手统一未知商品校验覆盖高峰/趋势/排行；分类并列全部中文显示；模型回放不再因 UTC/敏感词误判失败，列用中文分类名。
- 工作台游标使用 `limit+1` 判断末页，前端顺序下一页使用 `nextCursor`，日期/状态切换清游标；后台激活菜单为黄色文字透明背景。
- 商品图继续使用工作区 `frontend/public/images/products25/` 现有 25 张文件，不改商品资料/历史快照；打包以当前工作区为准。
- K8s 静态清单移除旧样本 PVC/挂载并同步 V999 授权脚本与检查；未部署真实集群。
- 在全新隔离卷恢复受保护百万样本备份并通过两行旧流水修补预演/应用/零修改重跑，新版百万演示入口见 `docs/evidence-v4/REPORT.md`。
