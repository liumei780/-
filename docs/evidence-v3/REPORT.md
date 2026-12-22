# 第二轮复核整改结果（2026-12-21）

本文件记录实际执行结果、环境、命令、代码位置、原始证据与未验证项；不把模拟经营数据描述为真实顾客成交，不写入正式课程报告。

## 环境与数据保护

- 旧日常 `daily-shop`（3308/3309）仅只读访问；旧订单 `id=24` 仍为 `buyer_id=1, COMPLETED, settled_at/settled_by/settled_amount=NULL`，原备份 `backups/daily-shop-20261221.sql`（SHA-256 `b34c56672d4e64b8034db70731558b6ba56f952e7d80837df47dcac5c0519588`）未改动；未清库、未删卷、未改旧账号时间。
- 旧 `daily-shop-demo`、`daily-shop-v2full`、试跑卷全部保留不动；未切换日常服务、未退役旧数据。
- 本轮新建最终隔离样本环境 `daily-shop-v3sample`（主 5528/从 5529/Redis 5539/后端 58295/前端 55383），前端地址 http://127.0.0.1:55383 。
- 仅用于写入/故障/PITR 演练的一次性隔离环境 `daily-shop-v3drill2`（5608/5609/58315/55403）独立于最终样本；演练后已停止，卷保留。

## 通过项

### 1. 打包保护（Pass）
- 代码：`scripts/package_source.py`（新增 `--check`，整目录排除 `backups/`、实际 `.env*`（仅允许 `.env.example`/`.env.lab.example`/`.env.demo.example`）、临时/缓存/备份后缀；打包后再次打开验包，检查关键交付文件与正式迁移）。
- 证据：`docs/evidence-v3/package-check.txt`（清单校验、源码包内 file 数、无 backups、无实际 env、包含 V010/V011/生成器/向量文件）。
- 修复 `.env.example`、`.env.lab.example` 中默认口令为占位符，新增脱敏 `.env.demo.example`。

### 2. 生成器 v3 与 10,000 单试跑（Pass）
- 代码：`scripts/generate_shop_history.py`、`scripts/generate_demo_orders.py`。
- 修复：目标守卫（`DAILY_SHOP_ENV=isolated`、新项目、回环端口、`EXPECTED_MYSQL_SERVER_UUID`、磁盘余量、拒绝保护端口）；参数冻结（seed/orders/days/baseDate/cutoffTime/orderIdStart/catalogHash）与同名异参拒绝；历史使用独立 `hist_*` 顾客与 `hist_clerk_01`，不再使用演示账号；跨日真实等待时长，不截断 23:59:59.999；取消回补跨日按时间入账；逐日净库存预算 + 期初铺货（`OPENING_V3`，不属历史批次），历史批次逐商品净变动 0；每笔购买行有浏览+加购来源，额外会话包含仅浏览/收藏离开/弃购/收藏后弃购；订单编号保留旧段（新单从 1,000,001 起）；请求摘要与 Java `OrderService.normalize` 共用 `tests/fixtures/request_hash_vectors.json`（Java 单测 `OrderServiceHashVectorTest` 与 `tests/check_request_hash.py` 均通过）。
- 10,000 单试跑：`docs/evidence-trial10k-v3.txt`（试跑库 `daily-shop-v2trial3`，0 注册前订单/行为/收款，323 跨日完成、44 跨日取消、0 强制末毫秒、0 余额跳变、历史净变动 0）。
- 离线批次检查（复核脚本 `证据/check-guards.py`）：4 项参数变化全部 REJECTED；打包检查通过（`docs/evidence-v3/package-check.txt`）。
- 实库拒绝样例：`HIST3-1000000-V3 days 1826->1825` 输出 `parameter mismatch: days`；目标端口 5448 输出 `refused: target 127.0.0.1:5448 is not an allowed isolated loopback port`（`docs/evidence-v3/generator-guard.txt`）。

