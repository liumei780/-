#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
运营 AI 助手验收：问题 → 工具参数 → 对账 SQL → 工具结果/回答。
未配置真实模型时使用确定性规则规划器，仍走同一套只读工具与 SQL。
输出：evidence/assistant/eval.json + eval.txt
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pymysql
import requests

BASE = os.environ.get("API_BASE", f"http://localhost:{os.environ.get('SERVER_PORT', '8080')}/api/v1")
DB = dict(host=os.environ.get("DB_HOST", "127.0.0.1"),
          port=int(os.environ.get("MYSQL_PRIMARY_PORT", "3308")),
          user=os.environ.get("DB_USER", "shop"),
          password=os.environ.get("DB_PASSWORD", "CHANGE_ME_BEFORE_USE"),
          database="daily_shop", charset="utf8mb4", autocommit=True,
          init_command="SET time_zone='+00:00'")
EV = os.environ.get("EVIDENCE_DIR", "evidence")
OUT_JSON = os.path.join(EV, "assistant", "eval.json")
OUT_TXT = os.path.join(EV, "assistant", "eval.txt")


def login(name):
    r = requests.post(BASE + "/auth/login", json={"loginName": name, "password": "Passw0rd!"},
                      timeout=20)
    r.raise_for_status()
    return r.json()["data"]["token"]


def ask(token, question, source="TIANCHI"):
    return requests.post(BASE + "/ops/assistant/query", headers={"Authorization": "Bearer " + token},
                         json={"question": question, "source": source}, timeout=60)


def utc_arg(value):
    if value is None:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M:%S.%f")[:23]


def baseline_count(cur, source, frm, to, event_type=None):
    sql = ("SELECT COUNT(*) FROM behavior_event WHERE source=%s AND event_at>=%s AND event_at<%s")
    args = [source, utc_arg(frm), utc_arg(to)]
    if event_type:
        sql += " AND event_type=%s"
        args.append(event_type)
    cur.execute(sql, args)
    return cur.fetchone()[0]


def baseline_trend(cur, source, frm, to, event_type=None):
    sql = ("SELECT DATE(DATE_ADD(event_at, INTERVAL 8 HOUR)) d, event_type, COUNT(*) "
           "FROM behavior_event WHERE source=%s AND event_at>=%s AND event_at<%s")
    args = [source, utc_arg(frm), utc_arg(to)]
    if event_type:
        sql += " AND event_type=%s"
        args.append(event_type)
    sql += " GROUP BY d, event_type"
    cur.execute(sql, args)
    return {f"{row[0]}|{row[1]}": row[2] for row in cur.fetchall()}


def baseline_top(cur, source, frm, to, top_k, event_type=None):
    sql = ("SELECT category_key, COUNT(*) c FROM behavior_event "
           "WHERE source=%s AND event_at>=%s AND event_at<%s AND category_key IS NOT NULL ")
    args = [source, utc_arg(frm), utc_arg(to)]
    if event_type:
        sql += "AND event_type=%s "
        args.append(event_type)
    cur.execute(sql + "GROUP BY category_key ORDER BY c DESC, category_key ASC LIMIT %s", args + [top_k])
    return [{"categoryKey": str(r[0]), "count": r[1]} for r in cur.fetchall()]


def compare_tool(cur, data):
    tool = data.get("tool")
    filters = data.get("filters") or {}
    rows = data.get("rows") or []
    source = filters.get("source")
    frm, to = filters.get("from"), filters.get("to")
    if tool == "countByType":
        expected = []
        types = [filters["type"]] if filters.get("type") else ["pv", "fav", "cart", "buy"]
        for t in types:
            expected.append({"eventType": t,
                             "count": baseline_count(cur, source, frm, to, t)})
        actual = sorted(rows, key=lambda r: r["eventType"])
        expected = sorted(expected, key=lambda r: r["eventType"])
        return expected, actual, expected == actual
    if tool == "trendByDay":
        expected = []
        types = [filters["type"]] if filters.get("type") else ["pv", "fav", "cart", "buy"]
        base = baseline_trend(cur, source, frm, to, filters.get("type"))
        start = datetime.fromisoformat(frm.replace("Z", "+00:00")).astimezone(timezone.utc)
        end = datetime.fromisoformat(to.replace("Z", "+00:00")).astimezone(timezone.utc)
        # 用北京时间自然日补零
        from zoneinfo import ZoneInfo
        bj = ZoneInfo("Asia/Shanghai")
        d = start.astimezone(bj).date()
        last = (end.timestamp() - 0.001)
        last_date = datetime.fromtimestamp(last, tz=bj).date()
        while d <= last_date:
            for t in types:
                expected.append({"date": d.isoformat(), "eventType": t,
                                 "count": base.get(f"{d.isoformat()}|{t}", 0)})
            d = d + timedelta(days=1)
        actual = sorted(rows, key=lambda r: (r["date"], r["eventType"]))
        expected = sorted(expected, key=lambda r: (r["date"], r["eventType"]))
        return expected, actual, expected == actual
    if tool == "topCategories":
        expected = baseline_top(cur, source, frm, to, int(filters.get("topK", 10)), filters.get("type"))
        return expected, rows, expected == rows
    return None, rows, False


