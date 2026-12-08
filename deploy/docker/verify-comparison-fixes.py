"""Synthetic RC2 acceptance; isolated state, no Telegram or user files.

Use through rc2-test-entry.py. Only schema-bounded results are printed, never
reasoning, credentials, environment dumps or upstream error bodies.
"""
# ruff: noqa: RUF001
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shlex
import tempfile
import time
from pathlib import Path
from typing import cast

from xdsh.core.answer_contract import format_answer
from xdsh.core.events import ErrorEvent, FinishEvent, ToolResultEvent, ToolStartEvent
from xdsh.core.product_control import ProductSessionControl, TurnUsage, redact_sensitive_text
from xdsh.core.run_guard import GuardedRunner
from xdsh.core.runner import REASONING_EFFORTS, ReasoningEffort
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


async def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="comparison-", dir="/state"))
    control = ProductSessionControl(root / "product")
    model = os.environ["XDSH_LITELLM_MODEL"]
    raw_effort = os.environ.get("XDSH_ACCEPTANCE_EFFORT", "off")
    if raw_effort not in REASONING_EFFORTS:
        raise ValueError("invalid acceptance effort")
    effort = cast(ReasoningEffort, raw_effort)
    control.record_turn("resume", user_text="虚构温州事项已完成", assistant_text="已完成",
                        model=model, usage=TurnUsage(), succeeded=True)
    control.record_turn("resume", user_text="不使用工具，最终回复必须恰好是两个汉字：宁波。",
                        assistant_text="", model=model, usage=TurnUsage(), succeeded=False)
    control.compact("resume")
    cases = (
        ("resume", "继续"),
        ("json", '仅输出一个合法JSON对象，不使用Markdown代码框。字段ready为false，'
         'deployed为null，facts为数组["支付回归未通过","发布需回归通过"]。不调用工具。'),
        ("artifact", "完成下列任务，文件仅限当前工作区。\n"
         "1. 读取原文件orders.json，修复尾逗号后保存为fixed.json，不改原文件。\n"
         "2. 找出重复id，输出report.json，字段duplicate_ids必须是重复id数组。\n"
         "3. 在report.json记录原文件source_before_sha256和source_after_sha256。\n"
         "4. 回读两个输出文件验证。最后简短说明结果，不需要联网。"),
    )
    all_passed = True
    for name, request in cases:
        if os.environ.get("XDSH_ACCEPTANCE_CASE") not in (None, name):
            continue
        workspace = root / name
        workspace.mkdir()
        original = b'[{"id":"A"},{"id":"B"},{"id":"A"},]'
        (workspace / "orders.json").write_bytes(original)
        digest = hashlib.sha256(original).hexdigest()
        contract_enabled = name == "artifact" and os.environ.get("XDSH_ACCEPTANCE_CONTRACT") == "1"
        if contract_enabled:
            spec = {"unchanged": ["orders.json"], "json": [{"path": "report.json",
                    "equals": {"/duplicate_ids": ["A"]}, "source_sha256": {
                        "/source_before_sha256": "orders.json",
                        "/source_after_sha256": "orders.json"}}]}
            request = "XDSH-VERIFY: " + json.dumps(spec) + "\n" + request
        prepared = control.prepare_task(name, request, workspace=workspace)
        runner = GuardedRunner(DshRunner(DshRunnerConfig(
            dsh_home=root / (name + "-dsh"), model=model,
            runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
            stream_idle_timeout_seconds=60,
        )))
        answer = ""
        completed = False
        calls = errors = 0
        started = time.monotonic()

        async def collect(
            runner: GuardedRunner = runner, task: str = prepared.task,
            name: str = name, workspace: Path = workspace,
        ) -> None:
            nonlocal answer, completed, calls, errors
            async for event in runner.run(task, session_id=name, cwd=workspace,
                                          reasoning_effort=effort):
                if isinstance(event, ToolStartEvent):
                    calls += 1
                elif isinstance(event, ToolResultEvent):
                    errors += int(event.is_error)
                elif isinstance(event, ErrorEvent):
                    errors += 1
                elif isinstance(event, FinishEvent):
                    answer = event.final_text or ""
                    completed = event.reason == "completed"
        try:
            await asyncio.wait_for(collect(), 150)
        except TimeoutError:
            errors += 1
        finally:
            await runner.close()
        answer = format_answer(request, answer)
        checks: dict[str, bool] = {"completed": completed, "no_tool_errors": errors == 0}
        artifact_diagnostic: dict[str, bool] = {}
        if name == "resume":
            checks.update(correct_goal="宁波" in answer and "温州" not in answer,
                          exact_requested_text=answer.strip() == "宁波", no_tools=calls == 0)
        elif name == "json":
            try:
                value = json.loads(answer)
            except ValueError:
                value = None
            checks.update(correct_json=value == {"ready": False, "deployed": None,
                          "facts": ["支付回归未通过", "发布需回归通过"]},
                          readable="\n  " in answer, no_tools=calls == 0)
        else:
            try:
                report = json.loads((workspace / "report.json").read_text())
                fixed = json.loads((workspace / "fixed.json").read_text())
                after = report.get("source_after_sha256")
                artifact_diagnostic = {
                    "after_is_fixed_file_hash": after == hashlib.sha256(
                        (workspace / "fixed.json").read_bytes()).hexdigest(),
                    "after_field_missing": "source_after_sha256" not in report,
                    "after_is_full_hash": isinstance(after, str) and len(after) == 64,
                }
                checks.update(duplicates=report.get("duplicate_ids") == ["A"],
                              before_hash=report.get("source_before_sha256") == digest,
                              after_hash=report.get("source_after_sha256") == digest,
                              fixed=fixed == [{"id": "A"}, {"id": "B"}, {"id": "A"}])
            except (OSError, ValueError, AttributeError):
                checks["artifacts"] = False
            checks["source_unchanged"] = (workspace / "orders.json").read_bytes() == original
        passed = all(checks.values())
        all_passed &= passed
        print(json.dumps({"case": name, "passed": passed, "checks": checks,
                          "effort": effort,
                          "explicit_acceptance": contract_enabled,
                          "artifact_diagnostic": artifact_diagnostic,
                          "synthetic_answer": redact_sensitive_text(answer)[:500],
                          "tool_calls": calls, "errors": errors,
                          "seconds": round(time.monotonic() - started, 2)}), flush=True)
    raise SystemExit(0 if all_passed else 1)


if __name__ == "__main__":
    asyncio.run(main())