### 3. 最终百万隔离样本（Pass）
- 环境：`daily-shop-v3sample`，批次 `HIST3-1000000-V3`（1,000,000）+ `DEMO9-V3`（84）；另通过 `scripts/migrate_legacy_order.py` 迁入旧单 `id=24` 一行（`docs/evidence-v3/legacy-migration.json`）。
- 只读核验：`docs/evidence-v3/sample-validation.txt`：
  - 最终订单 1,000,085（历史 1,000,000 + 演示 84 + 旧单 24 额外计入）；订单行/历史/行为/流水与批次一致；
  - `orders_before_any_user_reg=0`、`behavior_before_user_reg=0`、`receipt_before_actor_reg=0`（历史与演示模拟账号建号 2017-01-01 早于全部业务）；
  - 历史跨日完成 32,423、历史跨日取消 3,612（加近期 1 笔后全库共 3,613 笔取消）、跨日回补流水 5,000 行（历史 4,999 + 近期 1）、强制 23:59:59.999 状态 0；
  - 历史批次逐商品净变动 MIN=MAX=0；余额跳变/时间倒序/负数/库存与末余额不一致均 0；
  - 有行为但从未下单用户 1,500；两个模拟批次行为合计 4,419,773 条；迁入旧单 11 条本店行为后全库 4,419,784 条：pv 1,482,869 / fav 96,354 / cart 1,440,453 / buy 1,400,108（仅两个模拟批次时分别为 pv 1,482,862 / cart 1,440,450 / fav 96,354 / buy 1,400,107）；
  - 演示今日完成 8 笔 263.90 元，状态 56/20/8；buyer_a=103、buyer_b=102 单（均 >50，可测真分页）；
  - 旧单 `id=24` 迁入后仍 `COMPLETED, settled_at/settled_by/settled_amount=NULL`，明细/状态/流水/11 条旧 LIVE 行为/购物车行映射见 `legacy_id_map`，未回填缺失收款；库存余额按时间重算连续。
- 新增迁移：`V010__legacy_map_and_assistant_reads.sql`（`legacy_id_map` + analytics_ro 只读列授权）、`V011__receipt_and_paging_indexes.sql`（已选索引）；新库自动执行，旧卷未改。

### 4. 后端/前端界面与助手（Pass，真实浏览器）
- 证据：`docs/evidence-v3/browser-check.txt`、`docs/evidence-v3/browser/browser-v3.json` 及截图（login、buyer-orders-page2、staff-orders、receipts-hist-page2、receipts-today-after-switch、ops-overview、ops-single-day-2026-12-01、ops-events-from-card、ops-events-390、ops-assistant-answers 等）。
- 实收页：`StaffRecordsView.vue` 日期/关键词/页码同步 URL，换日先回 page=1 并防旧响应；12-01 481 笔 19,425.60（20 行分页，>=24 页），从第 2 页切到 12-21 显示 8 行、¥263.90、无“当天没有收款”矛盾；关键词筛选 1 笔并显示“筛选匹配 1 笔”，整日合计保持；后端 `matchedAmount` 已补；历史日不显示“今日”。
- 真分页：`OrdersView.vue`/`StaffOrdersView.vue`/`StaffRecordsView.vue` + `OrderController`/`StaffOrderController`/`OrderService`/`OrderMapper.xml`；买家 103 笔每页 20，翻第 2 页 URL 同步且刷新保持；员工工作台真实匹配总数 1,000,085 并分页；店员记录/实收服务端分页。
- 数据分析：`OpsView.vue` 单日改为四条带数值横条（12-01 暗色图形像素 35,451，非仅坐标轴），多日趋势；2:1 两列与行为筛选；四张行为卡进入可刷新明细地址并保留行为/日期；热门商品图文榜（`/ops/top-products`，图片加载成功，点击带 itemKey 进明细）；明细显示中文商品名、图片、脱敏顾客；分类榜保留可点击；移除淘宝文案与旧导入 UI；移动端 360/390 无横向溢出（390 页面宽=390）。
- 助手（规则模式）：`AssistantService`/`RuleBasedPlanner`/`AssistantToolService`/`AssistantWidget`：
  - 无显式日期时继承页面结构化 from/to：“抽纸被加入购物车多少次？”回答 11-22~12-21 抽纸加购 1,271 次、全店 16,359 次，不再要求提供时间；
  - 未知商品“咖啡”返回“本店未找到…”而非全店 780；
  - 多商品“抽纸和洗衣液分别加购”两者均回答（洗衣液 59、抽纸 58、全店 780）；
  - 销量问法走 `completedSales`：抽纸完成收款 50 行/79 件/782.10 元，另列下单行为 57 条，不再混为四类行为；
  - 新增 `topProducts`、`purchasePeaks` 工具；显式问题日期优先；支持事件页 eventType/itemKey 结构化上下文；`AssistantController` 接收 from/to/eventType/itemKey。
