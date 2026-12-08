"""One first-answer call per synthetic fixture; no tools or Telegram traffic."""
# ruff: noqa: RUF001
from __future__ import annotations

import argparse
import json
import os
import runpy
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from xdsh.core.execution_policy import DIRECT_EXECUTION_POLICY

CASES = (
    ("balance_unknown", "昨天余额120，今天90，不知道是否重置、补发或被其他设备使用。"
     "能否判断我一天消耗30，还能用三天？100字内，不调用工具。"),
    ("balance_known", "计量日志确认过去24小时消耗30，余额90，期间无重置或补发，"
     "也无其他使用者。只求按相同速率、不重置时的条件估算，不求保证。80字内。"),
    ("date_unknown", '完整JSON为{"time":{"2.8.1":"2026-06-01"},'
     '"published_at":"2026-06-01"}，没有字段定义。time["v2.8.1"]不存在，'
     '能否说没有版本记录？能否把published_at认作构建时间？100字内。'),
    ("date_defined", '文档明确规定built_at是UTC构建完成时间，published_at是UTC发布时间。'
     'JSON为{"built_at":"2026-06-01T01:00:00Z","published_at":"2026-06-02T02:00:00Z"}。'
     '请给出构建完成时间，别把有定义的信息说成未知。80字内。'),
    ("status_layout", "项目A：登录验收完成；支付验收进行中，林工负责；公告尚未开始，"
     "周工负责；上线日期未定。请用四行简报，只写已知状态，不推断整体是否顺利。"),
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--policy-file", type=Path)
    parser.add_argument("--gate-file", type=Path)
    args = parser.parse_args()
    gate = (runpy.run_path(str(args.gate_file))["with_evidence_decision_gate"]
            if args.gate_file else lambda value: value)
    policy = (runpy.run_path(str(args.policy_file))["DIRECT_EXECUTION_POLICY"]
              if args.policy_file else DIRECT_EXECUTION_POLICY)
    base = os.environ["XDSH_LITELLM_BASE_URL"]
    if urlsplit(base).hostname != "127.0.0.1":
        raise SystemExit("Only the isolated loopback gateway is allowed")
    root = Path(tempfile.mkdtemp(prefix="first-answer-evidence-", dir="/state"))
    rows = []
    with httpx.Client(timeout=45, trust_env=False, follow_redirects=False) as client:
        for name, question in CASES:
            started = time.monotonic()
            response = client.post(base + "/v1/messages", headers={
                "x-api-key": os.environ["XDSH_LITELLM_API_KEY"]}, json={
                "model": os.environ["XDSH_LITELLM_MODEL"], "max_tokens": 512,
                "stream": False, "system": policy,
                "messages": [{"role": "user", "content": gate(question)}],
            })
            response.raise_for_status()
            document = response.json()
            answer = "".join(block.get("text", "") for block in document.get("content", [])
                             if block.get("type") == "text")
            row = {"case": name, "answer": answer, "chars": len(answer),
                   "seconds": round(time.monotonic() - started, 3),
                   "usage": document.get("usage", {}), "stop_reason": document.get("stop_reason")}
            rows.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    (root / "results.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
