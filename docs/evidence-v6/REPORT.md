# 第六轮定向修复记录（2026-12-22）

本轮在现有第六轮版本上定向修正助手排序、占比/实收口径、回归脚本与模型路径链路；未重写系统、未重做商品图/订单逻辑/百万生成器、未新增业务表、未提交或推送；保护所有原服务与数据，未停其他服务、未写演练、未删卷、未覆盖迁移。真实模型未付费调用。

## 1. 最低排行、销售额排序与时段范围

- 修改 `backend/.../assistant/AssistantToolService.java`：`completedSales` 增加白名单 `sortBy`（仅 `salesAmount` / `soldUnits`，其他值 400 `INVALID_SORT_BY`）与 `sortDirection`（仅 `asc` / `desc`，其他值 400 `INVALID_SORT_DIRECTION`）；SQL 先按选定指标与方向排序、同值按商品编号稳定排序，再由 `LIMIT` 截取，不再先按件数排序后显示金额。`topProducts` / `topCategories` 同样支持白名单方向并在 SQL 层排序截取；不支持的顾客等筛选范围返回明确校验提示，不以相反方向或替代范围返回结果。
- 修改 `backend/.../assistant/AssistantRuleEngine.java`：
  - 识别“最高/最低/最多/最少/最便宜/倒数”等方向词，按指标下发 `sortDirection`，回答措辞与排序方向一致；保留原最高排行（销售额最高前三 洗衣液 57,974.70、洗发水 34,231.40、砧板 27,613.90；分类最多 纸品 2,905 次）。
  - 销售额最低三款：**挂钩 3,633.30 元、指甲剪 5,080.90 元、隔热手套 6,366.20 元**（升序稳定排序）；销售额最低单款 **挂钩 3,633.30 元**。
  - 实售件数最低三款：**隔热手套 278 件、指甲剪 341 件、锅铲 364 件**。
  - 行为次数最低三款（加购）：**隔热手套 313 次、指甲剪 377 次、锅铲 398 次**，回答为“最少的前 3 款”，不再误用最多。
  - 分类最少（加购）：**厨房用品 1,205 次、居家日用 1,342 次、餐饮器具 1,777 次**；分类最多仍为 纸品 2,905 次。
- 销售汇总、销售排行、商品销售差额均保留 `hour`；明确“全店”时清除商品/分类/单个顾客，保留日期和指定小时。仅筛选 19 点时：“全店实际卖出多少件”返回 **1,300 件 / 28,433.00 元**（不再返回全天 18,011 件），全店销售额前三名同样按 19 点范围查询。
- 只读 SQL 对账（`docs/evidence-v6/sql-reconcile.txt`，集成副本只读执行复核目录 `sales.sql`、`scope.sql`）：全期销售额榜前三 洗衣液 1453件/57,974.70、洗发水 686/34,231.40、砧板 461/27,613.90；抽纸 1762件/17,443.80；19 点全店 1300件/28,433.00；全店加购人数 7614、洗衣液加购人数 1034，与接口一致。

## 2. 占比、实收口径、日期差与当前分类

- “抽纸销售额占全店多少？”在销售分支先按同一 `settled_at`、同一小时/范围执行分子与全店分母查询：**17,443.80 / 404,565.90 = 4.31%**；分母为 0 时返回“没有完成收款记录，无法计算销售额占比”，不返回 0% 冒充结果。
- 销售汇总带小时时明确写出“，19 点至 20 点”；“今天实收多少钱？”复用店员实收同口径（仅已完成且已结算订单的实收金额），并明确说明“受权限与范围限制，运营只读助手仅提供当前查询范围内的汇总，不展示店员逐笔实收明细、不能执行收款操作”。自动化与 `/staff/orders/receipts?day=<today>` 动态核对：固定时钟 2026-12-21 为 **313.70 元**，实际北京时间 2026-12-22 为 0（无完成收款记录），均与店员接口返回值一致。
- “洗衣液和抽纸销售额相差多少”返回“洗衣液比抽纸销售额多 40,530.90 元（57,974.70 元对 17,443.80 元）”；“昨天和今天相差多少”在实售件数上下文中按北京自然日比较，不再要求两个商品：实际时钟返回“昨天（2026-12-21）1 件，今天（2026-12-22）0 件，今天比昨天少 1 件”。
- “当前分类加购多少次？”在未选中分类时返回“当前没有选中的分类，请先在页面选择分类后再问‘当前分类’”，不退化为全店或未找到。