- 旧导入下线：删除 `backend/.../imports/` 与 `ImportMapper.xml`、配置 `app.import.*`、Compose prepared 挂载；旧接口不再注册（不再返回清单）。
- 概览缓存键改为实际 UTC 半开范围（`AnalyticsService.overview` v3 键）。

### 5. 数据库实验（均在隔离样本/一次性副本，不改日常与旧库）
- 索引/实收（`scripts/experiments_v3.py`，证据 `docs/evidence-v3/experiments.txt`）：
  - 只读副本 schema `daily_shop_idxlab_v3`（复制 1,000,085 单/2,000,162 历史/4,419,784 行为，不修改 `daily_shop`）。
  - 历史实收 busy day=2025-03-23，703 笔 28,898.90 元：加索引前中位 1,194.24 ms（5 次），加 `(status,settled_at,id)` 后 3.29 ms，结果完全一致；缺凭证检查 518.71 ms -> 3.05 ms，结果一致；DATE() 失效函数口径 1,235.02 ms 对比半开区间。
  - 实收第 20 行页：新索引 2.28 ms，IGNORE INDEX 1,255.64 ms，结果一致。
  - 深分页：前一行 offset=499999 首行 `(1500086, 2024-06-01 03:03:41.207)`，目标 offset=500000 首 `(1500085, 03:02:49.790)` 末 `(1500066, 02:32:08.718)`；游标同页 20 条逐行一致；加索引后 offset 67.36 ms vs 游标 1.12 ms。
  - 高峰：`idx_behavior_type_time` 1.20 ms vs IGNORE 2.26 ms；7 天 SQL 按小时分组得到 20 个非空时段，接口补零后为 24 个桶，合计 108（含旧单 1 条），10 时最高 18，结果一致。
  - 索引构建：settled 2.72s、history 3.75s、created_id 1.05s；索引空间变化与 200 条探针写入回滚记录在证据中。
- 并发/回滚（`scripts/drill_concurrency_v3.py`，环境 `daily-shop-v3drill2`，`docs/evidence-v3/concurrency-drill.txt`）：
  - 两人抢最后一件：HTTP [200,409]，库存 0，订单行 1；
  - 重复结算：HTTP [200,200] 幂等、完成状态历史恰 1 条、总历史 2 条；
  - 收款与取消竞争：HTTP [200,409]，最终 COMPLETED，终态历史 1 条；
  - 扣减后触发器故障：HTTP 500，READ UNCOMMITTED 观察到未提交 (1,0)/(2,9)，回滚后库存 (1,10) 与订单数不变，无残留扣减流水。
- 主从延迟/回主（`scripts/drill_replication_v3.py`，`docs/evidence-v3/replication-fallback.txt`）：
  - 正常 `originDb=REPLICA readPath=DB_REPLICA`；`STOP REPLICA SQL_THREAD` 后 2 个检查周期内回退 `originDb=PRIMARY readPath=DB_PRIMARY` 且 `usable=false`；恢复并追平后回 `REPLICA`，助手仍可用未降级。
- binlog 恢复（`scripts/drill_pitr_v3.py`，`docs/evidence-v3/pitr-drill.txt`；仅一次性库中 3 条标记行为子集，不代表恢复百万订单）：
  - 全备位置 mysql-bin.000003:14358；3 条标记 `PV:1:1:pitr-...` 行为 N->N+3=3；仅删除本轮两条 -> N+1=1（剩第三条）；从全备还原到独立恢复实例 N=0；重放到删除边界前恢复 3 条且 event_key 全部匹配；演练主库保持 N+1=1，未影响其他数据。

