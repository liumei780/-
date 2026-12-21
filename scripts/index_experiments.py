#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
实验 A：索引设计、覆盖索引、DATE() 失效与深分页游标对比。
必须在 1,000,000 行 TIANCHI 基线导入后运行。

用法：python -I scripts/index_experiments.py
输出：evidence/index/index_experiments.txt
"""
import os
import statistics
import sys
import time
from datetime import datetime, timedelta

import pymysql

DB = dict(host=os.environ.get("DB_HOST", "127.0.0.1"),
          port=int(os.environ.get("MYSQL_PRIMARY_PORT", "3308")),
          user=os.environ.get("DB_USER", "shop"),
          password=os.environ.get("DB_PASSWORD", "CHANGE_ME_BEFORE_USE"),
          database="daily_shop", charset="utf8mb4", autocommit=True)
OUT = os.path.join(os.environ.get("EVIDENCE_DIR", "evidence"), "index", "index_experiments.txt")
LINES = []


def log(msg=""):
    print(msg)
    LINES.append(str(msg))


def connect():
    return pymysql.connect(**DB)


def fetch(cur, sql, args=None):
    cur.execute(sql, args or ())
    return cur.fetchall()


def explain(cur, sql, args, analyze=True):
    prefix = "EXPLAIN ANALYZE " if analyze else "EXPLAIN "
    cur.execute(prefix + sql, args or ())
    rows = cur.fetchall()
    cols = [d[0] for d in cur.description]
    if len(cols) == 1:
        return [str(row[0]) for row in rows]
    return [" | ".join(cols)] + [" | ".join("NULL" if v is None else str(v) for v in row) for row in rows]


def timed(cur, sql, args=None, runs=5):
    times = []
    for i in range(runs):
        start = time.perf_counter()
        cur.execute(sql, args or ())
        cur.fetchall()
        times.append((time.perf_counter() - start) * 1000)
    return statistics.median(times), times


def analyze(cur):
    cur.execute("ANALYZE TABLE behavior_event")
    cur.fetchall()


def index_exists(cur, name):
    cur.execute("SHOW INDEX FROM behavior_event WHERE Key_name=%s", (name,))
    return bool(cur.fetchall())


def main():

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from lab_guard import verified_lab as require_lab
    require_lab("index_experiments.py")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    admin_db = dict(DB, user=os.environ.get("DB_ADMIN_USER", "root"),
                    password=os.environ.get("DB_ADMIN_PASSWORD", "CHANGE_ME_BEFORE_USE"))
    conn = pymysql.connect(**(admin_db if "--physical" in sys.argv else DB))
    cur = conn.cursor()
    log(f"== Index / SQL experiments {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} ==")
    log(f"DB={DB['host']}:{DB['port']}")

    total = fetch(cur, "SELECT COUNT(*) FROM behavior_event WHERE source='TIANCHI'")[0][0]
    log(f"TIANCHI baseline rows: {total:,}")
    assert total == 1_000_000, "请先导入 100 万行基线"

    top_users = fetch(cur, """
        SELECT subject_key, COUNT(*) AS c
        FROM behavior_event
        WHERE source='TIANCHI'
        GROUP BY subject_key
        ORDER BY c DESC, subject_key
        LIMIT 5
    """)
    log("Top users:")
    for u, c in top_users:
        log(f"  subject_key={u} events={c:,}")
    user = str(top_users[0][0])
    user_count = top_users[0][1]

    bounds = fetch(cur, "SELECT MIN(event_at), MAX(event_at) FROM behavior_event "
                        "WHERE source='TIANCHI' AND subject_key=%s", (user,))[0]
    frm, to = bounds[0], bounds[1] + timedelta(milliseconds=1)
    log(f"user window: {frm} .. {to} (UTC), events={user_count:,}")

    base_sql = ("SELECT id, event_at FROM behavior_event "
                "WHERE source=%s AND subject_key=%s AND event_at>=%s AND event_at<%s "
                "ORDER BY event_at DESC, id DESC LIMIT 20")
    args = ("TIANCHI", user, frm, to)

    log("")
    log("--- 1. user page: with/without (source,subject_key,event_at,id) ---")
    assert index_exists(cur, "idx_behavior_user_time"), "missing required index"
    ignore_sql = base_sql.replace("FROM behavior_event ", "FROM behavior_event IGNORE INDEX (idx_behavior_user_time) ")
    indexed = fetch(cur, base_sql, args)
    assert indexed and indexed == fetch(cur, ignore_sql, args)
    log(f"IGNORE INDEX vs default: {len(indexed)} rows identical")
    for sql in (base_sql, ignore_sql):
        log(sql)
        for line in explain(cur, sql, args):
            log("  " + line)
    med_before, times_before = timed(cur, base_sql, args, 5)
    med_without, times_without = timed(cur, ignore_sql, args, 5)
    log(f"default median={med_before:.3f}ms, IGNORE INDEX median={med_without:.3f}ms")
    if "--physical" in sys.argv:
        # This optional branch requires the canonical index definition and lab credentials.
        cur.execute("SHOW INDEX FROM behavior_event WHERE Key_name='idx_behavior_user_time'")
        spec = sorted(cur.fetchall(), key=lambda r: r[3])
        assert [r[4] for r in spec] == ["source", "subject_key", "event_at", "id"]
        assert all(r[1] == 1 and r[5] == "A" and r[7] is None for r in spec)
        try:
            cur.execute("ALTER TABLE behavior_event DROP INDEX idx_behavior_user_time")
            assert fetch(cur, base_sql, args) == indexed
            log(f"physical drop median={timed(cur, base_sql, args, 5)[0]:.3f}ms")
        finally:
            if not index_exists(cur, "idx_behavior_user_time"):
                cur.execute("CREATE INDEX idx_behavior_user_time ON behavior_event(source, subject_key, event_at, id)")
            log(f"index restored: {index_exists(cur, 'idx_behavior_user_time')}")
    log(f"speedup (median): {med_without / med_before:.2f}x" if med_before > 0 else "n/a")

    log("")
    log("--- 2. covering index vs back-table (LIMIT 20) ---")
    cover_sql = ("SELECT id, event_at FROM behavior_event "
                 "WHERE source=%s AND subject_key=%s AND event_at>=%s AND event_at<%s "
                 "ORDER BY event_at DESC, id DESC LIMIT 20")
    back_sql = ("SELECT id, event_at, item_key FROM behavior_event "
                "WHERE source=%s AND subject_key=%s AND event_at>=%s AND event_at<%s "
                "ORDER BY event_at DESC, id DESC LIMIT 20")
    log("EXPLAIN covering:")
    for line in explain(cur, cover_sql, args, analyze=False):
        log("  " + line)
    log("EXPLAIN back-table:")
    for line in explain(cur, back_sql, args, analyze=False):
        log("  " + line)
    med_cover, _ = timed(cur, cover_sql, args, runs=7)
    med_back, _ = timed(cur, back_sql, args, runs=7)
    log(f"covering median={med_cover:.3f}ms, back-table median={med_back:.3f}ms")

    big_from = datetime(2017, 11, 25, 0, 0, 0)
    big_to = datetime(2017, 11, 26, 0, 0, 0)
    big_cover_sql = ("SELECT id, event_at FROM behavior_event USE INDEX (idx_behavior_source_time) "
                     "WHERE source=%s AND event_at>=%s AND event_at<%s "
                     "ORDER BY event_at DESC, id DESC LIMIT 2000")
    big_back_sql = ("SELECT id, event_at, item_key FROM behavior_event USE INDEX (idx_behavior_source_time) "
                    "WHERE source=%s AND event_at>=%s AND event_at<%s "
                    "ORDER BY event_at DESC, id DESC LIMIT 2000")
    big_args = ("TIANCHI", big_from, big_to)
    log("source-level 2000 rows, EXPLAIN covering:")
    for line in explain(cur, big_cover_sql, big_args, analyze=False):
        log("  " + line)
    log("source-level 2000 rows, EXPLAIN back-table:")
    for line in explain(cur, big_back_sql, big_args, analyze=False):
        log("  " + line)
    med_big_cover, _ = timed(cur, big_cover_sql, big_args, runs=5)
    med_big_back, _ = timed(cur, big_back_sql, big_args, runs=5)
    log(f"source-level 2000 rows: covering median={med_big_cover:.3f}ms, "
        f"back-table median={med_big_back:.3f}ms")

    log("")
    log("--- 3. DATE(event_at) vs half-open range ---")
    date_sql = ("SELECT id, event_at FROM behavior_event "
                "WHERE source=%s AND subject_key=%s AND DATE(event_at)=DATE(%s) "
                "ORDER BY event_at DESC, id DESC LIMIT 20")
    date_args = ("TIANCHI", user, frm)
    range_sql = ("SELECT id, event_at FROM behavior_event "
                 "WHERE source=%s AND subject_key=%s AND event_at>=%s AND event_at<%s "
                 "ORDER BY event_at DESC, id DESC LIMIT 20")
    day_start = frm.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    range_args = ("TIANCHI", user, day_start, day_end)
    date_args = ("TIANCHI", user, day_start)
    log("EXPLAIN ANALYZE DATE():")
    for line in explain(cur, date_sql, date_args):
        log("  " + line)
    log("EXPLAIN ANALYZE range:")
    for line in explain(cur, range_sql, range_args):
        log("  " + line)
    med_date, _ = timed(cur, date_sql, date_args, runs=5)
    med_range, _ = timed(cur, range_sql, range_args, runs=5)
    log(f"DATE() median={med_date:.3f}ms, range median={med_range:.3f}ms")

    src_date_sql = ("SELECT id, event_at FROM behavior_event "
                    "WHERE source=%s AND DATE(event_at)=%s "
                    "ORDER BY event_at DESC, id DESC LIMIT 20")
    src_range_sql = ("SELECT id, event_at FROM behavior_event "
                     "WHERE source=%s AND event_at>=%s AND event_at<%s "
                     "ORDER BY event_at DESC, id DESC LIMIT 20")
    src_day = datetime(2017, 11, 25, 0, 0, 0)
    src_next = datetime(2017, 11, 26, 0, 0, 0)
    log("source-level EXPLAIN ANALYZE DATE():")
    for line in explain(cur, src_date_sql, ("TIANCHI", src_day.date())):
        log("  " + line)
    log("source-level EXPLAIN ANALYZE range:")
    for line in explain(cur, src_range_sql, ("TIANCHI", src_day, src_next)):
        log("  " + line)
    med_src_date, _ = timed(cur, src_date_sql, ("TIANCHI", src_day.date()), runs=5)
    med_src_range, _ = timed(cur, src_range_sql, ("TIANCHI", src_day, src_next), runs=5)
    log(f"source-level DATE() median={med_src_date:.3f}ms, "
        f"source-level range median={med_src_range:.3f}ms")

    log("")
    log("--- 4. deep OFFSET vs keyset cursor ---")
    deep_sql = ("SELECT id, event_at FROM behavior_event "
                "WHERE source=%s ORDER BY event_at DESC, id DESC LIMIT 20 OFFSET 500000")
    deep_args = ("TIANCHI",)
    plan_deep = explain(cur, deep_sql, deep_args)
    log("EXPLAIN ANALYZE OFFSET 500000:")
    for line in plan_deep:
        log("  " + line)
    med_deep, times_deep = timed(cur, deep_sql, deep_args, runs=5)
    # 游标锚点必须是目标页的前一行：OFFSET 499999 取第 500000 行，
    # 严格小于该锚点后正好从 OFFSET 500000 的第 500001 行开始，保证两页逐行一致。
    anchor_rows = fetch(cur, "SELECT event_at, id FROM behavior_event WHERE source=%s "
                             "ORDER BY event_at DESC, id DESC LIMIT 1 OFFSET 499999", ("TIANCHI",))
    anchor_time, anchor_id = anchor_rows[0]
    cursor_sql = ("SELECT id, event_at FROM behavior_event "
                  "WHERE source=%s AND (event_at < %s OR (event_at = %s AND id < %s)) "
                  "ORDER BY event_at DESC, id DESC LIMIT 20")
    cursor_args = ("TIANCHI", anchor_time, anchor_time, anchor_id)
    plan_cursor = explain(cur, cursor_sql, cursor_args)
    log("EXPLAIN ANALYZE keyset cursor:")
    for line in plan_cursor:
        log("  " + line)
    med_cursor, times_cursor = timed(cur, cursor_sql, cursor_args, runs=5)
    deep_rows = fetch(cur, deep_sql, deep_args)
    cursor_rows = fetch(cur, cursor_sql, cursor_args)
    if deep_rows != cursor_rows:
        raise AssertionError("deep OFFSET page and keyset cursor page differ")
    log(f"anchor (OFFSET 499999): event_at={anchor_time}, id={anchor_id}")
    log(f"aligned pages: OFFSET 500000 first={deep_rows[0]}, last={deep_rows[-1]}")
    log(f"aligned pages: CURSOR    first={cursor_rows[0]}, last={cursor_rows[-1]}")
    log(f"page assertion: 20 rows, identical ordering and values = {deep_rows == cursor_rows}")
    log(f"OFFSET median={med_deep:.3f}ms runs={[round(x,3) for x in times_deep]} rows={len(deep_rows)}")
    log(f"CURSOR median={med_cursor:.3f}ms runs={[round(x,3) for x in times_cursor]} rows={len(cursor_rows)}")
    log(f"speedup (median): {med_deep / med_cursor:.2f}x" if med_cursor > 0 else "n/a")

    log("")
    log("--- 5. index size / table size / import batch ---")
    if "--physical" in sys.argv:
        sizes = fetch(cur, """
            SELECT index_name,
                   ROUND(SUM(stat_value) * @@innodb_page_size / 1024 / 1024, 2) AS size_mb
            FROM mysql.innodb_index_stats
            WHERE database_name='daily_shop' AND table_name='behavior_event'
              AND stat_name='size'
            GROUP BY index_name
            ORDER BY size_mb DESC
        """)
        for name, size in sizes:
            log(f"  index {name}: {size} MB")
    else:
        log("  Default read-only run reports aggregate index size from information_schema.")
    table_stats = fetch(cur, """
        SELECT table_rows,
               ROUND(data_length/1024/1024, 2) AS data_mb,
               ROUND(index_length/1024/1024, 2) AS index_mb
        FROM information_schema.tables
        WHERE table_schema='daily_shop' AND table_name='behavior_event'
    """)
    log(f"  table rows~={table_stats[0][0]:,}, data={table_stats[0][1]}MB, index={table_stats[0][2]}MB")
    batches = fetch(cur, """
        SELECT id, status, read_count, reject_count, published_count,
               TIMESTAMPDIFF(SECOND, started_at, finished_at) AS seconds
        FROM import_batch ORDER BY id DESC LIMIT 3
    """)
    for b in batches:
        log(f"  batch #{b[0]} status={b[1]} read={b[2]} reject={b[3]} published={b[4]} seconds={b[5]}")

    log("")
    log("== summary ==")
    log(f"user_page_index_speedup_median_x={med_without / med_before:.2f}")
    log(f"covering_vs_backtable_median_ms={med_cover:.3f}/{med_back:.3f}")
    log(f"source_covering_vs_backtable_median_ms={med_big_cover:.3f}/{med_big_back:.3f}")
    log(f"date_vs_range_median_ms={med_date:.3f}/{med_range:.3f}")
    log(f"source_date_vs_range_median_ms={med_src_date:.3f}/{med_src_range:.3f}")
    log(f"deep_offset_vs_cursor_median_ms={med_deep:.3f}/{med_cursor:.3f}")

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
