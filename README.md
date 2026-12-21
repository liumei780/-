# 日常优选 · 日用百货店订单管理与购物行为分析系统

**运行入口**见第 1 节，**隔离复测**见第 9 节。[本轮验收与证据](evidence/final/README.md) · [历史开发记录](docs/review-history.md)

面向《高级数据库技术与应用（MySQL）》期末综合项目的完整实现：Vue 3 + Spring Boot 3 + MyBatis + MySQL 8.4（一主一从）+ Redis，含 13 张核心表、100 万行天池真实行为基线、索引/深分页实验、事务并发验收、binlog 时间点恢复、主从复制与运营 AI 工具调用。

> 演示店：虚拟线上日用百货店「日常优选」。单店单仓，角色为买家 / 店员 / 运营。

![architecture](docs/architecture.png)

| 买家商品页 | 运营概览 |
|---|---|
| ![buyer](docs/ui-buyer.png) | ![ops](docs/ui-ops.png) |

---

## 1. 快速启动

### 前置环境

| 工具 | 版本 |
|---|---|
| JDK | 17+（本机验证 25） |
| Maven | 3.9+ |
| Node.js | 20+（本机 22） |
| Docker Desktop | 含 Compose |
| Python | 3.10+（仅数据脚本与验收脚本） |

Python 依赖（验收脚本使用 `requests`、`PyMySQL`，MySQL 8 认证另需 `cryptography`）：

```powershell
python -m pip install -r scripts/requirements.txt
```

### 一键启动（Windows PowerShell）

```powershell
cd "D:\高级数据库\高级数据库\大作业项目"
.\start.ps1
```

> 若 PowerShell 提示禁止运行脚本：`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`，
> 或在文件属性中解除锁定。首次运行会自动从 `.env.example` 生成 `.env`。

脚本按顺序完成：

1. `docker compose up -d mysql-primary mysql-replica redis`
2. 等待三个容器 healthy
3. 初始化 GTID 主从复制（`ops/mysql/setup-replication.ps1`）
4. 启动 Spring Boot `:8080`
5. 安装前端依赖（首次）并启动 Vite `:5173`

访问：

- 前端 <http://localhost:5173>
- 后端健康检查 <http://localhost:8080/api/v1/health>
- Swagger <http://localhost:8080/swagger-ui.html>
- 主库 `3308` / 从库 `3309` / Redis `6380`

停止：`.\stop.ps1`（保留数据卷；`docker compose down -v` 才会清空数据）。

Git Bash / Linux 可用 `bash start.sh`。

### 演示账号

| 账号 | 角色 | 口令 |
|---|---|---|
| `buyer_a` | 买家 A | `Passw0rd!` |
| `buyer_b` | 买家 B | `Passw0rd!` |
| `clerk` | 店员 | `Passw0rd!` |
| `ops` | 运营 | `Passw0rd!` |

商品主键固定为 `1/2/3`，SKU `S1/S2/S3`，名称抽纸 / 洗衣液 / 收纳盒，初始库存 `1/10/0`。
S3 初始为 0，首次补货时写正数流水。重置仅限隔离实验环境：

```bash
set -a; source .env.lab; set +a
bash scripts/lab_reset.sh
```
日常库不接受此重置命令；日常数据请通过备份/迁移维护。

---

## 2. 系统范围

### 买家端

- 商品按类目/上架状态筛选，显示实时可用量
- 打开详情记录一次 pv（`viewId` 幂等）
- 购物车加购、合并同款、改数量（`version` 乐观锁）、移除
- 结算选中行：服务端重查价格、上下架、可用量；缺货返回商品与可用量并保留购物车
- 我的订单、详情快照、取消自己的 PENDING 订单

### 店员端

- 订单工作台：按状态/时间查询，商品快照与状态历史，PENDING → COMPLETED
- 库存列表；补货（正整数、原因、请求号幂等），立即生成操作人/差额/余额流水

### 运营端

- 概览：来源计数、按北京时间自然日四类事件、热门类目、Redis 60s 缓存、复制延迟标识
- 行为明细：来源/用户/类目/时间筛选，`(event_at,id)` 游标深分页
- 导入记录：manifest 白名单、批次进度、失败原因、同批次键幂等
- 问数据：自然语言 → 三个只读统计工具 → 聚合结果；最多 2 次工具调用、整体 30s 超时

