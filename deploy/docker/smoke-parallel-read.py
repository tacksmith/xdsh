"""Prove bounded parallel-safe DSH reads without exposing task content."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import time
import uuid
from pathlib import Path

from xdsh.core.events import FinishEvent, ToolResultEvent, ToolStartEvent, UsageEvent
from xdsh.core.product_control import safe_exception_text
from xdsh.core.rate_limit import RateLimitedRunner, RateLimitPolicy
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


class ParallelSmokeFailure(RuntimeError):
    """The live runtime did not satisfy the parallel-read contract."""


async def _run(args: argparse.Namespace) -> dict[str, object]:
    root = Path(args.root).expanduser().resolve()
    if root == Path(root.anchor) or root == Path.home().resolve() or ".xclaude" in root.parts:
        raise ParallelSmokeFailure("parallel smoke root is unsafe")
    workspace = root / "workspace"
    dsh_home = root / "dsh-home"
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    dsh_home.mkdir(mode=0o700, parents=True, exist_ok=True)
    for index, value in enumerate(("ALPHA", "BRAVO", "CHARLIE", "DELTA"), start=1):
        (workspace / f"parallel-{index}.txt").write_text(value + "\n", encoding="utf-8")

    runtime_command = tuple(shlex.split(args.runtime_command or ""))
    if not runtime_command:
        raise ParallelSmokeFailure("explicit DSH runtime command is required")
    rate_limit_policy = RateLimitPolicy()
    runner = RateLimitedRunner(
        DshRunner(
            DshRunnerConfig(
                dsh_home=dsh_home,
                model=args.model,
                runtime_command=runtime_command,
                max_parallel_tool_calls=args.max_parallel,
                request_timeout_seconds=args.task_timeout,
                rate_limit_policy=rate_limit_policy,
            )
        ),
        provider="litellm-anthropic",
        policy=rate_limit_policy,
    )
    marker = f"XDSH_PARALLEL_OK_{uuid.uuid4().hex[:10]}"
    prompt = (
        "Use the read tool once for each of parallel-1.txt, parallel-2.txt, "
        "parallel-3.txt, and parallel-4.txt. These reads are independent: issue all four "
        "tool calls in one assistant step. Do not use Bash, grep, glob, or subagents. "
        f"If their contents are ALPHA, BRAVO, CHARLIE, and DELTA, reply exactly {marker}."
    )
    inflight: set[str] = set()
    read_ids: set[str] = set()
    starts = 0
    results = 0
    errors = 0
    max_inflight = 0
    final_text = ""
    total_tokens = 0
    started = time.monotonic()
    session_id = f"parallel-read-{uuid.uuid4().hex[:10]}"

    async def collect() -> None:
        nonlocal starts, results, errors, max_inflight, final_text, total_tokens
        async for event in runner.run(prompt, session_id=session_id, cwd=workspace):
            if isinstance(event, ToolStartEvent) and event.name.casefold() == "read":
                starts += 1
                read_ids.add(event.call_id)
                inflight.add(event.call_id)
                max_inflight = max(max_inflight, len(inflight))
            elif isinstance(event, ToolResultEvent) and event.call_id in read_ids:
                results += 1
                errors += int(event.is_error)
                inflight.discard(event.call_id)
            elif isinstance(event, UsageEvent):
                total_tokens += event.total_tokens
            elif isinstance(event, FinishEvent):
                final_text = event.final_text

    try:
        await asyncio.wait_for(collect(), timeout=args.task_timeout)
    finally:
        await runner.close()

    if starts != 4 or results != 4 or errors:
        raise ParallelSmokeFailure(
            f"unexpected tool lifecycle: starts={starts}, results={results}, errors={errors}"
        )
    if max_inflight < 2:
        raise ParallelSmokeFailure("independent reads were serialized")
    if marker not in final_text:
        raise ParallelSmokeFailure("parallel read result marker was absent")
    return {
        "status": "passed",
        "tool_starts": starts,
        "tool_results": results,
        "max_inflight": max_inflight,
        "max_parallel_tool_calls": args.max_parallel,
        "total_tokens": total_tokens,
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument(
        "--model",
        default=os.environ.get("XDSH_LITELLM_MODEL"),
        required=os.environ.get("XDSH_LITELLM_MODEL") is None,
    )
    runtime_command = os.environ.get("XDSH_DSH_RUNTIME_COMMAND")
    parser.add_argument(
        "--runtime-command",
        default=runtime_command,
        required=runtime_command is None,
    )
    parser.add_argument("--max-parallel", type=int, default=4, choices=range(2, 5))
    parser.add_argument("--task-timeout", type=float, default=300.0)
    return parser


def main() -> None:
    try:
        result = asyncio.run(_run(_parser().parse_args()))
    except BaseException as error:
        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_type": type(error).__name__,
                    "error": safe_exception_text(error, max_chars=320),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        raise SystemExit(1) from error
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
