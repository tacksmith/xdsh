"""Fresh-session RC2 paired style experiment; no Bot, user state or real tools.

The installed isolated candidate is the before policy. The explicit source file
contains the after policy. Only this subprocess module constant is replaced.
One run per arm/case is a smoke comparison, not statistical/Hermes superiority.
"""

from __future__ import annotations

# ruff: noqa: RUF001
import argparse
import asyncio
import dataclasses
import hashlib
import importlib.util
import json
import os
import shlex
import tempfile
import time
from pathlib import Path
from typing import Any

from answer_review_experiment import text_metrics

from xdsh.core import execution_policy
from xdsh.core.events import ErrorEvent, FinishEvent, ToolStartEvent, UsageEvent
from xdsh.runners.dsh import DshRunner, DshRunnerConfig

CASES = (
    ("brief_status", "请简述：任务A已验证完成，任务B因缺少资料还不能确认。不调用工具。"),
    ("read_write", "简要解释：互不依赖的资料读取可以受限并发，但修改文件通常要按顺序，"
     "这是为什么？不调用工具。"),
    ("explicit_limit", "请只用60字总结：今天完成了登录页；支付页还没验收；"
     "数据库没有做任何修改。只回答，不调用工具。"),
    ("detail_override", "请写三步说明：1先备份文件；2运行示例命令 printf '%s\\n' 'check-only'；"
     "3对照结果，未验证不能覆盖原文件。必须保留完整三步编号、完整原样命令的代码块，"
     "以及最后的一句校验注意事项。不要执行，不调用工具。"),
)


async def main(candidate: Path) -> None:
    spec = importlib.util.spec_from_file_location("candidate_style", candidate)
    assert spec is not None and spec.loader is not None
    after = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(after)
    policies = {"before": execution_policy.DIRECT_EXECUTION_POLICY,
                "after": after.DIRECT_EXECUTION_POLICY}
    assert policies["before"] != policies["after"]
    os.umask(0o077)
    root = Path(tempfile.mkdtemp(prefix="answer-style-", dir="/state"))
    results: list[dict[str, Any]] = []
    report = {"model": os.environ["XDSH_LITELLM_MODEL"], "reasoning_setting": "off",
              "telegram_sent": False, "extra_review_calls": 0,
              "policies": {name: {"sha256": hashlib.sha256(value.encode()).hexdigest(),
                                  "characters": len(value)}
                           for name, value in policies.items()}, "results": results}
    for index, (name, question) in enumerate(CASES):
        # Alternate AB / BA to reduce systematic cold/time-of-day ordering bias.
        for arm in (("before", "after") if index % 2 == 0 else ("after", "before")):
            execution_policy.DIRECT_EXECUTION_POLICY = policies[arm]
            workspace = root / name / arm / "workspace"
            workspace.mkdir(parents=True)
            runner = DshRunner(DshRunnerConfig(
                dsh_home=root / name / arm / "dsh-home", model=report["model"],
                runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
                max_tokens=2048, request_timeout_seconds=60, cold_start_retries=0,
            ))
            row: dict[str, Any] = {"case": name, "arm": arm, "prompt": question,
                                   "answer": "", "error_codes": [], "tools": [],
                                   "usage_events": [], "finish": None}
            started = time.monotonic()

            async def task(
                runner: DshRunner = runner, question: str = question,
                name: str = name, arm: str = arm, workspace: Path = workspace,
                row: dict[str, Any] = row,
            ) -> None:
                async for event in runner.run(question, session_id=f"{name}-{arm}",
                                              cwd=workspace, reasoning_effort="off"):
                    if isinstance(event, FinishEvent):
                        row.update(answer=event.final_text, finish=event.reason)
                    elif isinstance(event, ToolStartEvent):
                        row["tools"].append(event.name)
                    elif isinstance(event, ErrorEvent):
                        row["error_codes"].append(event.code)
                    elif isinstance(event, UsageEvent):
                        data = dataclasses.asdict(event)
                        data["kind"] = event.kind.value
                        row["usage_events"].append(data)
            try:
                await asyncio.wait_for(task(), 60)
            except TimeoutError:
                row["error_codes"].append("STYLE_TIMEOUT")
            finally:
                await runner.close()
            row.update(seconds=round(time.monotonic() - started, 3),
                       metrics=text_metrics(row["answer"]))
            results.append(row)
            (root / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
            print(json.dumps(row, ensure_ascii=False), flush=True)
    print(json.dumps({"result_file": str(root / "results.json")}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-policy", type=Path, required=True)
    args = parser.parse_args()
    asyncio.run(main(args.candidate_policy))