---

## 3. 技术栈与目录

```
.
├─ backend/                 Spring Boot 3.5 / Java 17 目标字节码
│  └─ src/main/java/com/daily/shop/
│     ├─ auth/              登录、JWT、角色拦截
│     ├─ catalog/           商品、类目、pv 记录
│     ├─ cart/              购物车与加购幂等
│     ├─ order/             结算、取消、完结、状态历史
│     ├─ stock/             库存、补货、流水
│     ├─ analytics/         运营概览、行为明细、从库路由
│     ├─ imports/           LOAD DATA + 暂存表 + 单事务发布
│     └─ assistant/         OpenAI-compatible 工具调用 + 规则规划器
├─ frontend/                Vue 3 + Vite + Element Plus + ECharts
├─ db/migrations/           V001 schema / V002 seed / V003 grants / V004 cart_add_request
├─ scripts/                 采样、验收、索引实验、基线核验
├─ ops/                     复制、延迟演练、时间点恢复
├─ evidence/                原始实验输出（index/concurrency/replica/recovery/assistant）
├─ data/raw/                原始 CSV（本地，不提交）
├─ data/prepared/           100 万行样本 + manifest
├─ docs/                    架构图、ER 图、原理与答辩要点
├─ docker-compose.yml       主库/从库/Redis/恢复实例
├─ start.ps1 / stop.ps1     Windows 一键启动/停止
└─ start.sh                 Git Bash / Linux 启动
```

### 13 张核心表

`role`、`app_user`、`category`、`product`、`inventory`、`stock_movement`、`cart`、`cart_item`、`shop_order`、`order_item`、`order_status_history`、`import_batch`、`behavior_event`。

`behavior_stage` 和 `cart_add_request` 分别用于导入暂存和加购幂等，不计入核心表数。

- 交易域 ER：[docs/er-transaction.png](docs/er-transaction.png)
- 行为/导入域 ER：[docs/er-analytics.png](docs/er-analytics.png)
- Mermaid 源码：`docs/*.mmd`

---

## 4. 百万真实数据基线

### 数据来源

- 天池数据集 649：<https://tianchi.aliyun.com/dataset/649>
- 课程镜像：<https://www.kaggle.com/datasets/marwa80/userbehavior>
- 许可证：CC BY-NC-SA 4.0（以数据集当时条款为准）
- 原始文件：`data/raw/UserBehavior.csv`，100,150,807 行，3,672,347,465 字节
- 原始文件 SHA-256：`46fdd7d389c1ddc7922eb7d9014af5573a4a3045da28c6c46197636873d8f1a9`
- 观察窗口：北京时间 2017-11-25 00:00 ~ 2017-12-04 00:00（UTC `2017-11-24T16:00:00Z .. 2017-12-03T16:00:00Z`）

### 复现采样

```bash
python -I scripts/sample_tianchi.py
```

- 流式读取，逐行校验 5 列、正整数标识、`pv/fav/cart/buy`、时间窗
- 蓄水池抽样恰好 1,000,000 行，固定种子 `20261208`
- 保留原始行号，按行号升序输出
- 结果：有效 100,095,231 行，拒绝 55,576 行，样本 1,000,000 行
- 样本 SHA-256：`25e118ebadcbf6ad957957d502b0ca65320bceba843bc2ec13ef77acb68930d5`
- manifest：`data/prepared/tianchi-1m-20261208.json`（原文件摘要、种子、规则版本、有效/拒绝/样本行数、窗口、运行环境）

### 发布

运营端「导入记录」点击「发布基线」，或：

```bash
curl -X POST http://localhost:8080/api/v1/ops/imports \
  -H "Authorization: Bearer <OPS_TOKEN>" -H "Content-Type: application/json" \
  -d '{"manifestId":"tianchi-1m-20261208"}'
```

导入流程：manifest 白名单 → 样本 SHA-256 复核 → `LOAD DATA LOCAL INFILE` 写入 `behavior_stage` → 行数/行号唯一性校验 → 单事务 `INSERT ... SELECT` 发布到 `behavior_event` → 更新批次 SUCCESS → 清空暂存。批次键 = `SHA256(原文件摘要 + 种子 + 规则版本)`，重复提交直接返回原批次。

现场核验 SQL（`scripts/verify_baseline.py` 自动执行并保存证据）：