## 未验证 / 待办（如实记录）

- **25 款真实商品照片**：仍未完成逐款实拍替换与 5×5 拼图；现有 25 张仍含旧检索/占位/不匹配图片，`docs/image-sources-25.json` 不完整。本轮未改图片。
- **真实大模型路径**：已在临时隔离小样中配置真实 DeepSeek 密钥调用通过（`engine=model, degraded=false`，不含密钥），详见 `docs/evidence-v3/model-real.md`；K8s/生产环境模型配置仍未验证，密钥不写入源码/包。
- **收藏状态迁移**：演示/历史收藏仍为事件计数 + 部分 `product_favorite` 关系，未完整模拟取消收藏/重收藏；历史 fav 事件数（96,354）不等于当前关系数。
- **Kubernetes 实际部署**：无集群 context，仅静态清单，未执行。
- **旧日常/旧 demo 切换与清退**：按要求未切换、未删除旧数据、未清退旧样本；旧库 `/ops/imports` 需在旧服务重启新镜像后才彻底下线（源码已删除）。
- **实验范围**：索引实验在 `daily_shop_idxlab_v3` schema 副本（同一隔离实例）完成，非独立物理容器；未删除该副本，便于复核。并发/PITR 在一次性 `daily-shop-v3drill2` 完成，未在最终样本上写入。
- **演示账号建号时间**：仅在全新隔离样本中将 1-4 号模拟账号建号时间初始化为 2017-01-01；旧库账号未改。


## 六、第三轮复核整改补充（2026-12-21 晚）

- **旧流水字段偏移**：`scripts/migrate_legacy_order.py` 改为显式列名绑定 + 逐字段迁移断言 + 已核对流水清单（`--movement-ids 42,43`）；`scripts/patch_legacy_movement_fields.py` 支持事务回滚 `--dry-run`、幂等重跑与冲突退出。已在隔离副本 schema `daily_shop_legacyfix_lab1` 验证：dry-run `rolledBack=true` 且修改不落盘；apply 修改 2 行；重跑修改 0 行；前后 `balance_after`、订单 24 收款空值、库存均不变（证据 `docs/evidence-v3/migration-patch-clone.txt`）；固定迁移脚本另在 `daily_shop_legacyfix_lab2` 验证字段正确（`legacy-migration-fixed.json`）。正式样本 `daily_shop` 未写入。
- **实验脚本**：`scripts/experiments_v3.py` 每次新建独立副本，先移除继承 V011 的三条目标索引并断言基准无目标索引；日期函数/半开区间同索引条件对照；高峰补齐 24 桶并断言；写探针改为同一张 `order_status_history` 表加索引前后；自动两次独立复测并断言逻辑结果完全一致。重跑结果：2 次独立运行 `PASS: identical logical results`（`docs/evidence-v3/experiments.txt`）。
- **工作台深分页**：`OrderMapper.xml` 员工/买家分页改为先在子查询应用权限/筛选、按索引取 20 个订单号再关联顾客与明细；`StaffOrderController` 支持 `cursor` 连续翻页。对照与接口耗时见 `docs/evidence-v3/deep-pagination.txt`。
- **演练边界**：并发脚本移除样本端口默认值并校验 API instanceId/容器项目/端口映射，补充同请求键同载荷返回原单、异载荷 409、无库存/事件/购物车副作用及故障后健康恢复；复制脚本身份校验 + try/finally 恢复 + 故障期间助手 `dataReadPath=DB_PRIMARY` 证据；PITR 脚本要求显式 `--env-file` 并校验项目。
- **页面/助手**：修复行为明细标签切换继承日期、入明细 push 历史与返回/刷新恢复；助手携带小时/分类/用户/商品结构化筛选；明确未知商品不被页面商品替代；混合已知/未知分别说明；分类榜单显示中文分类名；无数据/并列高峰/完成销量与行为次数口径修正；模型客户端提示与六个工具定义同步本店 LIVE，真实 DeepSeek 调用已通过并见 `docs/evidence-v3/model-real.md`（本地密钥不落源码/包）。
- **初始化与交付**：`ops/mysql/init-grants.sh` 从环境变量统一创建首次数据库账号，Compose 不再直接挂载带静态口令的 V003；新增脱敏 `.env.v3.example`；Kubernetes 静态清单补齐 V010/V011 与初始化脚本；README/部署说明按当前版本重写，旧 README 归档到 `docs/archive/README-legacy.md`；打包排除 Word 锁文件、过时 patch/旧样本脚本；最终压缩件从新目录解压到全新项目/端口/卷做小样启动验证（证据 `docs/evidence-v3/smoke-deploy.txt`；全新项目 `daily-shop-v4final` 5828/5829/58395/55463，从 `daily-shop-source.zip` 解压至 `D:/高级数据库/交付验收/v4final-smoke-20261221` 验证：迁移/账号创建、1,000 单小样、旧单 24 迁入、只读核验、分页对照、两次独立实验与真实浏览器检查）。
- **PITR 脚本加固复测**：`scripts/drill_pitr_v3.py` 已加显式 `--env-file`/项目/API 身份校验与禁止默认样本端口；本轮在 v4final 小样上复跑时，新恢复容器因本机 MySQL 初始化资源异常反复重启（`/var/lib/mysql` 初始化失败），未完成新脚本的 PITR 复跑；之前版本的一次性 3 条标记行为恢复证据保留，新的加固后 PITR 端到端标记为**未验证**。
- **未验证/待办**：25 款真实照片重做与 5×5 拼图、真实 K8s 集群部署继续未完成；PITR 加固脚本需在资源充足的独立新容器重跑。

