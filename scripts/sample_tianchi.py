#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
天池数据集 649（淘宝用户行为）百万行基线采样。

规则（与设计书一致）：
1. 流式读取原始 UserBehavior.csv，校验 5 列、正整数标识、四类行为、时间窗；
2. 对有效行做蓄水池抽样，恰好抽取 1,000,000 行，固定种子 20261208；
3. 输出按原始行号升序，保留原始行号，供 event_key 由「原文件 SHA-256 + 行号」生成；
4. 生成 manifest（源文件摘要、有效/拒绝行数、样本摘要、种子、窗口、运行环境）。

用法：
    python -I scripts/sample_tianchi.py
可选：
    --raw data/raw/UserBehavior.csv
    --out-dir data/prepared
"""
import argparse
import hashlib
import json
import os
import platform
import random
import sys
import time
from datetime import datetime, timezone

SEED = 20261208
SAMPLE_ROWS = 1_000_000
# 北京时间 2017-11-25 00:00:00 ~ 2017-12-04 00:00:00（左闭右开）
WINDOW_START = int(datetime(2017, 11, 24, 16, 0, 0, tzinfo=timezone.utc).timestamp())
WINDOW_END = int(datetime(2017, 12, 3, 16, 0, 0, tzinfo=timezone.utc).timestamp())
BEHAVIORS = {b"pv": 0, b"fav": 1, b"cart": 2, b"buy": 3}
BEHAVIOR_NAMES = ["pv", "fav", "cart", "buy"]
RULE_VERSION = "v1"
SCRIPT_VERSION = "sample_tianchi.py/1.0.0"


def iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", default="data/raw/UserBehavior.csv")
    parser.add_argument("--out-dir", default="data/prepared")
    parser.add_argument("--sample-rows", type=int, default=SAMPLE_ROWS)
    args = parser.parse_args()

    if not os.path.isfile(args.raw):
        print(f"raw file not found: {args.raw}", file=sys.stderr)
        return 2
    os.makedirs(args.out_dir, exist_ok=True)
    os.makedirs("data/manifests", exist_ok=True)

    k = args.sample_rows
    rng = random.Random(SEED)
    reservoir = []
    digest = hashlib.sha256()
    valid = 0
    rejected = 0
    total_lines = 0
    min_ts = None
    max_ts = None
    start = time.time()
    raw_size = os.path.getsize(args.raw)

    with open(args.raw, "rb") as f:
        for line_no, raw_line in enumerate(f, start=1):
            digest.update(raw_line)
            total_lines += 1
            line = raw_line.strip()
            if not line:
                rejected += 1
                continue
            if line_no == 1 and line.lower().startswith(b"user_id"):
                # 兼容带表头的镜像文件；不计有效也不计拒绝
                total_lines -= 1
                continue
            parts = line.split(b",")
            if len(parts) != 5:
                rejected += 1
                continue
            try:
                user_id = int(parts[0])
                item_id = int(parts[1])
                category_id = int(parts[2])
                behavior = BEHAVIORS.get(parts[3].strip())
                ts = int(parts[4])
                if user_id <= 0 or item_id <= 0 or category_id <= 0 or behavior is None:
                    raise ValueError
                if ts < WINDOW_START or ts >= WINDOW_END:
                    raise ValueError
            except (ValueError, TypeError):
                rejected += 1
                continue

            valid += 1
            if min_ts is None or ts < min_ts:
                min_ts = ts
            if max_ts is None or ts > max_ts:
                max_ts = ts
            record = (line_no, user_id, item_id, category_id, behavior, ts)
            if len(reservoir) < k:
                reservoir.append(record)
            else:
                j = rng.randrange(valid)
                if j < k:
                    reservoir[j] = record

            if line_no % 10_000_000 == 0:
                elapsed = time.time() - start
                print(f"  scanned {line_no:,} lines, valid={valid:,}, "
                      f"rejected={rejected:,}, elapsed={elapsed:.1f}s", flush=True)

    if valid < k:
        print(f"valid rows {valid} < required {k}", file=sys.stderr)
        return 3

    reservoir.sort(key=lambda r: r[0])
    sample_name = f"tianchi_1m_seed{SEED}.csv"
    sample_path = os.path.join(args.out_dir, sample_name)
    sample_digest = hashlib.sha256()
    with open(sample_path, "wb") as out:
        for row_no, user_id, item_id, category_id, behavior, ts in reservoir:
            line = f"{row_no},{user_id},{item_id},{category_id},{BEHAVIOR_NAMES[behavior]},{ts}\n".encode()
            sample_digest.update(line)
            out.write(line)

    manifest = {
        "manifestId": f"tianchi-1m-{SEED}",
        "source": "TIANCHI",
        "dataset": "Taobao UserBehavior（天池数据集 649）",
        "sourceUrl": "https://tianchi.aliyun.com/dataset/649",
        "mirrorUrl": "https://www.kaggle.com/datasets/marwa80/userbehavior",
        "license": "CC BY-NC-SA 4.0（以数据集当时条款为准）",
        "obtainedAt": "2026-12-09",
        "rawFile": os.path.basename(args.raw),
        "rawFileSize": raw_size,
        "rawFileSha256": digest.hexdigest(),
        "seed": SEED,
        "ruleVersion": RULE_VERSION,
        "scriptVersion": SCRIPT_VERSION,
        "environment": f"Python {platform.python_version()} / {platform.platform()}",
        "observedFrom": iso(min_ts) if min_ts is not None else None,
        "observedTo": iso(max_ts) if max_ts is not None else None,
        "validRows": valid,
        "rejectedRows": rejected,
        "sampleRows": len(reservoir),
        "sampleFile": sample_name,
        "sampleSha256": sample_digest.hexdigest(),
        "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rawLines": total_lines,
    }
    manifest_path = os.path.join("data/manifests", f"{manifest['manifestId']}.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    # 同时放一份到 prepared 目录，符合“样本及 manifest 放在 data/prepared”的约定
    with open(os.path.join(args.out_dir, f"{manifest['manifestId']}.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    elapsed = time.time() - start
    print("-" * 72)
    print(f"raw lines       : {total_lines:,}")
    print(f"valid rows      : {valid:,}")
    print(f"rejected rows   : {rejected:,}")
    print(f"sample rows     : {len(reservoir):,}")
    print(f"observed window : {manifest['observedFrom']} .. {manifest['observedTo']} UTC")
    print(f"raw sha256      : {manifest['rawFileSha256']}")
    print(f"sample sha256   : {manifest['sampleSha256']}")
    print(f"sample file     : {sample_path}")
    print(f"manifest        : {manifest_path}")
    print(f"elapsed         : {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
