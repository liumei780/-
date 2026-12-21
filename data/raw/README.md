# 原始数据说明

本目录用于放置天池数据集 649 的原始文件 `UserBehavior.csv`（约 3.5GB，100,150,807 行），
**不提交到版本库**。课程机器上已下载并完成采样。

## 来源

- 官方页面：<https://tianchi.aliyun.com/dataset/649>
- 课程可用镜像：<https://www.kaggle.com/datasets/marwa80/userbehavior>
- 许可证：CC BY-NC-SA 4.0（以数据集当时条款为准）
- 取得日期：2026-12-09
- 原始文件大小：3,672,347,465 字节
- 原始文件 SHA-256：`46fdd7d389c1ddc7922eb7d9014af5573a4a3045da28c6c46197636873d8f1a9`

## 格式

五列、无表头、逗号分隔：

```
user_id,item_id,category_id,behavior_type,unix_timestamp
```

行为类型：`pv` / `fav` / `cart` / `buy`。
观察窗口（北京时间）：2017-11-25 00:00 ~ 2017-12-04 00:00。

## 复现

```bash
# 1) 将 UserBehavior.csv 放到本目录
# 2) 从项目根目录执行采样（固定种子 20261208，恰好 1,000,000 行）
python -I scripts/sample_tianchi.py
```

采样结果写入 `data/prepared/`，manifest 同时写入 `data/prepared/` 与 `data/manifests/`。
