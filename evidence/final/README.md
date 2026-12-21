# 日常优选｜2026-12-16 验收记录

本页用于开发交接与答辩复核。测试命令见 [项目运行说明第 9 节](../../README.md) 和 [脚本说明](../../scripts/README.md)。课程正式报告需另按老师模板撰写。

## 实际运行结果

本轮写入、故障注入与恢复演练使用独立 Compose 项目 `daily-shop-lab`。Java 集成测试另用 Testcontainers。日常数据库仅核对状态。

| 场景 | 可复核的结果 | 原始输出 |
|---|---|---|
| 后端 | Maven 3 项单元测试、4 项 MySQL 集成测试全部通过，零跳过。包含请求结束后线程上下文、鉴权、并发及异常处理 | [Java](java-verify.txt) |
| 全栈启动与开发模式 | app 通过 Nginx 登录，dev 通过 Vite 代理核实后端实例。停止后开发端口释放 | [Compose](app.txt) · [开发模式](dev.txt) |
| 数据卷 | PowerShell 停启前后主库 UUID 相同。订单 53 仍为 PENDING，金额 9.90，历史行数未变。验收结束复位交易数据 | [保卷重启](persistence.txt) |
| 购物车交互 | 无头 Chrome 实测快速加购响应丢失后重试复用同一请求键、改量请求丢失、改量响应丢失、慢请求期间禁止结算 | [浏览器](browser.txt) · [组件逻辑](cart-logic.txt) |
| 交易一致性 | 两人抢最后一件，仅一人成功。取消与完结竞争 8 轮均只有一个终态。S2+S3 缺货在扣减前返回 409 | [并发](concurrency/m2_acceptance.txt) · [幂等与竞争](p0_fixes.txt) |
| 扣减后回滚 | 另一连接观察到事务内余额 0、9。注入异常后恢复 1、10，购物车保留两行，订单和扣减流水均为零 | [故障注入](concurrency/rollback_fault.txt) |
| 数据规模 | TIANCHI 行数和不同 event_key 均为 1,000,000。淘宝历史行为仅供性能实验和历史统计，店内订单由演示店结算创建 | [核数 SQL](index/baseline_verification.txt) |
| 从库与 Redis | 暂停复制时运营查询回主库。恢复后不手动清缓存，概览先读已追平的从库，再命中 Redis | [路由](replica/read_routing.txt) · [缓存](b2_cache_recovery.txt) |
| 运营工具 | 规则模式 20/20。按北京时间 2017-12-01 核对浏览、收藏、加购、购买、全部行为五组类目榜单。停从库后，用请求 ID 关联工具执行连接，核实 CURRENT_USER() 为 analytics_ro@%，UUID 匹配实验主库 | [问答](assistant/eval.txt) · [连接核对](assistant/readonly_fallback.txt) |
| 时间点恢复 | 三条 LIVE 分别位于 000005、000006、000007。误删两条后剩一条。隔离实例恢复全备时为零，顺序重放至误删前恢复三条，事件键逐一相符，百万历史行仍在 | [恢复记录](recovery/recovery_live.txt) · [重放 SQL 片段](recovery/replay-live.sql) |

## 性能对照

[执行计划与耗时](index/index_experiments.txt) 同时记录了结果一致性与本机中位耗时。课堂展示应结合扫描行数、排序和回表解释差异。换机器复跑时无需得到相同毫秒数。

| 对照 | 本机中位耗时 | 限定条件 |
|---|---|---|
| 默认计划 / IGNORE INDEX | 1.718 / 1940.819 ms | 两侧 19 行一致。默认实验保留物理索引 |
| DATE() / 半开时间区间 | 219.459 / 1.431 ms | 数据源范围统计。单用户只有少数行，收益小得多 |
| OFFSET 500000 / 游标 | 111.526 / 1.212 ms | 20 行顺序和值一致。游标已知上一页末行，不包含随机跳页时取得锚点的成本 |

## 测试边界

- [启动策略](start-policy.txt)、[停止策略](stop-policy.txt)、[复制初始化策略](replication-policy.txt) 用模拟输入验证异常分支。正常启动、保卷重启、暂停复制和从库停机另有上表的实机记录。错误源、旧卷缺表等未在真实故障集群逐项重建。
- [环境参数](guard.txt) 和 [容器挂载、指纹及日志序列](topology.txt) 为离线测试。执行写入脚本时另行检查实际映射、卷及后端连接的主库。恢复实例禁用网络，使用容器内命令恢复。
- [Kubernetes](../../ops/k8s/static-check.txt) 只核查清单，未实部署 Pod、装载数据或重建 PVC。主从实验基于 Compose，Kubernetes 方案为单库。
- 真实模型未配置。规则工具对账和早期协议替身结果不能证明真实模型的问答或工具选择能力。
