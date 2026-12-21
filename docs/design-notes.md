# 设计要点与答辩速查

> 面向现场答辩：每条都对应本项目的表、SQL、代码或 `evidence/` 原始输出。先讲“用在哪”，再讲“为什么”。

## 1. 为什么选 InnoDB

- 事务与行锁：结算需要 `SELECT ... FOR UPDATE`、条件扣减、失败整笔回滚；MyISAM 只有表锁且无事务。
- 崩溃恢复：redo log + undo log 保证已提交不丢、未提交回滚。
- MVCC：读写不互相阻塞，运营统计读从库不影响交易写主库。
- 外键与 CHECK：本项目用外键表达订单行/流水/事件引用，用 CHECK 限制状态、数量、来源与批次关系。
- 聚簇索引：订单、行为事件以递增 BIGINT 主键聚簇，二级索引叶子存主键值，减少索引膨胀并利于范围扫描。

## 2. 索引设计与最左前缀

核心索引：

| 索引 | 列 | 用途 |
|---|---|---|
| `uk_behavior_source_event` | `(source,event_key)` | 行为幂等/防重 |
| `idx_behavior_user_time` | `(source,subject_key,event_at,id)` | 用户行为页：等值 source+subject，范围 event_at，排序 event_at,id |
| `idx_behavior_category_time` | `(source,category_key,event_at,id)` | 类目时间筛选 |
| `idx_behavior_source_time` | `(source,event_at,id)` | 来源时间列表/游标深分页 |
| `idx_behavior_type_time` | `(source,event_type,event_at)` | 按类型统计趋势 |
| `idx_order_buyer_created` | `(buyer_id,created_at,id)` | 我的订单倒序 |
| `idx_order_status_created` | `(status,created_at,id)` | 店员工作台按状态+时间 |
| `idx_product_category_active` | `(category_id,active,id)` | 类目商品列表 |
| `idx_movement_product` | `(product_id,id)` | 库存流水 |
| `uk_order_buyer_request` | `(buyer_id,request_key)` | 订单幂等 |

最左前缀例子：`WHERE source=? AND subject_key=? AND event_at>=? AND event_at<? ORDER BY event_at DESC,id DESC` 可完整使用 `(source,subject_key,event_at,id)`；若只给 `event_at` 而不给 `source/subject_key`，该索引无法定位（缺左前缀），会走 `idx_behavior_source_time` 或全表。

## 3. 聚簇索引、回表、覆盖索引

- InnoDB 主键索引叶子页存整行；二级索引叶子存“索引列 + 主键”。
- `SELECT id,event_at` 只读 `(source,subject_key,event_at,id)` 索引即可返回，是覆盖索引，避免回表。
- `SELECT id,event_at,item_key` 需要按主键回聚簇索引取 `item_key`，`EXPLAIN` 中 `Using index` 消失，实际耗时增加。
- 本项目实验：`scripts/index_experiments.py` 输出覆盖 vs 回表的 `EXPLAIN` 与中位耗时，见 `evidence/index/index_experiments.txt`。

## 4. 索引失效与 DATE()

- `DATE(event_at)=?` 对索引列做函数运算，无法用 `event_at` 做范围定位；前置等值列 `source/subject_key` 仍可能被用到，但时间部分退化为过滤。
- 改为半开区间 `event_at >= ? AND event_at < ?`，可做范围扫描；左闭右开也避免边界重复统计。
- 其他失效场景：`LIKE '%x'` 前导通配、隐式类型转换（字符串列与数字比较）、`OR` 混用非索引列、对索引列运算、选择性过低。
- 本项目所有时间参数均绑定为 `LocalDateTime`，不拼字符串；排序字段白名单；SQL 全在 Mapper XML 中绑定参数。
- 故障注入证据：在 `stock_movement` 上加临时触发器，S1/S2 都已 `UPDATE` 扣减后 `SLEEP(5)` 再 `SIGNAL 45000`；另一个连接用 `READ UNCOMMITTED` 看到未提交库存 `S1=0/S2=9`，异常后恢复 `1/10`，订单/行/历史/流水/buy 全为 0（`evidence/concurrency/rollback_fault.txt`）。这证明的不只是预检，而是真实写入后的整笔回滚。

## 5. 深分页

- `LIMIT 500000,20` 需要扫描并丢弃 50 万行，越翻越慢。
- 游标分页：以上一页最后一行 `(event_at,id)` 为锚点；实验中对齐 `OFFSET 500000` 时必须取 `OFFSET 499999` 的前一行作锚点，并断言两种写法的 20 行 `(id,event_at)` 完全一致（脚本已断言）：
  `WHERE source=? AND (event_at < ? OR (event_at = ? AND id < ?)) ORDER BY event_at DESC,id DESC LIMIT 20`