```sql
SELECT source, COUNT(*) FROM behavior_event GROUP BY source;
SELECT COUNT(*), COUNT(DISTINCT event_key) FROM behavior_event WHERE source='TIANCHI';
SELECT event_type, COUNT(*) FROM behavior_event WHERE source='TIANCHI' GROUP BY event_type;
```

两项 COUNT 均为 `1000000`，四类之和相等；LIVE 实时事件单列。

> 原始 CSV 不入库、不提交；仓库只保留采样脚本、manifest、样本摘要与核验结果。
> **源码打包时不要包含 `data/raw/`**（CSV + ZIP 约 4.62GB）；只随源码交付采样脚本、manifest、SHA-256 与获取说明。

---

## 5. 关键实现

### 5.1 结算：幂等 + 行锁 + 条件扣减

`backend/.../order/OrderTxService.java`

1. 读取买家 + `request_key` 的既有订单；同摘要返回原单，异摘要 409 `IDEMPOTENCY_CONFLICT`
2. `SELECT ... FOR UPDATE` 锁买家购物车，再当前读一次请求键
3. 锁选中购物车行，校验 `version`
4. 按商品 ID 升序 `SELECT ... FOR UPDATE` 锁商品与库存
5. 任一行 `available < qty` → 409 `STOCK_SHORTAGE`，整笔不扣减
6. `UPDATE inventory SET available=available-? WHERE product_id=? AND available>=?`，检查影响行数
7. 写订单、行快照、状态历史、扣减流水、buy 事件，删除已结算行，一次提交
8. 唯一键冲突后在新事务读取已提交订单；死锁限次退避重试整个幂等请求

请求摘要规范：`items` 非空、`cartItemId` 不重复、去前导零、`version` 非负、按数值升序、紧凑 JSON（如 `[["2",0],["10",1]]`）取 SHA-256。逆序重放仍命中同一摘要。

### 5.2 读写分离与复制延迟

- `RoutingDataSource` + `@ReadOnly` AOP：先选择可用数据源。概览各指标共用一个 REPEATABLE READ 只读事务和同一条连接
- 从库不可用或 `Seconds_Behind_Source > 5` 自动回落主库
- 交易写事务固定主库；订单详情、库存、导入核验读主库
- 运营概览 Redis 缓存 60s；复制积压时跳过缓存并回主库
- 从库账号 `analytics_ro` 仅有 `behavior_event` 统计列的 SELECT 权限，供 AI 工具使用

### 5.3 导入

- 原始 CSV 只读；服务端只接受 `data/prepared` 下的白名单样本
- 暂存表隔离批次，`LOAD DATA LOCAL INFILE` 失败自动降级 JDBC 批量
- 发布事务内校验行数与行号唯一性，失败整批回滚；批次键幂等
- `event_key = SHA-256(原文件 SHA-256 + ":" + 原始行号)`，保留定位信息

### 5.4 运营 AI 助手

```
POST /api/v1/ops/assistant/query {question, source}
→ OPS 权限
→ AssistantService / AssistantModelClient（OpenAI-compatible tools）
→ 工具参数校验（白名单、时间窗、类型、topK）
→ AssistantToolService 用 analytics_ro 只读连接执行绑定参数 SQL
→ 返回 {answer, tool, filters, rows, asOf, engine, sql, params}
```

三个只读工具：

- `countByType(source, from, to, type?)`
- `trendByDay(source, from, to, type?)`（北京时间自然日，补零）
- `topCategories(source, from, to, type?, topK)`

若需验证真实模型，将 `MODEL_BASE_URL`、`MODEL_NAME` 和 `MODEL_API_KEY` 写入所选环境文件后重启后端。启动脚本以所选文件为准。请勿提交密钥。

未配置 `MODEL_*` 时自动使用确定性规则规划器：仍走同一套工具、SQL 与返回结构，便于离线演示；配置后返回 `engine=model`，模型超时/不可用返回 `degraded=true` 与可识别错误码，普通统计页面不受影响。

> **当前交付状态：真实模型未配置（`/health` 显示 `modelConfigured:false`），真实模型工具调用待验证。**
> 已用 OpenAI-compatible 替身验证协议链路（`evidence/assistant/model_protocol.txt`）和超时降级
>（`model_timeout.txt`）；从库不可用时助手会改用主库上的 `analytics_ro` 列级只读账号
>（`readonly_fallback.txt`），不会回落到 `shop` 写账号。

