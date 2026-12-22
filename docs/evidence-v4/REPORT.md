# 第四轮交付前整改记录（2026-12-21）

边界：原日常、旧 demo、v2full、v3sample、v4final 的数据与卷均未写入、未清库、未删除、未停止复制、未覆盖迁移；旧单 24 收款空值保持不变。写入/演练仅在新隔离项目/新端口/新卷执行。付费模型本轮未再次调用；真实模型既有记录与本轮离线回放分开。

## 1. 店员详情请求竞态与收款一致性 —— 通过

- 修改：`frontend/src/views/StaffOrdersView.vue`。
  - `selectOrder` 新增独立 `detailSeq` 与列表版本校验，切换订单立即清空旧详情，旧响应/旧 loading 不能覆盖当前选中；翻页、筛选、路由变化 `clearSelection()` 清空选中、详情、收款弹窗。
  - `openSettle` 固定 `settleTarget`（订单号、顾客、金额、状态）；弹窗显示固定目标；`canSettle` 比对选中行、详情、目标均为同一待结算订单；提交只用 `settleTarget.id`，不一致禁用并拒绝。
- 复现/回归（一次性隔离项目 `daily-shop-v4race`，5928/5929/58445/55523，1000+84 小样，非任何保留样本）：
  - Chrome 延迟 `/staff/orders/1001084` 详情 1.8s，先点 1001084 再点 1001083：早期与延迟响应到达后均高亮并显示 `1001083` / ¥39.80；延迟的 1001084 未覆盖当前订单。记录 `docs/evidence-v4/race-check.log`，截图 `docs/evidence-v4/race-after-delayed.png`。
  - 打开收款弹窗固定显示 `订单 1001083 · 顾客 顾客一 · 应收 ¥39.80`。
  - 点击下一页实际请求 `/api/v1/staff/orders?page=0&limit=20&cursor=...`，选中详情清理、弹窗按钮消失；切换状态筛选后 URL 不含 cursor。
  - 仅在一次性库提交实际收款：`1001083` 变为 `COMPLETED / settled_amount=39.80 / settled_by=3`，`1001084` 仍 `PENDING / settled_amount=NULL`；状态历史仅 1001083 新增 COMPLETED，订单总数保持 1084。记录 `docs/evidence-v4/settlement-target-db.txt`。
- 另修复细节：`detailCanSettle` 与 `canSettle` 分离，避免弹窗目标尚未创建时详情页按钮被禁用。

## 2. PITR 与复制演练加固 —— 通过（失败零写入 + 成功恢复均在海量资源足够的全新卷）

- 修改：`scripts/drill_pitr_v3.py`。
  - 专用演练项目校验（拒绝日常/demo/v2full/v3sample/v4final 等保留项目，要求项目名含 drill/pitr）；解析 env 文件校验项目/隔离标识/端口；校验 API instanceId、主库容器项目标签与端口、server_uuid、恢复卷必须不存在（全新卷）。
  - 写前预检 AIO 异步 IO 余量（`/proc/sys/fs/aio-nr` 与 max，门槛 256）、`daily-shop-binlog:1.0` 镜像与 `mysqlbinlog --version`。
  - 启动恢复实例后立即检查容器状态与健康；health 超时/重启/退出/查询失败均立刻失败退出并写日志，后续不再执行写标记/删除。
  - 失败日志保留：`docs/evidence-v4/pitr-failure.log`（`--health-timeout 0`，项目 `daily-shop-v4drill-fail`，`writes_so_far=0, ZERO_WRITES_ASSERTION=True`，失败前后 behavior_event 均为 0）；另本轮真实路径错误失败日志保留 `docs/evidence-v3/pitr-path-failure.log`，未覆盖。
  - 成功演练使用全新项目 `daily-shop-v4drill-replay` 与新恢复卷：`docs/evidence-v4/pitr-success.log`：AIO headroom 4850、工具版本、全备坐标 `mysql-bin.000003:198`、标记 `0→3→1`、独立恢复 `0→重放3`、全部事件键匹配、主库仍为 1（仅 3 条标记子集，不代表恢复百万订单）。
