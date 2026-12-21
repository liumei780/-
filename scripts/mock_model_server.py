#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
最小 OpenAI-compatible 模型替身，仅用于验证后端“模型 → 工具调用 → 工具结果 → 回答”链路。
它不是真实模型；真实演示请配置 MODEL_BASE_URL/MODEL_NAME/MODEL_API_KEY。

用法：python -I scripts/mock_model_server.py [port]
环境：MOCK_DELAY 秒（模拟超时）
"""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DELAY = float(os.environ.get("MOCK_DELAY", "0"))


def tool_call(question: str):
    if "趋势" in question or "每天" in question:
        name = "trendByDay"
    elif "类目" in question or "品类" in question:
        name = "topCategories"
    else:
        name = "countByType"
    args = {
        "source": "TIANCHI",
        "from": "2017-11-30T16:00:00Z",
        "to": "2017-12-01T16:00:00Z",
    }
    if "加购" in question:
        args["type"] = "cart"
    elif "收藏" in question:
        args["type"] = "fav"
    elif "购买" in question:
        args["type"] = "buy"
    elif "浏览" in question:
        args["type"] = "pv"
    if name == "topCategories":
        args["topK"] = 5
    return name, args


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stdout.write("[mock-model] " + (fmt % args) + "\n")
        sys.stdout.flush()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        if DELAY:
            time.sleep(DELAY)
        messages = body.get("messages", [])
        last = messages[-1] if messages else {}
        if last.get("role") == "tool":
            try:
                payload = json.loads(last.get("content", "{}"))
                rows = payload.get("rows") or []
                count = rows[0].get("count") if rows else 0
            except Exception:
                count = "未知"
            content = f"根据只读工具返回的 rows，统计结果为 {count}。数据来自 behavior_query 工具。"
            message = {"role": "assistant", "content": content}
            finish = "stop"
        else:
            question = ""
            for message in messages:
                if message.get("role") == "user":
                    question = message.get("content", "")
            name, args = tool_call(question)
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [{
                    "id": "call_mock_1",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}
                }]
            }
            finish = "tool_calls"
        response = {
            "id": "chatcmpl-mock",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": body.get("model", "mock"),
            "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        }
        data = json.dumps(response, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9099
    print(f"mock model listening on :{port}, delay={DELAY}s", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