## 3. 追问指标、问法误报、内置推荐与前端清理

- `AssistantRuleEngine.java` 增加顺序上下文指标继承：对仅换商品的“那洗衣液呢”，按已确认指标执行，不退回下单次数：
  - 实售件数 → 洗衣液 **1,453 件**（不再返回 1,081 次下单）
  - 销售额 → 洗衣液 **57,974.70 元**
  - 去重人数 → 洗衣液 **1,034 位**（不再返回 1,101 次加购）
  - 行为次数仍沿用行为类型（加购 1,101 次等）
- 扩展停用词/问句成分并优先解析指标：修复“谁得更多”“是哪”“有过”“实收”等被当作未知商品的问题；未知商品保护保留（咖啡、可乐、苹果、不存在的商品均返回未找到，混合已知+未知分别说明）。
- `AssistantWidget.vue`：所有内置推荐改为带商品和指标的完整独立问题；每组 3 个并可换一组；看销售组最后一条为“销售额最高的前三款商品是什么？”，与回归脚本一致；回答后给出关联追问；`requestSeq` 与页面筛选 watch 在筛选变化/收起/卸载时让迟到响应失效并清除上下文和旧消息；单数字不显示明细，多行可展开；结构化 `context` 随请求携带。
- `scripts/verify_assistant_v6.py` 默认按北京时间计算 today（也可用 `--today` 显式指定），近 7 天预期由测试基准日独立计算，不依赖待测响应；保留原 26 项并覆盖最低排行、占比、实收、日期差、当前分类、未知商品等。最终：
  - 固定测试时钟（后端 `ASSISTANT_TODAY=2026-12-21`，脚本 `--today 2026-12-21`）：**79/79 通过**（`docs/evidence-v6/assistant-v6.json`）。
  - 实际北京时间（后端不设固定日期，脚本 `--today 2026-12-22`）：**79/79 通过**（`docs/evidence-v6/assistant-v6-beijing.json`）。
- 真实浏览器（临时最新栈 `http://127.0.0.1:55543/`，代理 `58555`，连接集成副本只读；`docs/evidence-v6/browser-v6.log`）遍历看商品/看排行/看高峰/看销售四组及“换一组”实际可见的 **20 条推荐问法**，逐条断言可答、日期范围、单位、排序、峰值时段与数值；点击实际可见追问按钮完成“抽纸加购 → 那洗衣液呢 → 和抽纸差多少”和“抽纸实售件数 → 卖了多少钱”两条追问链；复核销售额最低/实售件数最低/销售额占比/加购最少/分类最少，**22 项检查全部通过**，`page_errors=[]`。截图见 `docs/evidence-v6/browser-sales-lowest.png`、`docs/evidence-v6/browser-sales-ratio.png`。
- V5 浏览器回归（`docs/evidence-v5/browser-check.log`）在最新前端复跑通过：推荐换组、占比追问 7.78%/16360、上下文差 171、店员行/按钮同步、草稿关键词不翻页均正常。

## 4. 规则路径与模型路径（模拟回放，非真实调用）