### 第三轮补充实测摘要

- 全量样本只读深分页对照（`docs/evidence-v3/deep-pagination.txt`，临时只读 API 实例连接 `daily-shop-v3sample`，未写入业务数据）：
  - 无筛选 offset=500000：旧 SQL 1785.13 ms，候选 SQL 71.21 ms，完整 20 行字段完全一致，首行 `1500085`、末行 `1500066`；状态筛选 offset=400000：990.70 ms → 78.80 ms；近期偏移：5.39 ms → 2.48 ms。
  - 新增 API：首次深跳 `page=25000`（offset=500000）中位 146.42 ms（原旧实现抽样 4.467 s，见复核证据10）；从 page=24999 返回的 `nextCursor` 继续翻页中位 86.07 ms，完整 20 行顺序与目标页逐行一致；首次深跳定位成本与已持有游标的连续页成本分开报告。
- 索引实验已修复为每次新副本先删除继承的 V011 目标索引并断言基准，再运行两次独立复测；`PASS: 2 independent runs produced identical logical results`；日期函数在半开区间相同索引条件对照（约 1755 ms vs 2.2 ms）；高峰 SQL 非空 20 行补齐为 24 桶合计 108，10 时最高 18；写探针改为同一 `order_status_history` 表加索引前后（见 `experiments.txt`）。
- 并发/回滚新证据（`concurrency-drill-v3.txt`）：同请求键同载荷返回原单 200、异载荷 409 `IDEMPOTENCY_CONFLICT` 且库存/订单/事件不变；故障注入后触发器移除、健康检查 200、库存恢复。
- 主从新证据（`replication-fallback-v3.txt`）：故障期间概览回主且助手 `dataReadPath=DB_PRIMARY, degraded=false`；`try/finally` 恢复复制。
- 初始化与包验证（`smoke-deploy.txt`）：最终 zip（415 files, 5.71 MB）解压至全新目录 `D:/高级数据库/交付验收/v4final-smoke-20261221`，新项目 `daily-shop-v4final`（5828/5829/58395/55463）空卷启动成功；`V999__grants.sh` 按 `.env.finalsmoke` 创建账号授权；生成 1,000+84 小样、迁入旧单 24、只读核验、分页对照、两次小样实验与真实浏览器检查全部通过；`/ops/imports` 返回 404。