---

## 6. 实验与证据

[最新实测数据与原始输出](evidence/final/README.md) 按测试场景归档。以下名称对应 `scripts/run-lab.ps1 -Suite` 的参数。

| 验收内容 | 参数 | 核对重点 |
|---|---|---|
| 真实数据与索引 | `baseline`、`index` | 来源、唯一键、执行计划、排序及逐行一致性 |
| 购物车和交易 | `browser`、`transactions` | 响应丢失、并发下单、扣减后回滚 |
| 主从与缓存 | `routing` | 回主、恢复、缓存更新、只读账号 |
| 运营工具 | `assistant` | 规则模式下 20 项检查，含五类榜单独立 SQL 对账 |
| 容器与恢复 | `persistence`、`recovery` | 同卷重启与跨三个 binlog 恢复 |

### 实验 A 关注点

- 同一用户页查询：默认计划与 IGNORE INDEX 对照，保留 `(source,subject_key,event_at,id)` ，核对 `EXPLAIN` / `EXPLAIN ANALYZE`
- 覆盖索引 `SELECT id,event_at` vs 补取 `item_key` 的回表差异
- `DATE(event_at)=?` 与半开区间 `event_at>=? AND event_at<?` 的范围定位差异
- 深 `OFFSET 500000` vs `(event_at,id)` 游标，记录中位耗时、扫描行数、loops

### 实验 B 关注点

- 两个独立连接屏障同步结算最后一件 S1：仅一笔成功
- S2+S3 同时结算：S3 缺货，预检阻止整笔进入扣减，S2 仍为 10；真正写入后的回滚由 `verify_rollback.py` 故障注入证明
- 默认 `READ COMMITTED` + 显式行锁 + 唯一约束
- 统一按商品 ID 升序加锁，降低死锁概率；死锁退出事务后限次重试

### 复制与恢复

- 主库 `server_id=1`，ROW binlog + GTID；从库 `server_id=2`、`read_only=ON`
- `SHOW REPLICA STATUS` 中 IO/SQL 线程均为 Yes，延迟 0
- 恢复容器 `mysql-recovery` 禁用网络，不占用宿主机端口。通过 `docker exec` 恢复全备，按文件顺序重放到误删事务前。三条 LIVE 浏览记录逐键相符，TIANCHI 仍为 1,000,000 行。

---

## 7. 主要接口

统一前缀 `/api/v1`，响应含 `code / message / data / requestId`；时间输入带偏移量 ISO 8601，响应 UTC；金额为两位小数字符串，BIGINT 标识为十进制字符串。

| 角色 | 接口 |
|---|---|
| 公共 | `POST /auth/login`、`GET /health` |
| 买家 | `GET /products`、`GET /products/{id}`、`POST /products/{id}/views`、`GET/POST/PATCH/DELETE /cart...`、`POST /orders`、`GET /orders`、`GET /orders/{id}`、`POST /orders/{id}/cancel` |
| 店员 | `GET /staff/orders`、`GET /staff/orders/{id}`、`POST /staff/orders/{id}/complete`、`GET /staff/inventory`、`POST /staff/restocks`、`GET /staff/inventory/{productId}/movements` |
| 运营 | `GET /ops/overview`、`GET /ops/events`、`GET /ops/imports`、`POST /ops/imports`、`GET /ops/imports/{id}`、`POST /ops/assistant/query` |

错误码：`VALIDATION_ERROR`、`UNAUTHORIZED`、`FORBIDDEN`、`NOT_FOUND`、`STOCK_SHORTAGE`、`VERSION_CONFLICT`、`IDEMPOTENCY_CONFLICT`、`STATUS_CONFLICT`、`PRODUCT_INACTIVE`、`INVALID_CURSOR` 等。

---

## 8. 配置

复制 `.env.example` 为 `.env` 后按需修改。常用变量：

| 变量 | 默认 |
|---|---|
| `MYSQL_ROOT_PASSWORD` | 见本地 `.env`（不要提交实际值） |
| `DB_USER` / `DB_PASSWORD` | 见本地 `.env` |
| `ANALYTICS_DB_USER` / `ANALYTICS_DB_PASSWORD` | 见本地 `.env` |
| `JWT_SECRET` | 演示密钥（生产必须更换） |
| `REPLICA_MAX_LAG_SECONDS` | `5` |
| `PREPARED_DIR` / `MANIFEST_DIR` | `../data/prepared` |
| `MODEL_BASE_URL` / `MODEL_NAME` / `MODEL_API_KEY` | 空（使用规则规划器） |

