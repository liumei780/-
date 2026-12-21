# 评分对照与交付清单

> 对照《高级数据库技术与应用》期末综合项目评分标准，逐项给出“实现位置 / 现场怎么证明”。

## 一、硬性门槛

| 要求 | 本项目 | 现场证明 |
|---|---|---|
| 3 类角色 / 5+ 业务流程 | BUYER / CLERK / OPS，8 条业务流程 | 三个账号登录，分别走商品-购物车-结算-取消、订单完结-补货-流水、概览-明细-导入-问数据 |
| 核心表 ≥ 10 | 13 张核心表 | `information_schema.tables` / `db/migrations/V001__schema.sql` |
| 核心数据 ≥ 100 万 | TIANCHI 1,000,000 行（真实入库） | `SELECT source,COUNT(*) FROM behavior_event GROUP BY source` |
| Spring Boot + 中间件 | Spring Boot 3.5 + MyBatis + HikariCP + Redis + 主从 | `pom.xml`、`application.yml`、`/api/v1/health`、Redis 缓存命中 |
| 本地可运行 | `start.ps1` / `start.sh` | 空库重建、重启不重复种子 |

## 二、项目效果 30 分

### 业务功能与工程完成度 8 分

- 三端 Vue 3 页面：商品/购物车/订单；订单工作台/库存；概览/明细/导入/问数据
- Spring Boot 分层：Controller(DTO+Validation) → Service(事务) → Mapper(XML)
- 统一响应 `code/message/data/requestId`、JWT、`@RequireRole`、ControllerAdvice
- Redis 概览缓存 60s；主从读写分离；Docker Compose；一键脚本
- 证据：`docs/ui-*.png`、Swagger、`evidence/final/concurrency/m2_acceptance.txt`

### MySQL 核心技术 15 分

| 细项 | 分值 | 实现 | 证据 |
|---|---|---|---|
| 索引设计与 SQL 优化 | 5 | 4 组行为索引、订单/商品/流水索引；默认计划与 IGNORE INDEX 对照；覆盖索引；DATE() 失效；游标深分页 | `evidence/final/index/index_experiments.txt` |
| 事务与并发控制 | 3 | READ COMMITTED + `FOR UPDATE` + 条件扣减 + 唯一约束 + 死锁重试；两买家抢最后一件；S2+S3 缺货预检；触发器故障注入证明扣减后整笔回滚 | `evidence/final/concurrency/m2_acceptance.txt`、`OrderTxService` |
| 主键/外键/约束 | 2 | 自增 BIGINT 聚簇；外键 RESTRICT；UK/CHECK/NOT NULL；订单行快照 | `db/migrations/V001__schema.sql` |
| binlog 恢复 | 3 | ROW binlog + GTID；全备 + `mysqlbinlog` 重放到误删前；隔离实例；LIVE 行为跨三个 binlog 恢复 | `evidence/recovery/recovery_drill.txt`、`evidence/final/recovery/recovery_live.txt` |
| 主从复制/读写分离 | 2 | 一主一从、GTID、只读从库、RoutingDataSource、延迟回落主库 | `evidence/replica/show-replica-status.txt`、`lag_drill.txt` |

### 数据规模与规范性 5 分

- 13 张核心表与 2 张辅助表（behavior_stage、cart_add_request）
- 1,000,000 行天池真实行为；有效源行 100,095,231，拒绝 55,576；固定种子 20261208
- 命名规范、外键/UK/CHECK、manifest、采样脚本、核数 SQL、导入批次对账
- 证据：`evidence/final/index/baseline_verification.txt`、`data/prepared/tianchi-1m-20261208.json`

### 文档与交付 2 分

`README.md`、`docs/architecture.png`、`docs/er-transaction.png`、`docs/er-analytics.png`、`docs/design-notes.md`、`docs/scoring-checklist.md`、Swagger、`.env.example`、依赖清单 `backend/pom.xml` / `frontend/package.json`。