- `backend/.../assistant/AssistantModelClient.java` 的六个只读工具 schema 同步：`countByType` 增加 `distinctSubject`，`topProducts` / `topCategories` 增加 `sortDirection`，`completedSales` 增加 `sortBy` / `sortDirection`。
- `backend/.../assistant/AssistantService.java` 的模型路径返回结构化 `context`（from/to/type/categoryKey/subjectKey/hour/explicitDate/productIds/productNames/recentProductIds/metric），并在执行工具后为模型结果行补齐 `productName`、去重人数的 `unit=人`，使模型回放摘要与规则路径口径一致。
- 使用本地模拟 OpenAI-compatible 服务回放固定 `tool_calls`（`tools/mock_model_v6.py`，由 `scripts/verify_model_mock_v6.py` 驱动；未连接 DeepSeek 或任何真实模型、未产生付费调用）：
  - 销售额最低三款：模型返回 `completedSales` 参数含 `sortBy=salesAmount`、`sortDirection=asc`、`topK=3`，工具结果按金额升序返回 挂钩 3,633.30 / 指甲剪 5,080.90 / 隔热手套 6,366.20，`engine=model`、`degraded=false`。
  - 去重人数：模型返回 `countByType` 参数 `distinctSubject=true`、`type=cart`、`itemKey=1`，工具结果 1,184 人，行补齐 `unit=人`、`productName=抽纸`。
  - 追问上下文：首问“抽纸实际卖出了多少件？”返回 `context.metric=salesUnits`、`productIds=[1]`；带该 context 追问“那洗衣液呢？”模型调用 `itemKey=2` 并继承 `from/to` 与 `salesUnits`，返回洗衣液 1,453 件、`recentProductIds=[1,2]`。销售额链路同理：抽纸 17,443.80 元 → 洗衣液 57,974.70 元。
  - 结果与线缆日志：`docs/evidence-v6/model-mock.json`（4/4 通过，`mode=simulated_model_replay`）与 `docs/evidence-v6/model-mock-wire.log`（可核对下发给模拟模型的工具 schema 与两次调用参数）。
- **回放与真实调用分开记录**：本轮只做模拟回放验证，不计作真实模型调用；真实模型历史证据仍为 `docs/evidence-v3/model-real.md` 及其 JSON，本轮未新增调用。临时规则栈恢复为不配置 `MODEL_*`、不设置固定日期；密钥未写入源码/交付包。

## 5. 北京时间、入口与保护边界

- `AssistantRuleEngine` 默认取 `LocalDate.now(Asia/Shanghai)`；`ASSISTANT_TODAY` / `daily.assistant.today` 仅用于自动化测试固定时钟。
- 实际不设置固定日期的最终复测见 `docs/evidence-v6/assistant-v6-beijing.json`（79/79）：“今天”相关查询按北京时间 2026-12-22 统计；抽样见 `docs/evidence-v6/beijing-clock.json`（今天全店加购 1 次、近7天 2026-12-16~12-22、历史明确日期 2026-12-01 返回全店 844 件 / 19,425.60 元）。
- 实际新版验证入口：**前端 http://127.0.0.1:55543/，后端 http://127.0.0.1:58555/**（临时最新代码栈，未配置模型密钥，`modelConfigured=false`，只读验证不提交业务写操作；数据连接 `daily-shop-v4integrated` 副本）。原 55533 未切换、未改动；原 daily/demo/v2full/v3sample/v4final 等保护环境未动。展示历史数据请选择明确日期（数据快照截至 2026-12-21）。

## 6. 交付包与未验证

- `scripts/package_source.py` 日志白名单新增 `docs/evidence-v6/browser-v6.log`、`docs/evidence-v6/model-mock-wire.log`，继续保留既有脱敏与排除规则（backups、实际 env、原始数据、备份、Word 锁文件等）；第六轮 `package-summary.txt` / `package-check.txt` 仅保存在工作区、不放入压缩包以避免哈希自引用；最终哈希保存在包外 `daily-shop-source.zip.sha256`；打包后检查包内日志可读脱敏、报告引用可对应，记录见工作区该目录下的 `package-summary.txt` 与 `package-check.txt`（包外哈希随最终构建更新）。
- `scripts/drill_replication_v3.py` 的“暂停后第二标记”逻辑已实现但未执行：当前 AIO 余量 17，低于恢复/演练资源准备阈值 256；**复制脚本本身无该门限，未执行原因是资源与未获许可停止其他服务，而非脚本主动拒绝**。既有恢复日志（PITR 三条标记、百万全备恢复）与复制测试分别保留，不混淆。
- 本轮未付费调用真实模型；K8s 仅静态验证；未提交、未推送。
