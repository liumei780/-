# 脚本说明

所有脚本从**项目根目录**执行；Python 建议加 `-I`，避免从当前目录加载第三方同名模块。

首次运行先安装依赖：

```bash
python -m pip install -r scripts/requirements.txt
```

依赖：`requests`（HTTP）、`PyMySQL`（SQL 核验）、`cryptography`（MySQL 8 caching_sha2 认证）。

| 脚本 | 作用 | 前置 |
|---|---|---|
| `sample_tianchi.py` | 流式校验 + 蓄水池抽样 1,000,000 行（种子 20261208），生成样本与 manifest | `data/raw/UserBehavior.csv` |
| `verify_m2.py` | M2 交易闭环、幂等、缺货预检、并发抢库存、补货幂等、越权；结束复位演示状态 | 后端 48080、MySQL 4308 |
| `verify_rollback.py` | 故障注入：S1/S2 已扣减后触发器抛错，用 READ UNCOMMITTED 观察现场并验证整笔回滚 | 后端 48080、MySQL root |
| `verify_read_routing.py` | 暂停从库 SQL 线程，验证运营接口回落主库、恢复后回从库 | 主从容器、后端 48080 |
| `verify_analytics_fallback.py` | 停止从库，验证 AI 工具回落主库 `analytics_ro` 只读账号 | Docker、后端 48080 |
| `recovery_live_drill.py` | 用 3 条 LIVE pv 行为跨三个 binlog在隔离实例重做 binlog PITR | Docker、后端 48080、基线 |
| `verify_baseline.py` | 三条核数 SQL、批次对账、窗口/空值/event_key 检查、热门用户/类目 | 100 万基线已导入 |
| `index_experiments.py` | 索引前后 `EXPLAIN ANALYZE`、覆盖/回表、DATE() 失效、OFFSET vs 游标、索引大小 | 100 万基线；默认 IGNORE INDEX，无需 DDL |
| `verify_assistant.py` | AI 助手 20 项检查，含五组榜单的独立 SQL 对账、越权与空问题 | 基线、OPS 账号 |
| `mock_model_server.py` | OpenAI-compatible 模型替身（仅协议测试，不是真实模型） | 可选 |
| `lab_reset.sql` | 仅供 lab 守卫调用的复位 SQL（含 cart_add_request），禁止直接对日常库执行 | lab_guard.py |

## 典型顺序

先按 [项目说明第 9 节](../README.md) 启动实验环境的 app 模式并在实验站点发布基线。统一入口读取 `.env.lab`，核实实例、实际端口、卷和主库身份。直接运行 Python 文件不会自动导入该配置。

```powershell
pwsh -NoProfile -File scripts/run-lab.ps1 -Suite baseline
```

- `baseline`、`index`、`assistant` 分别检查百万基线、索引、运营工具。模型设置由后端环境文件决定。
- 以下组只在可复位的实验库运行。`transactions` 覆盖并发、幂等、故障注入。`routing` 会暂停复制并停止、恢复从库。`recovery` 会轮转日志、误删实验事件并在无网络的独立容器恢复。
- `browser` 需要在 tools 安装依赖并能启动 Chrome。`all` 依次执行上面六组和浏览器测试。`persistence` 另行重启全栈验收订单，`reset` 单独复位实验交易数据。
- 默认输出 `evidence/lab-runs/`，可通过 `-EvidenceDir` 调整。[本轮记录](../evidence/final/README.md) 保持独立。
- 离线检查清单运行 `python -I -B tests/check-k8s.py`，需要 PyYAML。

## V1.1 隔离实验与新增脚本
- `verify_p0_fixes.py`：同键并发/异载荷、取消完结竞争、加购幂等与 999 上限、购买榜类型过滤、缓存元数据
- `lab_reset.sh`：经 `lab_guard.sh` 校验身份/端口/容器标签后执行 `lab_reset.sql`，无日常容器默认值
- 破坏性脚本（M2/回滚/读路由/助手回退/索引实验/恢复演练）均内置 `DAILY_SHOP_ENV=lab` 守卫；证据输出到 `EVIDENCE_DIR`（建议 `evidence/lab`）。
- 配置映射：`MYSQL_PRIMARY_PORT/MYSQL_REPLICA_PORT/REDIS_PORT/SERVER_PORT/INSTANCE_PREFIX` 统一生效；实验环境模板 `.env.lab.example`。
- 全栈：`docker compose --profile app up -d --build`；开发：`start.ps1` / `bash start.sh dev`；全栈：`start.ps1 -Mode app` / `bash start.sh app`。