- 修改：`scripts/drill_replication_v3.py`：专用项目校验、API/容器/端口/实例核验；暂停前断言线程 Yes；`STOP` 与 `START` 放入同一 `try/finally`；恢复后断言线程 Yes、延迟 0、标记事件已在从库追平；随后断言概览与助手均恢复读从。证据 `docs/evidence-v4/replication-drill.txt`（`STOP assertion: Replica_SQL_Running=No`；故障期间 `originDb=PRIMARY`、助手 `degraded=false, dataReadPath=DB_PRIMARY`；finally START；追平后助手 `DB_REPLICA`）。

## 3. 数据AI助手 —— 通过（规则、本地预校验、真实调用记录、回放分别记录）

- 修改：`AssistantService.java`、`RuleBasedPlanner.java`、`AssistantToolService.java`、`AssistantWidget.vue`。
  - 未知商品校验统一覆盖 countByType/completedSales/topProducts/trendByDay/purchasePeaks；指定咖啡的高峰/趋势/排行均返回“本店未找到商品咖啡”，`rows=[]`，不查询全店；规则证据 `docs/evidence-v4/assistant-rules.json`。
  - 分类并列第一取全部并列项并显示中文名：`清洁用品（10 次）、个人护理（10 次）并列第一`，同时列出全部类目中文名；后端 rows 增加 `categoryName`，前端不再显示类目编号。
  - 无数据高峰明确“没有购买记录，无法计算高峰时段”；并列高峰输出全部时段。
  - 模型回复回放（使用 `docs/evidence-v3/model-real-latest.json` 首条含 UTC 的有效回答 + 当日真实规则行，浏览器拦截请求）：页面不再出现“暂时无法回答/失败”与有效结果同时出现；显示结构化中文摘要：“热门分类：清洁用品、个人护理并列第一，各 10 次…”，行显示 `清洁用品 10 次` 等中文；截图 `docs/evidence-v4/model-replay.png`，机器记录 `replay-check.json`、日志 `docs/evidence-v3/replay.log`（历史记录保留）。
  - 真实模型调用证据仍为 `docs/evidence-v3/model-real.md`（临时 `daily-shop-v4smoke2` 配置真实 DeepSeek 调用，`engine=model, degraded=false`，密钥未进入源码/包；本轮未重新付费调用）；本地预校验/回放不计为新模型调用。

## 4. 工作台游标末页、前端游标、后台菜单 —— 通过

- 修改：`OrderService.java` 分页取 `limit+1` 条判断是否还有下一页，只返回前 `limit` 条并用最后可见记录生成游标；买家/员工同时修复；`StaffOrderController` 保留 `cursor` 参数。
- 末页验证（一次性库 1084 单，`docs/evidence-v4/cursor-end-pages.txt`）：
  - 全量 limit=83 末页 5 条：页码末页 `nextCursor=null`；上一页游标续页 5 条 `nextCursor=null`，ID 顺序一致；
  - 全量 limit=97 末页 17 条：同上；
  - 状态 CANCELLED limit=20 末页 20 条（整页结束）：页码与游标续页均 20 条、`nextCursor=null`。
- 前端（`V4_BASE daily-shop-v4race`，`docs/evidence-v4/cursor-ui-check.log`）：从首页点“下一页”实际发送 `page=0&limit=20&cursor=...`，URL 同步 page=2 与 cursor；清除选中详情；页码任意跳转仍可用 page 参数；日期/状态筛选清空 cursor。保留任意页跳转与游标连续翻页两种方式。
- 后台菜单：`AppLayout.vue` 激活/悬停样式 `!important` 黄色文字透明背景；浏览器计算样式实测 `color=rgb(242, 194, 48)`, `background=rgba(0, 0, 0, 0)`（`race-check.log`、`nav-active.png`）；买家保持白底深字。

## 5. 商品图与打包 —— 通过

- 保留 `frontend/public/images/products25/` 现有 25 张文件及路径，未重新找图/替换、未改商品资料与历史订单快照（含促销包装规格差异备注）。打包与构建均读取当前工作区，未用旧副本覆盖。
- `daily-shop-source.zip` 最终摘要见 `docs/evidence-v4/package-summary.txt`：无 backups、无实际 env、无 docx/Word 锁、无 `tools/patch_*.py`、无模型密钥；含当前工作区 25 张商品图及 V4 前端源码。

## 6. K8s 与本店数据流交付说明 —— 通过（静态）

