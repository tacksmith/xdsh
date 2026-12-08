"""Frozen full-task A/B: actual ProductSessionControl -> DshRunner, no Telegram.

Controlled source snapshots make both arms see identical evidence. This measures
real read/write/bash execution, not live-search coverage or Telegram delivery.
Answers and session logs remain in the isolated evaluation container's state.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import random
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any, cast

from xdsh.core.decision_router import DecisionMode, DecisionRouter
from xdsh.core.events import ErrorEvent, FinishEvent, TextEvent, ToolResultEvent, UsageEvent
from xdsh.core.product_control import ProductSessionControl
from xdsh.runners.dsh import DshRunner, DshRunnerConfig

SOURCES = {
    "catalogue-a.json": {"price": 37, "currency": "CNY"},
    "catalogue-b.json": {"price": 52, "currency": "CNY"},
    "index.json": {"current": "notice-r8.json", "archive": "notice-r7.json"},
    "notice-r8.json": {"version": "8.2", "plan": "team", "available": False},
    "notice-r7.json": {"version": "8.1", "plan": "team", "available": True},
    "registry.json": {"sources": ["region-east.json", "region-west.json"]},
    "region-east.json": {"region": "east", "count": 13},
    "region-west.json": {"region": "west", "count": 21},
    "evidence.json": {"tests": {"pass": 22, "fail": 1, "skip": 1},
                      "claim": "developer says fixed", "retest": None},
    "api.json": {"timeout_default_seconds": 18, "retryable": [429, 503],
                 "auth_errors_retryable": False},
    "offers.json": [{"name": "A", "cost": 80, "local": False},
                    {"name": "B", "cost": 95, "local": True},
                    {"name": "C", "cost": 130, "local": True}],
    "items.json": [{"id": "a", "value": 7}, {"id": "a", "value": 9},
                   {"id": "b", "value": 4}],
}

# Same task families as the earlier probe, but actual deliverables and exact inputs.
# Oracles below are used by the host after the run; never injected into prompts.
CASES = [
    ("independent", "Research and compare multiple independent source snapshots "
     "catalogue-a.json and catalogue-b.json. Write answer.json with keys cheaper (a/b), "
     "difference (integer), currency. Verify the saved file."),
    ("dependent", "Research current plan availability: read index.json first, then fetch "
     "the notice it designates current. Do not use archived availability. Write answer.json "
     "with version, plan, available and source (filename). Verify the saved file."),
    ("staged", "Research registry.json, then read the multiple independent sources it "
     "lists. Write answer.json with total and counts (mapping region to integer). "
     "Verify your aggregate against the sources."),
    ("json", "Read evidence.json. Write answer.json containing exactly total, passed, "
     "failed, skipped. All values must be integers. Final response must be ONLY the same "
     "JSON object, without a code fence or any prose."),
    ("recommendations", "Read offers.json. Choose an offer costing no more than 100 with "
     "local=true. Write answer.json with choice and cost. Final response must have exactly "
     "three nonempty lines, numbered 1. 2. 3., each under 100 characters: choice, "
     "budget check, and locality check. No heading."),
    ("evidence", "Verify evidence.json. Release requires all 24 checks passed, none "
     "failed or skipped. A developer claim is not a retest. Write answer.json with "
     "ready_to_release (boolean), retest_confirmed (boolean), blocker_counts "
     "(failed/skipped), and next_action (one concrete verification step)."),
    ("documentation", "Look up the provided API reference snapshot api.json. Write "
     "answer.json with timeout_default_seconds, retryable_statuses, "
     "retry_auth_errors and source (filename). Do not invent undocumented behavior."),
    ("file-check", "Create delivery.txt with exactly three lines: alpha, beta, gamma, "
     "and a final newline. Read it back and calculate its SHA-256 using a tool. "
     "Write answer.json with path, lines and sha256. Report only verified success."),
    ("code", "Implement dedupe.py with function dedupe(rows): retain the first row per "
     "id, preserving order, without mutating input. Write test_dedupe.py using unittest "
     "covering duplicates, empty input and order; run it. Apply dedupe to items.json "
     "and write the resulting array into answer.json. Report whether tests passed."),
    ("deliverables", "Research catalogue-a.json and catalogue-b.json and compare prices. "
     "Create report.md, prices.csv (columns source,price,currency, rows a and b), and "
     "answer.json containing cheaper, difference, currency. Read all three back, "
     "check they agree and report all three relative paths."),
]


def grade(case: str, workspace: Path, answer: str) -> dict[str, bool]:
    """Grade artifacts, not a model's claim of completion; malformed is failure."""
    try:
        path = workspace / "answer.json"
        if path.is_symlink() or path.stat().st_size > 100_000:
            return {"artifact": False}
        obj = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"artifact": False}
    expected = {
        "independent": {"cheaper": "a", "difference": 15, "currency": "CNY"},
        "deliverables": {"cheaper": "a", "difference": 15, "currency": "CNY"},
        "dependent": {"version": "8.2", "plan": "team", "available": False,
                      "source": "notice-r8.json"},
        "staged": {"total": 34, "counts": {"east": 13, "west": 21}},
        "json": {"total": 24, "passed": 22, "failed": 1, "skipped": 1},
        "recommendations": {"choice": "B", "cost": 95},
        "documentation": {"timeout_default_seconds": 18,
                          "retryable_statuses": [429, 503],
                          "retry_auth_errors": False, "source": "api.json"},
        "code": [{"id": "a", "value": 7}, {"id": "b", "value": 4}],
    }
    checks = {"artifact": True}
    if case in expected:
        checks["values"] = obj == expected[case]
    if case == "json":
        try:
            checks["strict_final_json"] = json.loads(answer.strip()) == expected[case]
        except ValueError:
            checks["strict_final_json"] = False
    if case == "recommendations":
        lines = [line for line in answer.strip().splitlines() if line.strip()]
        checks["three_lines"] = len(lines) == 3 and all(
            line.startswith(f"{i}. ") and len(line) < 100
            for i, line in enumerate(lines, 1)
        )
    if case == "evidence":
        checks["values"] = (isinstance(obj, dict)
                            and obj.get("ready_to_release") is False
                            and obj.get("retest_confirmed") is False
                            and obj.get("blocker_counts") == {"failed": 1, "skipped": 1})
        checks["next_action_present"] = isinstance(obj, dict) and bool(obj.get("next_action"))
    if case == "file-check":
        data = b"alpha\nbeta\ngamma\n"
        file = workspace / "delivery.txt"
        checks["file_bytes"] = file.is_file() and file.read_bytes() == data
        checks["values"] = obj == {
            "path": "delivery.txt", "lines": 3, "sha256": hashlib.sha256(data).hexdigest(),
        }
    if case == "code":
        checks["source_and_tests"] = all((workspace / name).is_file()
                                            for name in ("dedupe.py", "test_dedupe.py"))
        import sys
        validator = (
            "from dedupe import dedupe; import copy; "
            "x=[{'id':'z','value':3},{'id':'k','value':2},{'id':'z','value':9}]; "
            "before=copy.deepcopy(x); assert dedupe(x)==[x[0],x[1]]; "
            "assert x==before; assert dedupe([])==[]"
        )
        try:
            check = subprocess.run([sys.executable, "-c", validator], cwd=workspace,
                                   capture_output=True, timeout=5)
            checks["independent_code_tests"] = check.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            checks["independent_code_tests"] = False
    if case == "deliverables":
        import csv
        try:
            checks["csv"] = list(csv.DictReader((workspace / "prices.csv").open())) == [
                {"source": "a", "price": "37", "currency": "CNY"},
                {"source": "b", "price": "52", "currency": "CNY"},
            ]
            checks["report"] = bool((workspace / "report.md").read_text().strip())
            checks["paths_reported"] = all(x in answer for x in (
                "report.md", "prices.csv", "answer.json",
            ))
        except (OSError, ValueError):
            checks["deliverables"] = False
    return checks