---

## 9. 测试与验收顺序

在项目根目录打开 PowerShell 7。日常环境与实验环境使用各自的容器和数据卷。以下命令只操作 `daily-shop-lab`。

```powershell
if (-not (Test-Path .env.lab)) { Copy-Item .env.lab.example .env.lab }
python -m pip install -r scripts/requirements.txt
pwsh -NoProfile -File start.ps1 -Mode app -EnvFile .env.lab
```

打开 <http://127.0.0.1:45173>。空卷会自动执行 V001 至 V004。首次使用需按第 4 节生成样本，在实验站点用 ops 发布基线。源码包只带 manifest 与采样脚本，CSV 需自行按来源取得和生成。若已有百万基线，可直接核对。

```powershell
pwsh -NoProfile -File scripts/run-lab.ps1 -Suite baseline
pwsh -NoProfile -File scripts/run-lab.ps1 -Suite index
pwsh -NoProfile -File scripts/run-lab.ps1 -Suite assistant
```

**下列测试会复位实验交易数据、暂停复制或重启容器。** 仅在允许清空实验订单、购物车与 LIVE 事件的情况下运行，期间避免并行操作。`all` 含浏览器测试，需要本机 Chrome，可通过 `CHROME_PATH` 指定路径。`persistence` 单独执行，要求买家 A 购物车为空且抽纸有货。

```powershell
npm.cmd ci --prefix tools
pwsh -NoProfile -File scripts/run-lab.ps1 -Suite all
pwsh -NoProfile -File scripts/run-lab.ps1 -Suite persistence
pwsh -NoProfile -File stop.ps1 -EnvFile .env.lab
```

新结果写入 `evidence/lab-runs/`。单项复测见 [脚本说明](scripts/README.md)。后端测试在 `backend/` 目录执行 `mvn verify`，需要 Docker 可用。

旧数据卷缺少 `cart_add_request` 时，先备份并确认目标主库，检查 V001 至 V003 已就绪，再在主库执行 `db/migrations/V004__cart_add_request.sql`，等待从库同步后重试。启动器不会删除旧卷或自动重配指向其他源的复制通道。

---

## 10. 答辩要点

见 [`docs/design-notes.md`](docs/design-notes.md)：InnoDB/聚簇索引、B+ 树与回表、最左前缀、索引失效、深分页、RC/MVCC、行锁/间隙锁/死锁、redo/undo、binlog 三格式与恢复步骤、主从三线程与延迟、分库分表时机、`@Transactional` 失效场景、Redis 与 AI 工具调用链路。


---

## 11. V1.1 最终修改与多环境运行（2026-12-16）

### 环境隔离
- 日常环境：`COMPOSE_PROJECT_NAME=daily-shop`，端口 3308/3309/6380/8080/5173。
- 隔离实验环境：`.env.lab` + `docker compose --env-file .env.lab -p daily-shop-lab up -d mysql-primary mysql-replica redis`，端口 4308/4309/4379，后端 48080；破坏性验收脚本均要求 `DAILY_SHOP_ENV=lab`，否则在首条写操作前退出。本轮证据在 `evidence/final/`，历史日常证据保留在 `evidence/`。
- 所有实验脚本支持 `MYSQL_PRIMARY_PORT/MYSQL_REPLICA_PORT/INSTANCE_PREFIX/EVIDENCE_DIR`；Docker 端口只绑定 `127.0.0.1`。

