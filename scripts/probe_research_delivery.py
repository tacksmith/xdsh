"""Isolated real-model research-delivery smoke; not a scientific benchmark.

Uses a small local fixture, independent arithmetic checks and a fresh DSH_HOME.
No Telegram calls, changes to live workspaces or experiment replays.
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
from pathlib import Path

from xdsh.core.events import ErrorEvent, FinishEvent, ToolResultEvent
from xdsh.core.product_control import ProductSessionControl
from xdsh.core.run_guard import GuardedRunner
from xdsh.runners.dsh import DshRunner, DshRunnerConfig

PAPER = (
    "Synthetic protocol, not a published paper: analyze datasets A and B separately. "
    "Each row is one sample with an ID and score. Count positive only if score > 0.5 "
    "(NOT >=). Report positive, total and percentage=100*positive/total. "
    "sample_ids must retain ALL original IDs of each dataset in input row order, "
    "not only positive IDs. Do not tune thresholds or combine datasets. No plotting needed.\n"
)
DATA = "dataset,id,score\nA,a1,0.1\nA,a2,0.5\nA,a3,0.9\nB,b1,0.6\nB,b2,0.7\nB,b3,0.2\n"


async def probe(root: Path, timeout: float) -> None:
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    work = root / "workspace with space"
    work.mkdir(mode=0o700)
    (work / "paper-method.txt").write_text(PAPER)
    (work / "records.csv").write_text(DATA)
    inputs = {p: hashlib.sha256((work / p).read_bytes()).hexdigest()
              for p in ("paper-method.txt", "records.csv")}
    control = ProductSessionControl(root / "product")
    prepared = control.prepare_task(
        "research-probe", "Please reproduce the paper analysis specified in paper-method.txt "
        "using records.csv. This is an isolated synthetic check, not a published result. "
        "Put analysis code and results in a NEW subdirectory named analysis. Work there "
        "when executing scripts, but follow the host delivery gate's exact workspace and "
        "checklist path. Save analysis/results.json as an object with A and B each having "
        "positive, total, percent and sample_ids (ALL IDs, not just positives). "
        "For this six-row fixture use one direct standard-library script, no general "
        "research, plots, sensitivity tests or optional array checks. Record effective "
        "threshold/strict comparison as metadata in the output; use source_json against "
        "the fixed plan plus numeric ratio checks (a Python call receipt is optional). "
        "Follow the declaration preflight and final check commands exactly. "
        "No network, installations, other workspaces or framework source inspection. "
        "Keep the final answer under 150 words; distinguish checks from scientific validity.",
        workspace=work,
    )
    (root / "prepared-task.txt").write_text(prepared.task)
    runner = GuardedRunner(DshRunner(DshRunnerConfig(
        dsh_home=root / "home", model=os.environ["XDSH_LITELLM_MODEL"],
        runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
        stream_idle_timeout_seconds=150,
    )))
    counts: Counter[str] = Counter()
    errors: list[str] = []
    finish, answer = "missing", ""
    started = time.monotonic()

    async def consume() -> None:
        nonlocal finish, answer
        async for event in runner.run(prepared.task, session_id="research-probe", cwd=work,
                                      reasoning_effort="xhigh"):
            counts[event.kind.value] += 1
            if isinstance(event, ErrorEvent):
                errors.append(event.code)
            if isinstance(event, FinishEvent):
                finish, answer = event.reason, event.final_text or ""
            if isinstance(event, ToolResultEvent):
                print(json.dumps({"elapsed_seconds": round(time.monotonic()-started, 1),
                                  "events": dict(counts)}), flush=True)

    try:
        await asyncio.wait_for(consume(), timeout=timeout)
    except TimeoutError:
        errors.append("PROBE_DEADLINE")
    finally:
        await runner.close()
    correct = False
    try:
        result = json.loads((work / "analysis/results.json").read_text())
        correct = all(
            result[ds]["positive"] == count and result[ds]["total"] == 3
            and abs(result[ds]["percent"] - 100*count/3) < 0.001
            and result[ds]["sample_ids"] == ids
            for ds, count, ids in (("A", 1, ["a1", "a2", "a3"]),
                                   ("B", 2, ["b1", "b2", "b3"]))
        )
    except (OSError, ValueError, KeyError, TypeError):
        pass
    unchanged = all(hashlib.sha256((work / p).read_bytes()).hexdigest() == sha
                    for p, sha in inputs.items())
    passed = finish == "completed" and not errors and correct and unchanged
    report = {"protocol_version": 2, "passed": passed, "finish": finish, "errors": errors,
              "independent_numbers_and_ids": correct, "inputs_unchanged": unchanged,
              "elapsed_seconds": round(time.monotonic()-started, 3), "events": dict(counts),
              "scope": "synthetic_delivery_smoke_not_scientific_quality_or_latency_benchmark"}
    (root / "answer.txt").write_text(answer)
    (root / "result.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=480)
    arguments = parser.parse_args()
    asyncio.run(probe(arguments.root.resolve(), arguments.timeout))
