# 第五轮助手与工作台整改记录

本轮未写正式课程报告，未提交/推送，未重做照片或百万生成器；受保护环境（旧日常、旧 demo、v2full、v3sample、v4final、55533 的 v4integrated）不做写入演练、不清库、不删卷。助手付费模型本轮未调用；规则/本地预校验/回放分开记录。

## 一、数据AI助手（规则模式通过，真实模型未调用）

- 新增 `backend/.../assistant/AssistantRuleEngine.java`，由现有 `AssistantService.java` 调用，仅复用现有六个只读工具；`AssistantToolService.java` 的 `countByType` 按需支持 `COUNT(DISTINCT subject_key)`；`AssistantController.java` 接收会话上下文；`RuleBasedPlanner` 不再承担规则结果计算。
- 前端 `AssistantWidget.vue`：按“看商品/看排行/看高峰/看销售”分组，每组显示 3 个问题并支持“换一组”；回答后显示 2 个关联追问；只有排行/逐日/逐时等多行才显示“查看明细”开关；结构化会话上下文随请求发送，页面筛选变化、收起、组件卸载时清空；单个数字不显示明细行。
- 验收脚本 `scripts/verify_assistant_v5.py` 在临时只读后端（最新代码连接 v4integrated，固定 `ASSISTANT_TODAY=2026-12-21`）运行 **26 项全部通过**，结果 `docs/evidence-v5/assistant-acceptance.json`。实测覆盖：
  - 抽纸加购 1272 次（不自动查全店）；人数 1184；浏览 1295；收藏追问 61；占全店 7.78%（全店 16360，含抽纸）；那洗衣液呢 1101；差多少 171（抽纸多）；加购前三 抽纸1272/洗衣液1101/洗洁精971；全店哪天 12月12日948；抽纸哪天 11月22日70；抽纸几点 19-20点111；
  - 页面纸品+19点时：抽纸 111、纸品合计 254、同一小时全店 1366（254 不误标全店，分母为同一小时全店）；
  - 抽纸下单购买 1252、实售 1762 件、销售额 17443.80 元；2026-12-01 全店实售 844 件/19425.60 元；
  - 今天 2026-12-21 / 近7天 12-15~12-21 购买高峰、购买最多三商品、两款趋势（两份数据）、咖啡高峰/混合抽纸+咖啡、无上下文“洗衣液呢”追问均通过。
- 浏览器真实回归（`docs/evidence-v5/browser-check.log`、`assistant-conversation.png`）：分组推荐 4 组初始 3 条，换一组后变化；抽纸加购回答 1272 次、仅 2 个追问、无明细展开；点击“占全店多少？”得 7.78%、16360、1272；点击“那洗衣液呢？”得 1101；再点“和抽纸差多少？”得 171。
- 真实模型与回放：沿用此前临时环境真实调用记录 `docs/evidence-v3/model-real.md`（`engine=model,degraded=false`，密钥不落源码/包）；本轮未重新付费调用；`tools/v5_browser_check.mjs` 与模型回复回放显示规则保持：含 UTC 的有效结果不再触发失败提示，分类行显示中文名（`docs/evidence-v4/model-replay.png`、`replay-check.json`）。

## 二、店员工作台（只读浏览器通过；真实收款另在一次性库验证）

- 修改 `frontend/src/views/StaffOrdersView.vue`：表格 `ref=tableRef`，行与“查看订单”按钮共用 `selectOrder`，内部 `setCurrentRow(row)` 同步左侧高亮；清空选择同步 `setCurrentRow(null)`；同单加载中防重复请求；保留 `detailSeq` 乱序防护、列表版本校验和固定 `settleTarget`。
- 搜索框 `keywordInput` 与已应用 `filter.keyword` 分离：仅输入未回车/未点查询时翻页，先 `syncDraft()` 回到第 1 页并清除游标；仅筛选一致且列表完成后才复用 `nextCursor`；清空、日期、状态变化均回第 1 页清游标；刷新先应用草稿条件。
- 浏览器实测（临时只读栈连接 v4integrated，不提交收款）：
  - 先点 2000083 整行（右侧 2000083 / 39.80），再点 2000082 的“查看订单”按钮：左侧高亮变为 2000082、右侧显示 2000082 / 29.80、收款按钮可用；证据 `docs/evidence-v5/browser-check.log`、`verify-otherButton.png`。
  - 第一页输入 2000078 不按回车直接点下一页：请求为 `?keyword=2000078` 且无旧 `cursor`，页面显示 1 行 2000078、共 1 笔、无“共 1 笔但没有行”矛盾；证据 `verify-draftSearch.png`。
- 真实收款写入已在本轮之前的一次性项目 `daily-shop-v4race` 验证：1001083 变为 COMPLETED/39.80，1001084 保持 PENDING/NULL（`docs/evidence-v4/settlement-target-db.txt`）；本轮未向任何保护库写入。

## 三、交付包与演练

- `scripts/package_source.py` 保留全部日志排除规则，仅新增五份白名单文本并在打包时脱敏：`docs/evidence-v4/pitr-success.log`、`pitr-failure.log`、`race-check.log`、`cursor-ui-check.log`、`integrated-browser.log`；同时排除旧天池样本描述目录 `data/manifests`、`data/prepared` 与 replay SQL。打包后自动打开压缩包校验五份日志存在、可读、无密钥/令牌，且不存在其他 `.log`；最终 SHA-256 写入包外 `daily-shop-source.zip.sha256`。结果见 `docs/evidence-v5/package-check.txt`、`package-summary.txt`。
- `scripts/drill_replication_v3.py` 已增加暂停后第二个唯一标记：暂停后断言主库 1/从库 0，`try/finally` 恢复后断言主从各 1、线程 Yes、延迟 0、首标记已同步，并断言概览/助手读从。**未在保护库或当前低资源环境执行**：当前 AIO 余量读数见 `docs/evidence-v5/aio-status.txt`，低于脚本 256 门限；按要求未停其他服务、未删卷，本项新增强化标记演练标记为未验证。此前一次性环境的主从暂停/回主/追平证据保留在 `docs/evidence-v4/replication-drill.txt`；PITR 三条标记恢复与百万库全备恢复为两件独立事项，证据 `docs/evidence-v4/pitr-success.log`、`pitr-failure.log`，不混为一次百万订单重放。

## 未验证 / 边界

- 真实模型本轮未重新调用；模型与规则共用解析/校验的实际模型路径需获得授权并在隔离环境验证。
- AIO 余量不足，第二标记复制演练未执行；未停止保护服务或删卷。
- Kubernetes 仅静态校验，未部署真实集群。
- 25 张商品图未改动；未重做百万生成器；未提交、未推送。