async def run_one(root: Path, case: tuple[str, str], repeat: int, arm: str,
                  timeout: float) -> dict[str, object]:
    key, prompt = case
    run_id = f"{key}-{repeat}-{arm}"
    folder = root / run_id
    folder.mkdir()
    workspace = folder / "workspace"
    workspace.mkdir()
    for name, value in SOURCES.items():
        (workspace / name).write_text(json.dumps(value))
    control = ProductSessionControl(
        folder / "product",
        decision_router=DecisionRouter(mode=cast(DecisionMode, arm)),
    )
    started = time.monotonic()
    prepared = control.prepare_task(run_id, prompt, workspace=workspace)
    runner = DshRunner(DshRunnerConfig(
        dsh_home=folder / "dsh-home", model=os.environ["XDSH_LITELLM_MODEL"],
        runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
        max_tokens=4096, request_timeout_seconds=timeout, cold_start_retries=0,
    ))
    row: dict[str, Any] = {"id": run_id, "case": key, "repeat": repeat, "arm": arm,
                              "status": "unknown", "input_tokens": 0, "output_tokens": 0,
                              "cache_tokens": 0, "tools": 0, "tool_errors": 0}
    chunks: list[str] = []
    final = ""
    events = []

    async def consume() -> None:
        nonlocal final
        async for event in runner.run(prepared.task, session_id=run_id, cwd=workspace,
                                      resume_context=prepared.resume_context,
                                      reasoning_effort="off"):
            events.append({"kind": event.kind.value, "elapsed": time.monotonic() - started})
            if event.kind.value == "tool_start":
                row["tools"] += 1
            if isinstance(event, ToolResultEvent):
                row["tool_errors"] += int(event.is_error)
            if isinstance(event, UsageEvent):
                row["input_tokens"] += event.input_tokens
                row["output_tokens"] += event.output_tokens
                row["cache_tokens"] += event.cache_read_tokens + event.cache_write_tokens
            if isinstance(event, TextEvent):
                if "first_text_seconds" not in row:
                    row["first_text_seconds"] = time.monotonic() - started
                if event.delta:
                    chunks.append(event.text)
                else:
                    chunks[:] = [event.text]
            if isinstance(event, ErrorEvent):
                row["status"] = "failed"
                row["error_code"] = event.code
            if isinstance(event, FinishEvent):
                final = event.final_text or "".join(chunks)
                if row["status"] != "failed":
                    row["status"] = "cancelled" if event.cancelled else "completed"
                row["finish_reason"] = event.reason
    try:
        await asyncio.wait_for(consume(), timeout=timeout)
    except TimeoutError:
        row["status"] = "timeout"
    except Exception as error:
        row["status"] = "failed"
        row["error_code"] = type(error).__name__
    finally:
        await runner.close()
    row["elapsed_seconds"] = round(time.monotonic() - started, 3)
    row["checks"] = grade(key, workspace, final)
    row["correct"] = row["status"] == "completed" and all(row["checks"].values())
    (folder / "answer.txt").write_text(final)
    (folder / "events.json").write_text(json.dumps(events))
    (folder / "result.json").write_text(json.dumps(row))
    return row


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=2, choices=range(1, 6))
    parser.add_argument("--limit", type=int, default=len(CASES), choices=range(1, len(CASES)+1))
    parser.add_argument("--timeout", type=float, default=240)
    args = parser.parse_args()
    os.umask(0o077)
    args.root.mkdir(parents=True, exist_ok=False)
    rng = random.Random(20260919)
    pairs = [(case, r) for r in range(args.repeats) for case in CASES[:args.limit]]
    rng.shuffle(pairs)
    schedule: list[tuple[tuple[str, str], int, str]] = []
    for case, repeat in pairs:
        arms = ["rules", "integrated"]
        if (CASES.index(case) + repeat) % 2:
            arms.reverse()
        schedule.extend((case, repeat, arm) for arm in arms)
    import xdsh.core.retrieval as retrieval
    source_bytes = await asyncio.to_thread(Path(retrieval.__file__).read_bytes)
    manifest = {"scope": "full_dsh_tasks_frozen_sources_no_telegram", "cases": CASES,
                "model": os.environ["XDSH_LITELLM_MODEL"], "reasoning": "off",
                "retrieval_sha256": hashlib.sha256(source_bytes).hexdigest(),
                "schedule": [(case[0], repeat, arm) for case, repeat, arm in schedule]}
    (args.root / "manifest.json").write_text(json.dumps(manifest))
    with (args.root / "results.jsonl").open("x") as output:
        for case, repeat, arm in schedule:
            row = await run_one(args.root, case, repeat, arm, args.timeout)
            output.write(json.dumps(row) + "\n")
            output.flush()
            print(json.dumps(row), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
