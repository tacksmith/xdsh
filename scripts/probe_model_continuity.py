"""Isolated real-provider, twelve-step model/tool continuity check.

Each tool result returns a fresh random input for the next call, so a model
must complete repeated dependent steps. This tests execution reliability, not
scientific quality or superiority to another Agent. No Telegram token is used.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import time
from collections import Counter
from pathlib import Path

from xdsh.core.events import ErrorEvent, FinishEvent, ToolStartEvent, UsageEvent
from xdsh.core.run_guard import GuardedRunner, RunGuardPolicy
from xdsh.runners.dsh import DshRunner, DshRunnerConfig

HELPER = '''import json, secrets, sys
from pathlib import Path
state = json.loads(Path("chain.json").read_text())
step, token = int(sys.argv[1]), sys.argv[2]
if step != state["step"] + 1 or token != state["token"]:
    raise SystemExit("Wrong predecessor; no state change")
state = {"step": step, "token": secrets.token_hex(12),
         "value": (state["value"] * 31 + step) % 1000003}
Path("chain.json").write_text(json.dumps(state))
with Path("calls.jsonl").open("a") as f:
    f.write(json.dumps({"step": step, "value": state["value"]}) + "\\n")
print(json.dumps(state))
'''


async def probe(root: Path, timeout: float) -> None:
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    work = root / "workspace"
    work.mkdir(mode=0o700)
    (work / "next_step.py").write_text(HELPER)
    (work / "chain.json").write_text(json.dumps({"step": 0, "token": "START", "value": 17}))
    runner = GuardedRunner(DshRunner(DshRunnerConfig(
        dsh_home=root / "home", model=os.environ["XDSH_LITELLM_MODEL"],
        runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
        stream_idle_timeout_seconds=float(os.environ.get(
            "XDSH_DSH_STREAM_IDLE_TIMEOUT_SECONDS", "150")),
    )), policy=RunGuardPolicy(max_model_steps=None, max_tool_calls=None, max_total_tokens=None))
    counts: Counter[str] = Counter()
    errors: list[str] = []
    finish = "missing"
    answer = ""
    started = time.monotonic()

    async def consume() -> None:
        nonlocal finish, answer
        task = (
            "这是隔离的12步执行稳定性检查, 不是代码开发。"
            "依次用bash执行 python3 next_step.py 步号 上一步token, "
            "第一步执行 python3 next_step.py 1 START。"
            "每次读取工具返回的token, 作为下一次调用的参数, 直到第12步。"
            "必须每步单独发起一次工具调用、等到结果后再决定下一次调用; "
            "不要使用程序或shell循环合并步骤, 不修改/读取脚本或状态文件。"
            "不要联网、安装、读取其他目录或做框架审计。完成后简短报告完成步数和最终value。"
        )
        async for event in runner.run(task, session_id="continuity", cwd=work,
                                      reasoning_effort="xhigh"):
            counts[event.kind.value] += 1
            if isinstance(event, ErrorEvent):
                errors.append(event.code)
            elif isinstance(event, FinishEvent):
                finish, answer = event.reason, event.final_text or ""
            elif isinstance(event, ToolStartEvent | UsageEvent):
                print(json.dumps({"elapsed_seconds": round(time.monotonic()-started, 1),
                                  "events": dict(counts)}), flush=True)

    try:
        await asyncio.wait_for(consume(), timeout=timeout)
    except TimeoutError:
        errors.append("PROBE_DEADLINE")
    finally:
        await runner.close()
    final = json.loads((work / "chain.json").read_text())
    calls = [json.loads(row) for row in (work / "calls.jsonl").read_text().splitlines()]
    expected = 17
    for step in range(1, 13):
        expected = (expected * 31 + step) % 1000003
    passed = (not errors and finish == "completed" and final["step"] == 12
              and final["value"] == expected and str(expected) in answer
              and [row["step"] for row in calls] == list(range(1, 13))
              and counts["tool_start"] >= 12 and counts["usage"] >= 12)
    result = {"passed": passed, "finish": finish, "errors": errors,
              "elapsed_seconds": round(time.monotonic()-started, 3),
              "events": dict(counts), "completed_steps": final["step"],
              "correct_value": final["value"] == expected,
              "deadline_seconds": timeout, "model": os.environ["XDSH_LITELLM_MODEL"]}
    (root / "result.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result), flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--timeout", type=float, default=480)
    args = parser.parse_args()
    asyncio.run(probe(args.root.resolve(), args.timeout))
