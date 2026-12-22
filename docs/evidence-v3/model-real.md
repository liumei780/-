# 真实模型调用记录（隔离小样环境）

- 环境：临时全新隔离环境 `daily-shop-v4smoke2`（5788/58375/55453），小样 1,000 历史单 + 84 演示单 + 旧单 24；密钥只写入该临时目录未跟踪的本地 `.env.smoke`，未写入源码、日志、截图或压缩包，验证后已从该本地文件移除。
- 配置：`MODEL_BASE_URL=https://api.deepseek.com`、`MODEL_NAME=deepseek-chat`。
- 实际接口返回 `engine=model`、`degraded=false`；工具调用与结果见 `model-real.json`、`model-real-latest.json`（最新代码重测）。
- 已验证：
  - 显式日期“2026年12月1日抽纸加购多少次？” → `countByType(itemKey=1,type=cart)`，回答商品编号/次数与 SQL 一致；
  - “哪个分类购买最多” → `topCategories` 中文分类名；
  - “购买量最多的三个商品” → `topProducts`，明确是购买行为事件条数而非实售件数；
  - 无记录日 2026-12-14 → 明确没有购买记录，未编造高峰；
  - 页面结构化上下文（时间、行为、分类、用户、19 时）→ `countByType` 带 `categoryKey/subjectKey/hour`，回答包含实际范围与筛选；
  - 页面选中抽纸时问“咖啡加购多少次？” → 模型路径经统一未知商品预校验返回“本店未找到商品咖啡”，未被页面商品替代。
- 边界：模型输出仍可能把分类编号与中文名称混排（最新版已注入 categories 目录；真实调用以实际返回为准），不把规则/替身测试当作真实模型验证。
