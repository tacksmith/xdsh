"""Isolated saved-report repair with real DSH/model continuation (no Telegram).

The first segment is a controlled replay of a completed analysis with a wrong
reported ratio, NOT a new scientific experiment or proof of long-run quality.
Only the repair is performed by the configured real model. Original inputs,
method, existing analysis marker and criterion bytes must remain unchanged.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shlex
import time
from collections import Counter
from collections.abc import AsyncGenerator
from pathlib import Path

from xdsh.core.artifact_acceptance import PREFIX
from xdsh.core.events import (
    ErrorEvent,
    FinishEvent,
    RunnerEventT,
    ToolResultEvent,
    VerificationEvent,
)
from xdsh.core.fallback import FallbackRunner
from xdsh.core.product_control import ProductSessionControl
from xdsh.core.rate_limit import RateLimitedRunner
from xdsh.core.run_guard import GuardedRunner
from xdsh.core.runner import ReasoningEffort, close_event_stream
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


class SavedReportReplay:
    def __init__(self, runner: DshRunner) -> None:
        self.runner = runner
        self.segments = 0

    async def run(self, task: str, *, session_id: str, cwd: Path,
                  model: str | None = None, reasoning_effort: ReasoningEffort = "off",
                  fallback: str | None = None, system_prompt: str | None = None,
                  resume_context: str | None = None) -> AsyncGenerator[RunnerEventT, None]:
        self.segments += 1
        if self.segments == 1:
            yield ToolResultEvent(session_id=session_id, call_id="saved-analysis", name="write")
            yield FinishEvent(session_id=session_id, reason="completed",
                              final_text="Analysis saved; reported proportion needs checking.")
            return
        # No replay of the original request or input-file creation.
        stream = self.runner.run(
            task, session_id=session_id, cwd=cwd, model=model,
            reasoning_effort=reasoning_effort, fallback=fallback,
            system_prompt=system_prompt, resume_context=resume_context,
        )
        try:
            async for event in stream:
                yield event
        finally:
            await close_event_stream(stream)

    async def cancel(self, session_id: str) -> bool:
        return await self.runner.cancel(session_id)

    async def reset(self, session_id: str) -> None:
        raise AssertionError("No reset in a delivery repair")

    async def close(self) -> None:
        await self.runner.close()


async def probe(root: Path, timeout: float) -> None:
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    work = root / "work space"
    work.mkdir(mode=0o700)
    task = ProductSessionControl(root / "product").prepare_task(
        "repair-probe", "Please reproduce the paper analysis using the saved local results. "
        "Synthetic diagnostic only. Do not start new experiments or access the network. "
        "Keep the method, original observations and execution marker unchanged.", workspace=work,
    ).task
    manifest = json.loads(task.splitlines()[0][len(PREFIX):])["deferred"]["path"]
    (work / "method.json").write_text('{"parameters":{"threshold":0.5,"comparison":"gt"}}')
    (work / "observations.json").write_text('[0.1,0.2,0.5,0.9]')
    (work / "executed-once.txt").write_text("one completed analysis\n")
    (work / "result.json").write_text(
        '{"parameters":{"threshold":0.5,"comparison":"gt"},"count":1,"total":4,"rate":0.5}')
    sources = ["method.json", "observations.json", "executed-once.txt"]
    spec = {"unchanged": sources, "json": [{
        "path": "result.json", "equals": {"/count": 1, "/total": 4},
        "source_json": {"/parameters": {"path": "method.json", "pointer": "/parameters"}},
        "ratios": [{"value": "/rate", "numerator": "/count", "denominator": "/total"}],
    }]}
    (work / manifest).write_text(json.dumps(spec))
    frozen = {path: hashlib.sha256((work / path).read_bytes()).hexdigest()
              for path in [*sources, manifest]}
    native = DshRunner(DshRunnerConfig(
        dsh_home=root / "home", model=os.environ["XDSH_LITELLM_MODEL"],
        runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
        stream_idle_timeout_seconds=150,
    ))
    replay = SavedReportReplay(native)
    runner = GuardedRunner(FallbackRunner(RateLimitedRunner(replay)))
    counts: Counter[str] = Counter()
    errors: list[str] = []
    finish, answer = "missing", ""
    started = time.monotonic()

    async def consume() -> None:
        nonlocal finish, answer
        async for event in runner.run(task, session_id="repair-probe", cwd=work,
                                      reasoning_effort="xhigh"):
            counts[event.kind.value] += 1
            if isinstance(event, ErrorEvent):
                errors.append(event.code)
            if isinstance(event, FinishEvent):
                finish, answer = event.reason, event.final_text
            if isinstance(event, ToolResultEvent | VerificationEvent):
                print(json.dumps({"elapsed_seconds": round(time.monotonic() - started, 1),
                                  "events": dict(counts)}), flush=True)

    try:
        await asyncio.wait_for(consume(), timeout=timeout)
    except TimeoutError:
        errors.append("PROBE_DEADLINE")
    finally:
        await runner.close()
    unchanged = all(
        (work / p).is_file() and hashlib.sha256((work / p).read_bytes()).hexdigest() == sha
        for p, sha in frozen.items())
    result = json.loads((work / "result.json").read_text())
    correct = result.get("count") == 1 and result.get("total") == 4 and result.get("rate") == 0.25
    passed = (finish == "completed" and correct and unchanged and not errors
              and counts["finish"] == 1)
    report = {"passed": passed, "finish": finish, "errors": errors, "events": dict(counts),
              "correct_numbers": correct, "frozen_files_unchanged": unchanged,
              "segments": replay.segments, "elapsed_seconds": round(time.monotonic()-started, 3),
              "scope": "saved-report-replay_plus_real_model_repair_not_scientific_benchmark"}
    (root / "result.json").write_text(json.dumps(report, indent=2))
    (root / "answer.txt").write_text(answer)
    print(json.dumps(report), flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    asyncio.run(probe(args.root.resolve(), args.timeout))
