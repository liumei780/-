# 历次开发记录（归档）

下文保留当时的测试条件与待办。当前入口、端口及结果请参见 [本轮验收](../evidence/final/README.md)。

## 12. 复审整改（2026-12-16 第二轮）
- **A1**：`scripts/lab_guard.py` 在写操作前只读校验 `DAILY_SHOP_ENV=lab`、Compose 项目/容器标签、端口非日常端口、API 返回 `instanceId=daily-shop-lab` 以及 API 连接库 `server_uuid` 与实验容器内一致；拒绝证据 `evidence/v1.1-guard-rejections.txt`（日常库仍 1,000,000 / 0 订单）。复位入口改为 `scripts/lab_reset.sh`（仅 lab），复位包含 `cart_add_request`。
- **A2/A3**：`start.ps1` app 模式补 `--profile app`，用 `compose ps -q` 取容器 ID 校验健康与初始化退出码，并验证 Nginx 首页、`/api/v1/health`、登录；`stop.ps1` 仅按项目路径/daily-shop 校验 PID，不再放行通用 vite/spring-boot 字样；PowerShell 5.1 JWT 密钥字节生成兼容。
- **B2**：ReplicaHealth 增加转换代次；AnalyticsService 按实际固定路由、从库连接失败回主库重试一次，恢复转换自动切换缓存代次；Redis 代次失败使用本地代次。
- **B3（部分）**：购物车改量未确认时禁用结算，失败回读服务端并禁用至同步成功。ShopView 快速加购键复用与完整浏览器故障测试未执行。
- **B4**：K8s 拆分 `mysql-root-secret` / `app-secret`，应用密码与 V003 一致；CORS 改为明确 18080 来源；liveness 使用 `/api/v1/health/live`，readiness 使用 `/api/v1/health`。
- **B5（部分）**：新增 `/health/live`；`evidence/java-tests.txt` 归档脱敏摘要；`verify_assistant.py` 四类型及全部类型榜单基准、`verify_analytics_fallback` CURRENT_USER/server_uuid、Java 同线程上下文断言未全部补测（见最终说明）。
- **B6**：源码包白名单 `.env.lab.example`，排除 `__pycache__`/`.pyc`/备份/原始 binlog；requirements 增加 `tzdata`。
- **未执行**：K8s 实际集群部署（无 context）、真实模型（无 Key）、复审后完整 `mvn verify`（上轮 5/5，修改后仅单测/编译/前端构建）、B2 自动失效关键反例、C 组跨 binlog 扩展与 lab 索引重跑。


## 13. 第二轮整改后实测补记（2026-12-16）
- 隔离守卫正向回归（`evidence/lab/`）：M2、故障回滚、读路由、助手只读回退、助手 15/15、基线核验、lab 索引实验（物理删建在 lab）全部通过；`verify_b2_cache_recovery.py` 关键反例通过：预暖 LIVE 缓存→暂停复制→期间不访问概览→恢复不清 Redis→同一概览自动切换代次并包含故障期新事件（`evidence/lab/b2_cache_recovery.txt`）。
- 负向守卫（`evidence/v1.1-guard-rejections.txt`）：仅设 lab 标记、混入日常端口均在写操作前 exit 2；日常库核对 1,000,000/0 订单。
- 本轮未新增/未完成：B1 三条复制初始化脚本严格门槛与旧卷升级；B3 浏览器断网/慢请求端到端（仅静态修复+前端构建）；B5 助手四类型榜单基准、`CURRENT_USER/server_uuid` 实测、Java 同线程上下文断言及修改后完整 `mvn verify`；C2 跨 3 个 binlog 恢复；K8s 集群实测（无 context，kind 下载/本地节点镜像受限）；真实模型未配置。
- 源码包已排除 `tools/bin`、`__pycache__`、`.pyc`、`.env.lab` 等。


## 14. 二次复核整改（2026-12-16）
- 守卫：``lab_guard.py`` 实际为 `scripts/lab_guard.py`，严格校验 loopback DB_HOST、实验端口固定 4308/4309/4379/48080、恢复端口 4310、项目/容器标签、API instanceId 与 MySQL server_uuid；随附 `check_guard.py` 10 组用例全部按预期（正常 ACCEPT，9 组异常 REFUSE exit 2）。`verify_read_routing.py`/`verify_p0_fixes.py` 移除 FLUSHDB，只扫描删除 `ops:overview:*` 键；`reset_demo.sql` 移为 `scripts/lab_reset.sql` 并补 `cart_add_request`，仅由 lab_reset.sh 调用；复位函数补 `cart_add_request`；`index_experiments.py` 删建索引加 finally 恢复；`lag_drill.sh` 加 EXIT trap 恢复 SQL 线程。
- 缓存与路由：Redis 代次递增失败标记 `generationSyncPending`，在 Redis 确认递增前持续绕过旧缓存；路由层记录实际选择的库，概览/明细按实际连接填 `originDb/readPath`，仅从库路径异常时回主库重试一次。
- 前端：`ShopView` 快速加购按商品保留未确认 requestKey，成功才清除；`CartView` 改量未确认/回读失败禁用结算。随附 `check_cart.cjs` 通过。
- Java 随附 `LocalReviewTest` 已加入测试并 passed（与 ReplicaHealthPolicyTest 一起 2/2）。
- 证据：`evidence/v1.1-review2.txt`。
- 仍待处理：B1 三路径复制初始化严格门槛/旧卷升级、B5 助手五类榜单基准与真实只读连接证明、C2 跨 3 binlog、start/stop 故障模拟、K8s 集群（无 context）、真实模型；最新改动后未重跑完整 mvn verify 与 lab 端到端。


## 15. 第三次复核整改（2026-12-16）
- 统一 Shell 守卫 `scripts/lab_guard.sh`（无默认值，逐项校验身份/端口/容器标签/API），lab_reset.sh、lag_drill.sh、recovery_drill.sh 接入；离线拒绝记录 `evidence/v1.1-shell-guard.txt`。
- `stop.ps1` 读取 start.ps1 写入的结构化 PID/startTime/root 记录，校验项目绝对路径、创建时间、命令行归属，无法确认拒绝终止；`start.ps1` 支持 `-EnvFile`，显式 `--profile app`、Compose ps -q、初始化退出码与 Nginx `instanceId` 精确匹配。
- `PrimaryRetryReviewTest` 修复：仅实际路由为从库的连接异常才回主重试一次，主库错误直接上抛；退出清理 ACTUAL。`mvn verify` 3 个单测 + 4 个 Testcontainers IT 全通过。
- Bash/容器/PowerShell 复制初始化脚本统一严格检查双线程、已知延迟 0–5、错误字段与 `behavior_event/cart_add_request` 表，健康实例跳过重配。
- `start.sh app .env.fulltest` 经修正脚本实测全栈启动与保卷重启（订单与百万行保留），证据 `evidence/lab/fullstack_startscript.txt`。
- 未执行：K8s 集群、真实模型、跨 3 binlog、IGNORE INDEX 查询级对照、助手五类榜单基准/实际只读账号证明、浏览器交互实测。
