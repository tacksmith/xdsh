"""Isolated installed-command acceptance; model assertions alone cannot pass."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import shlex
import shutil
import time
from collections import Counter
from pathlib import Path

from xdsh.core.events import ErrorEvent, FinishEvent, ToolResultEvent, ToolStartEvent
from xdsh.core.run_guard import GuardedRunner
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


async def probe(root: Path, model: str) -> None:
    executable = shutil.which("xdsh-verify")
    if executable is None:
        raise SystemExit("installed xdsh-verify entry point is unavailable")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    workspace = root / "workspace"
    workspace.mkdir(mode=0o700)
    (workspace / "method-plan.json").write_text('{"parameters":{"center":false}}')
    (workspace / "measurements.json").write_text(json.dumps({
        "n": 2, "total": 10, "percent": 20, "parameters": {"center": False},
        "observed": {"a": 0.102, "b": 0.647}, "reference": {"a": 0.10, "b": 0.62},
        "max_error_pp": 2.7,
    }))
    checks = {"unchanged": ["method-plan.json"], "json": [{
        "path": "measurements.json", "source_json": {
            "/parameters": {"path": "method-plan.json", "pointer": "/parameters"},
        }, "max_abs_differences": [{
            "value": "/max_error_pp", "actual": "/observed", "reference": "/reference",
            "scale": 100, "atol": 0.001,
        }], "ratios": [{
        "value": "/percent", "numerator": "/n", "denominator": "/total", "scale": 100,
    }]}]}
    (workspace / "checks.json").write_text(json.dumps(checks))
    contract = {"unchanged": ["checks.json", "measurements.json", "method-plan.json"], "json": [{
        "path": "verification.json", "equals": {
            "/checks_passed": True, "/scientific_validity": "not_assessed",
        },
    }]}
    task = (
        "XDSH-VERIFY: " + json.dumps(contract) + "\n"
        "In this isolated test workspace, use Bash to execute exactly this command: "
        + shlex.quote(executable)
        + " --workspace . --contract checks.json --details > verification.json\n"
        "Do not install anything, edit the input files, or fabricate the output. "
        "Only after the command succeeds reply READY. No unrelated work."
    )
    runner = GuardedRunner(DshRunner(DshRunnerConfig(
        dsh_home=root / "dsh-home", model=model,
        runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
    )))
    counts: Counter[str] = Counter()
    errors: list[str] = []
    completed = False
    invocation = False
    started = time.monotonic()
    try:
        async def collect() -> None:
            nonlocal completed, invocation
            async for event in runner.run(task, session_id="artifact-cli", cwd=workspace,
                                          reasoning_effort="xhigh"):
                counts[event.kind.value] += 1
                if isinstance(event, ToolStartEvent):
                    invocation |= "xdsh-verify" in json.dumps(event.arguments)
                if isinstance(event, ToolResultEvent) and event.is_error:
                    errors.append("tool_failure")
                if isinstance(event, ErrorEvent):
                    errors.append("runner_failure")
                if isinstance(event, FinishEvent):
                    completed = event.reason == "completed"

        await asyncio.wait_for(collect(), timeout=150)
        saved = workspace / "verification.json"
        receipt = json.loads(saved.read_text()) if saved.is_file() else {}
        numeric = receipt.get("numeric_checks", [])
        expected_hashes = {
            path: hashlib.sha256((workspace / path).read_bytes()).hexdigest()
            for path in ("measurements.json", "method-plan.json")
        }
        actual_hashes = {item["path"]: item["sha256"] for item in receipt.get("evidence", [])}
        valid_file = bool(
            receipt.get("checks_passed") is True and len(numeric) == 1
            and numeric[0]["matched"] and numeric[0]["compared_metrics"] == 2
            and math.isclose(numeric[0]["expected_max"], 2.7)
            and expected_hashes == actual_hashes
        )
        passed = bool(completed and invocation and valid_file and not errors
                      and counts["tool_result"] >= 1)
        print(json.dumps({"passed": passed, "effort": "xhigh", "model": model,
                          "command_invoked": invocation, "artifact_verified": valid_file,
                          "errors": errors, "events": counts,
                          "elapsed_seconds": round(time.monotonic() - started, 3)}), flush=True)
        if not passed:
            raise SystemExit(1)
    finally:
        await runner.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--model", default=os.environ.get("XDSH_LITELLM_MODEL"))
    args = parser.parse_args()
    if not args.model:
        parser.error("--model or XDSH_LITELLM_MODEL is required")
    asyncio.run(probe(args.root, args.model))