### P0 修复要点
- 同买家同键结算：先锁购物车，再单次查询 request_key，消除 MyBatis 一级缓存在等锁后返回旧空值；隔离 HTTP 并发两响应均 200 且同订单号（`evidence/final/p0_fixes.txt`）。
- 加购幂等：新增 `V004__cart_add_request.sql` 辅助表，记录 buyer+requestKey+product+qty；同键同载荷只加一次，同键异载荷 409，合并超 999 返回 409 `CART_QTY_LIMIT`。
- 角色 403 不再残留 ThreadLocal 身份；RequestIdFilter finally 兜底清理。
- 助手 `topCategories` 支持 `type` 绑定参数；购买榜前 3 与独立 SQL 一致：4145813/37、4756105/36、2885642/33；答案标注来源、统计类型、时间窗口。
- 从库路由严格判定：双线程 Yes、延迟已知且 0..5s、健康结果未过期；助手在复制暂停/未知时改走主库 `analytics_ro`。概览缓存返回 `asOf`（生成时间）、`servedAt`（本次响应）、`readPath`（REDIS/DB_REPLICA/DB_PRIMARY）、`originDb`；从不可用恢复时切换缓存代次。
- 健康检查主库 DOWN 返回 HTTP 503；`/health` 显示 mode、replica usable/lastError。
- 启动/停止：`start.ps1 [-Mode dev|app]` 校验端口归属、后端/前端就绪；`stop.ps1` 校验 PID 命令行归属；首次启动生成随机 JWT 密钥。

### 全栈 Compose（app profile）
- `backend/Dockerfile`（Maven 构建 → JRE 运行）、`frontend/Dockerfile`（Node 构建 → Nginx 托管）、`frontend/nginx.conf`（`/api/` 代理 + history fallback）。
- 入口：`docker compose --profile app up -d --build`（或 `.\start.ps1 -Mode app`）。一次性 `mysql-replica-init` 校验 GTID 双线程后退出，backend 依赖其成功，frontend 依赖 backend healthy；样本目录只读挂载 `/data/prepared`。
- 已用独立项目 `daily-shop-app` + 端口 5308/5309/5379/58080/55173 冷启动验证：经 Nginx 登录、发布 100 万基线、下单、刷新 `/staff/orders`、`down` 保留卷后再 `up`，订单与 1,000,000 条仍在（`evidence/lab/compose_fullstack.txt`）。

### 测试

- `mvn verify` 通过 3 项单元测试和 4 项 MySQL Testcontainers 集成测试。详见 [Java 结果](evidence/final/java-verify.txt)。
- 实测 Windows PowerShell 启动脚本、Nginx 登录、浏览器交互、数据库故障恢复及保卷重启。区分实机与模拟的说明见 [本轮验收](evidence/final/README.md)。

### Kubernetes（未实际执行）
- 清单在 `ops/k8s/`（ namespace、ConfigMap/Secret 示例、samples-pvc、mysql-data-pvc、装载 Pod、单库 MySQL、Redis、Recreate 后端/前端 Deployment+Service、可选 Ingress）。
- 当前 `kubectl config current-context` 未设置，仅完成 YAML 静态校验（`ops/k8s/static-check.txt`）；单节点建 Pod/传数/重建持久化验收**未执行**。

### 仍待验证
- 真实大模型工具调用：`modelConfigured:false`，未配置 API Key；规则模式、协议替身、超时降级与只读回退已通过。
- Kubernetes 集群实际部署（无可用 context）。
- 课程设计报告与答辩 PPT 按本次要求未撰写。

## 16. 第二轮改版部分落地（2026-12-19）
- 新增 V008：在架商品收缩为 25 款（原 48 款数据保留，其余 23 款下架），前端图片目录 `frontend/public/images/products25/`。
- 新增购买高峰分析：`GET /ops/purchase-peaks`（北京时间 0–23 时购买分布，服务端补零与并列峰值），`GET /ops/events` 支持 `eventType/itemKey/hour` 与 `totalCount`；前端 `PurchasePeakPanel.vue` 嵌入数据概览，点击柱进入行为明细。
- 新增分析员只读 `GET /ops/categories`；修复数据概览切换后图表节点被销毁、分类接口 403、助手英文缩写与“前三个”中文数量解析、助手时区文案。
- 未完成项：25 款中约 21 款来自 Wikimedia Commons 实拍检索、3 款暂用旧图占位，未达到“25 款全部实拍且逐张核验”；四张店员卡独立路由与逐笔实收页未完全实现；3.2 逐笔实收单列账单、84 笔多状态演示库（daily-shop-demo）未生成；4.4 索引 IGNORE INDEX/隔离副本删建索引实验脚本与原始输出未补；行为类型筛选联动榜单、单日横条图、收藏功能未完成；完整浏览器回归仅覆盖登录/商城/购物车/订单/店员/运营/助手基础检查。