- 复合索引 `(source,event_at,id)` 直接定位到锚点后取 20 行；`id` 作为同秒并列的稳定次序。
- 实验中位耗时与扫描行数见 `evidence/index/index_experiments.txt`；接口 `GET /ops/events` 返回 `nextCursor`（base64 编码 `epochMilli|id`）。

## 6. 事务、隔离级别与并发

- 结算使用 `READ COMMITTED` + 显式锁 + 唯一约束，而不是只依赖默认 RR：
  - RC 每次普通一致性读建立新快照，能看到其他事务已提交的库存变化；配合 `SELECT ... FOR UPDATE` 当前读保证“读到最新再判断”。
  - 行锁持有到事务结束；两个买家抢最后一件时，后到者在 `inventory` 行锁上等待，拿到锁后条件更新 `available>=qty` 影响行数为 0，返回 409。
  - 唯一键 `uk_order_buyer_request` 兜底重复提交；冲突后在新事务读取已提交订单。
- 为什么不用 RR：RR 下普通 SELECT 的快照可能看不到并发已提交的订单/库存；当前读虽可绕过，但 RC 语义更直观，减少间隙锁范围。代价是同一事务内两次普通读可能不同，本项目在关键判断处都用当前读（`FOR UPDATE`）或条件更新。
- MVCC：undo 版本链 + ReadView；RC 每次语句生成 ReadView，RR 事务首次读生成并复用。`SELECT ... FOR UPDATE` 是当前读，读最新版本并加锁。
- 幻读：RC 下可能出现；本项目用唯一约束 + 行锁 + 条件更新防止重复扣减/重复订单，而不是依赖间隙锁。RR 下 InnoDB 用 next-key lock 解决当前读幻读。
- 死锁：统一按商品 ID 升序锁商品与库存；买家购物车先锁；死锁异常退出原事务，`DeadlockRetry` 限次退避重试整个幂等请求（`OrderService` / `StockService`）。`@Transactional` 方法在被代理调用时才生效，因此拆出 `OrderTxService`、`StockTxService`，避免自调用失效。

## 7. redo / undo / binlog

- redo log：物理页修改，WAL，崩溃后重放，保证已提交事务的持久性。
- undo log：逻辑反向操作 + MVCC 版本链，保证回滚与一致性读。
- binlog：Server 层逻辑日志，归档/复制/恢复；本项目主库 `binlog_format=ROW`，记录行变更，配合 GTID。
- 三种格式：STATEMENT（日志小，部分函数不安全）、ROW（行级、可读性差但安全，复制/恢复首选）、MIXED（按语句选择）。
- 时间点恢复步骤（已实测，见 `ops/recovery/recovery_drill.sh`）：
  1. `mysqldump --single-transaction --source-data=2 --set-gtid-purged=OFF` 全备，记录 binlog 文件与位置；
  2. 备份后产生应保留的修改，记录待误删批次计数与样本；
  3. 误删后，在隔离实例恢复全备；
  4. 复制 binlog，`mysqlbinlog --start-position --stop-position --skip-gtids` 重放到误删事务之前；
  5. 校验保留修改存在、误删未生效、基线行数一致。
- 不可只重新导入 CSV：那只能恢复历史基线，不能恢复备份后的本地订单/库存/流水。
- 本项目已做两次隔离实例演练：`recovery_probe` 标记表（3 行，误删 2 行）+ LIVE 行为补证（3 条 pv，误删 2 条，恢复 3 条，TIANCHI 仍 1,000,000）。

## 8. 主从复制与读写分离

- 三线程：
  - 主库 dump thread：读取 binlog 发送给从库；
  - 从库 IO thread：接收并写 relay log；
  - 从库 SQL thread：重放 relay log。
- GTID：每个事务有全局唯一 GTID，`SOURCE_AUTO_POSITION=1` 自动定位，避免手工维护 file/pos。
- 本项目：主库 `server_id=1`、ROW binlog、GTID；从库 `server_id=2`、`read_only=ON`；专用 `repl` 账号。
- 延迟来源：大事务（如 100 万行单事务发布）、从库单线程回放、锁等待、网络。缓解：分批提交、并行复制、读写分离、延迟监控。
- 读写分离：`RoutingDataSource` 按 `@ReadOnly` 路由；从库不可用或 `Seconds_Behind_Source>5` 回落主库；事务内强制主库；运营概览缓存 60s，积压时绕过缓存。
- 本项目从库实测：`Replica_IO_Running=Yes`、`Replica_SQL_Running=Yes`、延迟 0；100 万行发布时延迟一度到约 59s。
- 读路由实测：暂停从库 SQL 线程后，运营接口返回 `replica.usedReplica=false` 且能读到主库刚写入的 LIVE 事件；恢复线程后 `usedReplica=true`、lag=0（`evidence/replica/read_routing.txt`）。