## 三、现场答辩 40 分

### 演示与核验 10 分

建议顺序：

1. 买家 A/B 登录，商品页说明库存 1/10/0
2. 两买家各加购 S1 → 同时结算（脚本 `verify_m2.py` 或手动两个浏览器）
3. 展示：一单成功、一单 409；库存 0；1 条扣减流水；1 条 buy
4. 取消订单 → 库存回 1、1 条回补流水
5. S2+S3 结算 → 409 STOCK_SHORTAGE，S2 仍 10、购物车行保留
6. 店员工作台完结/补货；库存流水
7. 运营概览 → 现场执行 3 条核数 SQL；明细游标翻页
8. `EXPLAIN ANALYZE` 索引前后/深分页
9. `SHOW REPLICA STATUS`、暂停 SQL 线程演示延迟
10. 恢复演练结果与恢复实例 3 行标记
11. 问数据：12 月 1 日加购次数 → 展示 tool/filters/rows 与 SQL 对账

### 技术问答 20 分

见 `docs/design-notes.md` 的 13 组主题；每题都能落到本项目的表/索引/SQL/代码/证据。

### 设计与难点 10 分

- 难点 1：结算幂等与并发抢库存 → 请求摘要、购物车锁、商品 ID 顺序锁、条件扣减、唯一键兜底、死锁重试
- 难点 2：百万行导入与防重 → manifest 白名单、SHA-256、暂存表、单事务发布、批次键幂等
- 难点 3：主从读写分离与延迟 → RoutingDataSource、`@ReadOnly`、延迟阈值回落主库、Redis 缓存绕过
- 难点 4：AI 工具调用防幻觉 → 三工具白名单、参数校验、只读账号、rows 对账

## 四、AI 加分项（最多 +5）

| 方向 | 本项目 | 分值判断 |
|---|---|---|
| Agent/工具调用 +2 | 自然语言 → 三工具 → 只读 SQL → rows → 回答；最多 2 次调用、30s 超时 | 调用链与替身协议证据完整；**真实模型待验证**，配置后再主张 +2 |
| 数据+大模型业务落地 +1 | 运营“问数据”入口，规则模式 20 项检查，含五类榜单 SQL 对账，模型不可用降级 | 可争取 +1 |
| RAG +2 | 未实现向量检索 | 不主张 |

> 当前交付状态：`/health` 为 `modelConfigured:false`，**真实模型工具调用待验证**。配置 `.env` 的 `MODEL_BASE_URL/MODEL_NAME/MODEL_API_KEY` 后重启即可；未配置时规则规划器仍走同一工具链。
> `evidence/assistant/model_protocol.txt` 是 OpenAI-compatible 替身，仅验证协议；答辩前必须换成真实模型再跑一次并保存截图，才能主张 AI 加分。

## 五、材料清单

- [x] 源码：`backend/`、`frontend/`
- [x] 数据库：`db/migrations/V001__schema.sql`、`V002__demo_seed.sql`、`V003__grants.sql`、`V004__cart_add_request.sql`
- [x] 数据：`scripts/sample_tianchi.py`、manifest、`scripts/verify_baseline.py`
- [x] 统计/实验 SQL：`scripts/index_experiments.py`、`ops/` 下脚本
- [x] 架构图 / ER 图：`docs/*.png`、`docs/*.mmd`
- [x] README / 运行说明 / 依赖清单
- [x] 证据：`evidence/README.md` 索引
- [ ] 真实模型截图（当前 `modelConfigured:false`，待配置；拿到 AI 加分前必须补）
- [x] 扣减后故障回滚（`evidence/final/concurrency/rollback_fault.txt`）
- [x] 从库不可用读路由（`evidence/final/replica/read_routing.txt`）
- [x] 主库只读降级账号（`evidence/final/assistant/readonly_fallback.txt`）
- [ ] 课程设计报告（按老师模板另行撰写）
