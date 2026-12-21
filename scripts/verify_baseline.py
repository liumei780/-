#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""百万历史基线核验：现场核验 SQL、批次对账、来源分离、抽样校验。"""
import os
import sys

import pymysql

DB = dict(host=os.environ.get("DB_HOST", "127.0.0.1"),
          port=int(os.environ.get("MYSQL_PRIMARY_PORT", "3308")),
          user=os.environ.get("DB_USER", "shop"),
          password=os.environ.get("DB_PASSWORD", "CHANGE_ME_BEFORE_USE"),
          database="daily_shop", charset="utf8mb4", autocommit=True)
OUT = os.path.join(os.environ.get("EVIDENCE_DIR", "evidence"), "index", "baseline_verification.txt")
LINES = []


def log(msg=""):
    print(msg)
    LINES.append(str(msg))


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    conn = pymysql.connect(**DB)
    cur = conn.cursor()
    log("== Baseline verification ==")

    queries = [
        ("来源计数", "SELECT source, COUNT(*) AS cnt FROM behavior_event GROUP BY source"),
        ("TIANCHI 总数与唯一 event_key",
         "SELECT COUNT(*) AS cnt, COUNT(DISTINCT event_key) AS distinct_key "
         "FROM behavior_event WHERE source='TIANCHI'"),
        ("TIANCHI 四类行为",
         "SELECT event_type, COUNT(*) AS cnt FROM behavior_event "
         "WHERE source='TIANCHI' GROUP BY event_type ORDER BY event_type"),
        ("批次对账",
         "SELECT id, status, read_count, reject_count, published_count, "
         "TIMESTAMPDIFF(SECOND, started_at, finished_at) AS seconds "
         "FROM import_batch ORDER BY id DESC"),
        ("时间窗口",
         "SELECT MIN(event_at), MAX(event_at) FROM behavior_event WHERE source='TIANCHI'"),
        ("空标识检查",
         "SELECT COUNT(*) FROM behavior_event WHERE source='TIANCHI' "
         "AND (subject_key IS NULL OR subject_key='' OR item_key IS NULL OR item_key='' "
         "OR category_key IS NULL OR category_key='')"),
        ("event_key 长度异常",
         "SELECT COUNT(*) FROM behavior_event WHERE source='TIANCHI' AND CHAR_LENGTH(event_key) <> 64"),
        ("LIVE 批次约束",
         "SELECT COUNT(*) FROM behavior_event WHERE source='LIVE' AND batch_id IS NOT NULL"),
    ]
    for title, sql in queries:
        log("")
        log(f"-- {title}")
        log(sql)
        cur.execute(sql)
        rows = cur.fetchall()
        for row in rows:
            log("   " + " | ".join("NULL" if v is None else str(v) for v in row))

    cur.execute("SELECT COUNT(*) FROM behavior_event WHERE source='TIANCHI'")
    total = cur.fetchone()[0]
    cur.execute("SELECT COUNT(DISTINCT event_key) FROM behavior_event WHERE source='TIANCHI'")
    distinct = cur.fetchone()[0]
    cur.execute("SELECT COALESCE(SUM(cnt),0) FROM (SELECT COUNT(*) cnt FROM behavior_event "
                "WHERE source='TIANCHI' GROUP BY event_type) t")
    type_sum = cur.fetchone()[0]
    cur.execute("SELECT COALESCE(MAX(published_count),0) FROM import_batch WHERE status='SUCCESS'")
    published = cur.fetchone()[0]
    assert total == 1_000_000, total
    assert distinct == 1_000_000, distinct
    assert type_sum == 1_000_000, type_sum
    assert published == 1_000_000, published
    log("")
    log("[PASS] TIANCHI = 1,000,000 行；event_key 唯一数 = 1,000,000；四类之和 = 1,000,000；"
        "批次 published_count = 1,000,000")

    log("")
    log("-- 热门用户（现场样本）")
    cur.execute("SELECT subject_key, COUNT(*) c FROM behavior_event WHERE source='TIANCHI' "
                "GROUP BY subject_key ORDER BY c DESC, subject_key LIMIT 5")
    for row in cur.fetchall():
        log(f"   user={row[0]} events={row[1]:,}")

    log("")
    log("-- 热门类目（现场样本）")
    cur.execute("SELECT category_key, COUNT(*) c FROM behavior_event WHERE source='TIANCHI' "
                "GROUP BY category_key ORDER BY c DESC, category_key LIMIT 5")
    for row in cur.fetchall():
        log(f"   category={row[0]} events={row[1]:,}")

    log("")
    log("-- 抽样：前 3 条事件")
    cur.execute("SELECT id, subject_key, item_key, category_key, event_type, event_at, event_key "
                "FROM behavior_event WHERE source='TIANCHI' ORDER BY id LIMIT 3")
    for row in cur.fetchall():
        log("   " + " | ".join(str(v) for v in row))

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(LINES) + "\n")
    print(f"evidence -> {OUT}")
    cur.close()
    conn.close()


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