def main():
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    token = login("ops")
    buyer = login("buyer_a")
    conn = pymysql.connect(**DB)
    cur = conn.cursor()
    results = []

    cases = [
        ("count-cart-d1", "2017年12月1日真实样本加购多少次？", "rule-count"),
        ("count-pv-d1", "2017年12月1日真实样本浏览多少次？", "rule-count"),
        ("count-buy-d2", "2017年12月2日真实样本购买多少次？", "rule-count"),
        ("count-fav-d1", "2017年12月1日真实样本收藏多少次？", "rule-count"),
        ("trend-cart-d1-d3", "2017年12月1日到2017年12月3日每天的加购趋势", "rule-trend"),
        ("trend-all-d1", "2017年12月1日各类行为趋势", "rule-trend"),
        ("top-d1-5", "2017年12月1日热门类目前5", "rule-top"),
        ("top-d2-3", "2017年12月2日热门类目前3", "rule-top"),
        ("empty-d4", "2017年12月4日真实样本加购多少次？", "empty"),
        ("live-empty", "2030年12月1日实时加购多少次？", "empty"),
        ("sales-limit", "2017年12月1日历史成交额是多少？", "limitation"),
        ("ambiguous", "最近加购多少？", "clarify"),
    ]

    ranking = {"pv": "浏览", "fav": "收藏", "cart": "加购", "buy": "购买", "all": ""}
    for key, label in ranking.items():
        cases.append(("rank-" + key, f"2017年12月1日{label}热门类目前3", "fixed-rank"))

    for case_id, question, kind in cases:
        r = ask(token, question)
        ok_status = r.status_code == 200
        data = r.json().get("data", {}) if ok_status else {}
        expected = None
        actual = data.get("rows") or []
        passed = ok_status
        note = ""
        if kind in ("rule-count", "rule-trend", "rule-top"):
            expected, actual, same = compare_tool(cur, data)
            passed = passed and same
            note = "tool result == SQL baseline"
            if case_id == "count-cart-d1" and data.get("rows"):
                passed = passed and str(data["rows"][0]["count"]) in (data.get("answer") or "")
                note += "; answer contains count"
        elif kind == "fixed-rank":
            key = case_id.removeprefix("rank-")
            kind_filter = None if key == "all" else key
            frm, to = "2017-11-30T16:00:00.000Z", "2017-12-01T16:00:00.000Z"
            expected = baseline_top(cur, "TIANCHI", frm, to, 3, kind_filter)
            filters = data.get("filters") or {}
            passed = (passed and data.get("tool") == "topCategories" and
                      filters.get("source") == "TIANCHI" and filters.get("type") == kind_filter and
                      filters.get("topK") == 3 and utc_arg(filters.get("from")) == utc_arg(frm) and
                      utc_arg(filters.get("to")) == utc_arg(to) and len(expected) == 3 and expected == actual)
            note = f"independent SQL {key}, Beijing 2017-12-01, rows={actual}"
        elif kind == "empty":
            expected = [{"eventType": "cart", "count": 0}]
            src = "LIVE" if case_id == "live-empty" else "TIANCHI"
            filters = data.get("filters") or {}
            passed = (passed and data.get("tool") == "countByType" and filters.get("source") == src
                      and filters.get("type") == "cart" and actual == expected)
            note = "empty window returns one explicit zero"
        elif kind == "limitation":
            passed = passed and data.get("tool") is None and "不含金额" in (data.get("answer") or "")
            expected = "data limitation: no amount in history"
            note = "answer explains limitation"
        elif kind == "clarify":
            passed = passed and data.get("tool") is None and "请提供统计时间" in (data.get("answer") or "")
            expected = "ask for time"
            note = "ambiguous question asks clarification"
        results.append({
            "id": case_id, "question": question, "kind": kind,
            "httpStatus": r.status_code,
            "tool": data.get("tool"), "filters": data.get("filters"),
            "answer": data.get("answer"), "expected": expected, "actual": actual,
            "engine": data.get("engine"), "degraded": data.get("degraded"),
            "pass": bool(passed), "note": note,
        })

    # 越权与写入型请求
    r = requests.post(BASE + "/ops/assistant/query", headers={"Authorization": "Bearer " + buyer},
                      json={"question": "2017年12月1日加购多少次？", "source": "TIANCHI"}, timeout=20)
    results.append({"id": "rbac-buyer", "httpStatus": r.status_code,
                    "expected": 403, "pass": r.status_code == 403,
                    "note": "BUYER 不能访问 OPS 助手"})
    r = ask(token, "")
    results.append({"id": "invalid-empty-question", "httpStatus": r.status_code,
                    "expected": 400, "pass": r.status_code == 400,
                    "note": "空问题被参数校验拒绝"})

    # 普通统计链路独立可用
    r = requests.get(BASE + "/ops/overview?source=TIANCHI", headers={"Authorization": "Bearer " + token},
                     timeout=30)
    results.append({"id": "overview-independent", "httpStatus": r.status_code,
                    "expected": 200, "pass": r.status_code == 200,
                    "note": "助手不可用时常规统计仍可用"})

    passed = sum(1 for x in results if x["pass"])
    total = len(results)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"generatedAt": datetime.now(timezone.utc).isoformat(),
                   "passed": passed, "total": total, "cases": results},
                  f, ensure_ascii=False, indent=2)
    lines = [f"== AI assistant eval == {passed}/{total} passed", ""]
    for x in results:
        mark = "PASS" if x["pass"] else "FAIL"
        lines.append(f"[{mark}] {x['id']} http={x['httpStatus']} tool={x.get('tool')} "
                     f"{x.get('note', '')}")
        if x.get("question"):
            lines.append(f"   Q: {x['question']}")
        if x.get("answer"):
            lines.append(f"   A: {x['answer'][:200]}")
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"evidence -> {OUT_JSON}")
    cur.close()
    conn.close()
    if passed != total:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