- 删除 `ops/k8s/03-sample-loader.yaml`、`samples-pvc` 与后端 `/data/prepared` 挂载；`02-storage.yaml` 仅保留 `mysql-data-pvc`；`07-backend.yaml` 通过 Service `mysql:3306` 访问数据；MySQL 持久卷保存全部本店数据（初始化由 V001–V011 + V999 环境变量授权脚本完成，无天池上传/外部基线）。
- 重写 `ops/k8s/README.md`；明确仅静态校验、未部署真实集群，并写清数据进入持久卷、应用读取、重建前后核对订单总数/抽样单号/PVC 验收流程。
- `tests/check-k8s.py` 移除 `or True`，实际解析 mysql Deployment 的 `/docker-entrypoint-initdb.d` 挂载、ConfigMap 名称、`V999__grants.sh` 键名、`/var/lib/mysql` PVC、app-secret 环境引用，并断言无 `samples-pvc`/旧挂载；运行通过（9 YAML、15 对象）。
- README/DEPLOYMENT 更新首次空库示例和本店数据流说明；旧 README 仍归档 `docs/archive/README-legacy.md`。

## 7. 百万样本一致性备份 → 全新隔离卷恢复 → 两行修补预演/应用/重跑 + 最新栈 —— 通过

- 只读备份受保护 `daily-shop-v3sample`：`backups/v3sample-integration-20261221.sql`（1.1GB，`--single-transaction --set-gtid-purged=OFF`，未改源库）。
- 恢复至全新项目 `daily-shop-v4integrated`（主库 5948/从库 5949/Redis 5959/后端 58455/前端 55533）全新卷；恢复后只读核对：订单 **1,000,085**、本店行为 **4,419,784**、明细 1,400,108、状态历史 2,000,162、流水 1,586,033；状态/金额与源样本完全一致；旧单 24 `COMPLETED` 且 `settled_at/settled_by/settled_amount` 均为 NULL。
- 在恢复副本预演两行修补（`docs/evidence-v4/integration-backup-patch.txt`）：
  - dry-run `changedRows=2, rolledBack=true`；
  - apply `changedRows=2`：1586032 恢复 `订单扣减 / DEDUCT:24:1`，1586033 恢复 `没有了啊 / RESTOCK:restock-...`，余额保持 199/205，订单 24 收款仍 NULL；
  - rerun `changedRows=0`。
- 原保护样本未写入：`docs/evidence-v4/source-vs-integrated-fields.txt` 对照确认源样本两行仍保留旧值、恢复副本已修正。
- 最新前后端与独立缓存部署在恢复副本：实收 2025-03-23 接口与 SQL 核对 703 笔 / 28,898.90 元；概览可读（从库追平后读从）；同页深分页接口中位 147.88ms、游标续页 90.21ms，20 行与 SQL 逐行一致，SQL 旧查询 1306.72ms → 候选 73.55ms（`docs/evidence-v4/integrated-pagination.txt`）。
- **新版百万演示入口：http://127.0.0.1:55533/**（后端 58455；项目 `daily-shop-v4integrated`，为受保护样本的恢复隔离副本；原 v3sample 55383 仅保留对照，不再作为新版入口）。
- 从库追平并重启 init 校验：`replication ready IO=Yes SQL=Yes GTID=ON lag=0`；概览 `originDb=REPLICA, readPath=DB_REPLICA`（`integrated-readonly-replica.txt`）；在恢复副本上运行只读真实浏览器回归通过（`docs/evidence-v4/integrated-browser.log`）：店员工作台总数 1,000,085、12-21 实收 8 行 263.90、筛选订单 2000078 得 1 行且全天合计不变、行为明细标签日期/刷新保持、助手上下文/未知商品/分类中文/空日无高峰、`page_errors=[]`。

## 未完成 / 未验证

- 真实模型本轮未重新付费调用（保留此前临时隔离环境真实调用证据；回放与本地预校验不等于真实调用）。
- Kubernetes 真实集群部署、PVC 重建未执行（仅静态校验通过，未完成）。
- 25 款图片按要求沿用队友 59e8794 同步结果，未重新找图；个别促销包装文字与页面规格差异已保留原资料，不修改历史订单快照。
- 收藏取消/重新收藏完整状态迁移仍未完整模拟。
- 本轮所有写入演练/浏览器收款只发生在一次性隔离项目；受保护环境保持只读。