## 9. 主键 / 外键 / 约束

- 主键：自增 BIGINT，顺序写入减少页分裂，二级索引存主键宽度小；订单/事件按时间查询另建索引。UUID 作业务幂等键/请求键，不作聚簇主键。
- 外键：本项目保留外键（课程要求、数据完整性），并统一 `RESTRICT`，主数据停用/下架保留历史；互联网高并发场景常去掉外键由应用保证，这是性能与完整性的取舍。
- 唯一约束：账号、SKU、类目 code、购物车行、订单行、状态历史、流水 op_key、订单 request_key、行为 event_key。
- CHECK：价格/金额非负、数量为正、库存非负、状态/来源/行为枚举、TIANCHI 必须有批次而 LIVE 必须为空。
- 快照：`order_item` 保存 SKU、名称、成交单价，历史订单不受商品改价/下架影响。
- 反范式：订单行快照、行为表冗余 category_key；统计不跨库 join 商品目录。

## 10. Redis 与 Spring Boot

- Redis 用于运营概览短时缓存（60s），键含 source/from/to/topK，页面显示 `asOf`；复制延迟超阈值跳过缓存回主库。Redis 故障时降级直查数据库，不影响交易。
- HikariCP：主库连接池 16、从库 8、analytics 4；只读从库连接 `read-only=true`。
- MyBatis：Mapper XML 绑定参数；`map-underscore-to-camel-case`；默认语句超时 30s，百万行发布语句单独 `timeout=600`（实测 50s）。
- `@Transactional` 失效常见原因：自调用、非 public、异常被吞、异常类型不在 rollbackFor、事务方法被同类调用、数据库引擎不支持事务、多数据源未正确绑定事务管理器。本项目通过独立 TxService Bean 调用、`rollbackFor=Exception.class`、明确隔离级别避免。
- JWT：登录签发，拦截器验签并校验角色；资源归属在 Service 再校验；BCrypt 只存摘要。

## 11. AI 助手（加分项）

- 调用链：`POST /ops/assistant/query` → OPS 权限 → 模型（OpenAI-compatible tools）→ JSON Schema/白名单校验 → 三个只读工具 → `analytics_ro` 绑定参数 SQL → 聚合 rows 回传模型 → 中文回答。
- 防幻觉：模型不接触数据库连接，不能生成任意 SQL；只能选三个工具并给参数；数字必须来自工具 rows；后端校验 source/type/时间窗/topK；回答与 rows 一起返回，前端表格直接展示。
- 只读账号：正常走从库 `analytics_ro`；从库不可用时回落**主库上的 `analytics_ro`**（列级 SELECT），不会改用 `shop` 写账号（`evidence/assistant/readonly_fallback.txt`）。
- 真实模型当前未配置，`/health` 为 `modelConfigured:false`；已用 OpenAI-compatible 替身验证协议和超时降级，真实模型调用待答辩前配置。
- 工具：`countByType`、`trendByDay`（北京时间自然日补零）、`topCategories`（次数降序、类目升序）。
- 降级：未配置模型用确定性规则规划器；模型超时/不可用返回 `degraded=true` 和错误码，常规统计页面独立可用。
- 对账：`scripts/verify_assistant.py` 对每个问题执行相同口径的基准 SQL，比较 tool rows，输出 `evidence/assistant/eval.json`。

## 12. 如果数据量再涨 10 倍

- 先定位瓶颈：行为表写入/索引维护、深分页、统计聚合、从库延迟。
- 行为表按时间分区（月/周）或归档冷数据；只保留热窗口索引；统计走预聚合/物化表。
- 订单表按买家哈希或时间分库分表；当前单店单仓不需要，分片会破坏跨买家库存的强一致，需引入库存服务/分布式事务。
- 读写分离 + 多从库；缓存热点概览；批量导入改为分区切换/影子表。
- 监控：慢查询、`SHOW REPLICA STATUS`、连接池、Buffer Pool 命中率、锁等待。

## 13. 现场可演示命令

```bash
# 基线核数
docker exec -i daily-shop-mysql-primary mysql -uroot -pCHANGE_ME_BEFORE_USE -e \
 "SELECT source,COUNT(*) FROM daily_shop.behavior_event GROUP BY source;"

# 复制状态
docker exec -i daily-shop-mysql-replica mysql -uroot -pCHANGE_ME_BEFORE_USE -e "SHOW REPLICA STATUS\G"

# 执行计划
docker exec -i daily-shop-mysql-primary mysql -uroot -pCHANGE_ME_BEFORE_USE daily_shop -e \
 "EXPLAIN ANALYZE SELECT id,event_at FROM behavior_event WHERE source='TIANCHI' AND subject_key='518484' ORDER BY event_at DESC,id DESC LIMIT 20;"

# 交易验收
python -I scripts/verify_m2.py
```
