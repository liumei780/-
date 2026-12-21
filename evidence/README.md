# 证据索引

**优先查看 [本轮验收与复测说明](final/README.md)**。下方保留历史批次结果，不同批次的耗时请分别引用。


答辩时按“现场演示 → 原始输出”的顺序展示。所有文件由 `scripts/`、`ops/` 下脚本生成，可重复执行。

| 目录/文件 | 内容 | 生成方式 |
|---|---|---|
| `concurrency/m2_acceptance.txt` | 种子、pv 幂等、结算重放、逆序重放、缺货预检、两买家并发抢 S1、补货幂等、403、运营接口 | `python -I scripts/verify_m2.py` |
| `concurrency/rollback_fault.txt` | 故障注入：S1/S2 已 UPDATE 扣减、触发器抛错，READ UNCOMMITTED 轮询看到 0/9（不靠固定 sleep），回滚后恢复 1/10 | `python -I scripts/verify_rollback.py` |
| `index/baseline_verification.txt` | 三条核数 SQL、批次对账、时间窗、空标识、event_key 长度、热门用户/类目 | `python -I scripts/verify_baseline.py` |
| `index/index_experiments.txt` | 索引前后 EXPLAIN ANALYZE、覆盖/回表、DATE() vs 范围、OFFSET vs 游标、索引大小、导入耗时 | `python -I scripts/index_experiments.py` |
| `replica/show-replica-status.txt` | 主从 GTID 配置后的 `SHOW REPLICA STATUS` 与表数量 | `bash ops/mysql/setup-replication.sh` |
| `replica/lag_drill.txt` | 暂停 SQL 线程 → 主库写入 → 从库未应用 → 恢复追平 | `bash ops/mysql/lag_drill.sh` |
| `replica/read_routing.txt` | 从库不可用时运营接口 `usedReplica=false` 并读到主库新事件；恢复后 `usedReplica=true` 追平 | `python -I scripts/verify_read_routing.py` |
| `recovery/recovery_drill.txt` | 全备位置、误删前后样本、恢复后 3 行校验、TIANCHI 行数一致 | `bash ops/recovery/recovery_drill.sh` |
| `recovery/replay.sql` | 从备份位置重放到误删事务前的 binlog SQL（约 3KB） | 同上 |
| `recovery/recovery_live.txt` | 可选补证：用 behavior_event 的 3 条 LIVE pv 事件重做 PITR，误删 2 条后恢复 3 条，TIANCHI 仍 1,000,000 | `python -I scripts/recovery_live_drill.py` |
| `recovery/replay-live.sql` | LIVE 补证的重放 SQL（约 4KB） | 同上 |
| `assistant/eval.json` | 12 例问题、工具参数、SQL 基准值、工具 rows、回答、通过率 | `python -I scripts/verify_assistant.py` |
| `assistant/eval.txt` | 上述结果的易读版 | 同上 |
| `assistant/model_protocol.txt` | OpenAI-compatible 替身验证 model→tool→rows→answer 协议（不是真实模型） | 手工/替身服务 |
| `assistant/model_timeout.txt` | 模型超时 2s 返回 `degraded=true MODEL_TIMEOUT`，常规统计仍可用 | 手工/替身服务 |
| `assistant/readonly_fallback.txt` | 从库停止时助手回落主库 `analytics_ro` 列级只读账号，结果 6202 | `python -I scripts/verify_analytics_fallback.py` |

## 关键数字（本机实测）

- TIANCHI 基线：1,000,000 行；有效源行 100,095,231；拒绝 55,576；样本 SHA-256 `25e118…930d5`
- 导入：`read=1,000,000`、`published=1,000,000`、`reject=55,576`、耗时 50s
- 用户页索引：有索引 0.814ms vs 无索引 1939.661ms（约 2384×）
- 覆盖索引（源级 2000 行）：22.512ms vs 回表 23.888ms
- `DATE()`：源级 213.007ms vs 半开区间 0.886ms
- 深分页：OFFSET 500000 为 109.422ms vs 游标 0.879ms（约 124.5×，20 行逐行一致）
- 故障回滚：触发时非事务读看到 S1=0/S2=9（已扣减），异常后恢复 1/10；订单/订单行/历史/流水/buy 均为 0
- 读路由：暂停复制时 `usedReplica=false` 且读到新事件；恢复后 `usedReplica=true`、lag=0
- 助手降级：从库停止时回落主库 `analytics_ro`，结果与基线 6202 一致
- 从库延迟演练：SQL 线程暂停时 `Replica_SQL_Running=No`，恢复后 `Yes`、延迟 0
- PITR（probe）：全备 142MB，重放 4KB binlog，3 行标记全部恢复，TIANCHI 仍为 1,000,000
- PITR（LIVE 补证）：全备 141.7MB，3 条 LIVE pv 行为写入后误删 2 条，恢复到 3 条，TIANCHI 仍为 1,000,000
- 助手：15/15 通过（12 个问题 + 越权 + 空问题 + 常规统计独立可用）；真实模型未配置，待验证


## V1.1 隔离实验环境证据（evidence/lab/）
- `evidence/lab/concurrency/m2_acceptance.txt`：隔离库 M2 回归
- `evidence/lab/concurrency/rollback_fault.txt`：隔离库扣减后回滚
- `evidence/lab/p0_fixes.txt`：同键并发、同键异载荷、取消完结竞争、加购幂等/999、购买榜类型过滤、缓存元数据
- `evidence/lab/replica/read_routing.txt`：暂停复制回主库/恢复回从库
- `evidence/lab/assistant/readonly_fallback.txt`：从库断开助手走主库 analytics_ro
- `evidence/lab/assistant/eval.txt`：助手 15/15
- `evidence/lab/index/baseline_verification.txt`：隔离库百万基线
- `evidence/lab/compose_fullstack.txt`：全栈 Compose 经 Nginx 登录/导入/下单/刷新/重启持久化
- Java 测试：`logs/mvn-verify.log`（5/5）；K8s 静态检查：`ops/k8s/static-check.txt`

- `evidence/lab/b2_cache_recovery.txt`：B2 故障期间不访问、恢复不清缓存自动切换代次实测
- `evidence/v1.1-guard-rejections.txt`：A1 负向守卫拒绝记录
- `evidence/java-tests.txt`：脱敏 Java 测试摘要（上一轮 5/5，本轮修改后未重跑完整 IT）
- `evidence/v1.1-review2.txt`：二次复核三份独立测试的执行结果摘要