## 17. 本店百万订单改造（进行中，2026-12-21）
- 已将前端/后端分析来源锁定为本店 LIVE（默认近 30 天），移除页面的淘宝来源切换/导入入口；新增 V009 生成批次表、收藏关系及订单/行为/流水批次字段。
- 新增脚本 `scripts/generate_shop_history.py` + `scripts/generate_demo_orders.py`：读取目标库 V008 的 25 款在架商品，固定种子、按天事务、断点续跑生成百万级订单及配套明细/状态历史/流水/行为；独立演示环境 `.env.demo`（daily-shop-demo，端口 5308/5309/5379/58080/55173）。
- 已实测 1 万单试跑成功（10,000 单）；百万全量任务正在后台执行（批次 HIST1-FULL-V1），详见 `logs/generate-full.log`。本轮尚未完成：旧淘宝样本清理、完整前端四卡独立路由/逐笔实收页、本店热门商品排行、全量生成完成后的核验与索引/恢复实验重建、Docker 容器重建验证。模拟数据仅用于课程演示，不代表真实成交。

## 18. 本店百万订单生成与接口（2026-12-21 续）
- 百万生成完成：`daily-shop-demo` 批次 `HIST1-FULL-V1` 1,000,000 单 + `DEMO7-V1` 84 单；实际入库订单 1,000,084（完成 900,056/取消 100,020/待结算 8），订单行 1,400,107，状态历史 2,000,160，扣减流水 1,400,107，取消回补 140,243，购买事件 1,400,107，演示批次行为 612，收藏关系 22。详见 `logs/generate-full.log`。
- 新增店员接口 `/staff/orders/records`（pending/completed/cancelled + day/keyword/分页）与 `/staff/orders/receipts`（逐笔实收 + 日合计/缺收款）；前端新增 `StaffRecordsView.vue` 与 `/staff/orders/:scope` 路由，四张卡跳转独立页面。
- 数据分析锁定本店 LIVE，默认近 30 天；移除页面来源切换/导入页签。
- 说明：模拟数据仅用于课程演示，不代表真实成交；旧淘宝样本清理、4.3 全量分布核验、索引/恢复实验重跑、完整浏览器回归尚未完成。

## 19. 第二轮复核整改（2026-12-21）

- 打包：`scripts/package_source.py` 排除整个 `backups/`、实际 `.env*`（只保留脱敏 `.env.example/.env.lab.example/.env.demo.example`）、缓存/临时/备份后缀；支持 `python scripts/package_source.py --check`；打包后自动重开验包。详见 `docs/evidence-v3/package-check.txt`。
- 数据：新增生成器 v3（`scripts/generate_shop_history.py` / `generate_demo_orders.py`）与 `scripts/verify_v3_sample.py`、`scripts/migrate_legacy_order.py`；修正时间一致性、跨日结转、库存净变动 0、参数冻结、目标守卫、请求摘要共用向量（`tests/fixtures/request_hash_vectors.json`）、旧主键段预留与旧单 24 迁入（`legacy_id_map`）。新样本环境 `daily-shop-v3sample`（5528/5529/58295/55383），旧日常/旧 demo/v2full/试跑卷未动；详见 `docs/evidence-v3/REPORT.md` 与 `sample-validation.txt`。
- 迁移：新增 `V010__legacy_map_and_assistant_reads.sql`、`V011__receipt_and_paging_indexes.sql`；旧卷未自动修改。
- 前端/后端：实收换日/筛选/页码 URL 同步与 matchedAmount、买家/店员/记录真分页、单日横条图、四卡独立明细地址、热门商品图文、助手日期继承/未知商品/多商品/完成销量/高峰工具、旧导入模块下线、缓存键按实际范围；浏览器实测见 `docs/evidence-v3/browser-check.txt` 与 `browser/` 截图。
- 实验：`scripts/experiments_v3.py`（隔离只读副本索引/深分页/高峰，`docs/evidence-v3/experiments.txt`）、`scripts/drill_concurrency_v3.py`（并发/回滚）、`scripts/drill_replication_v3.py`（延迟回主）、`scripts/drill_pitr_v3.py`（binlog 恢复），均仅在全新的隔离/一次性环境执行。
- 未完成：25 款真实照片重做、真实模型调用验证、Kubernetes 实际部署、旧环境切换与旧数据清退（本轮明确不切换/不退役）；详见 `docs/evidence-v3/REPORT.md` 未验证项。
