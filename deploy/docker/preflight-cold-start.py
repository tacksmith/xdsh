"""Credential-safe five-sample cold-start check for the bounded DSH runner."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import time
import uuid
from pathlib import Path

from xdsh.core.events import ErrorEvent, FinishEvent, RetryEvent, RuntimeEvent
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


async def _run(root: Path, samples: int) -> dict[str, object]:
    root = root.expanduser().resolve()
    workspace = root / "workspace"
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    runtime_command = tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"]))
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=root / "dsh-home",
            model=os.environ["XDSH_LITELLM_MODEL"],
            runtime_command=runtime_command,
            cold_start_timeout_seconds=90.0,
            cold_start_retries=1,
            request_timeout_seconds=120.0,
        )
    )
    measurements: list[dict[str, object]] = []
    try:
        for index in range(samples):
            session_id = f"cold-{index}-{uuid.uuid4().hex[:8]}"
            started_at = time.monotonic()
            events = [
                event
                async for event in runner.run(
                    "Reply exactly XDSH_COLD_OK. Do not use tools.",
                    session_id=session_id,
                    cwd=workspace,
                )
            ]
            runtime = next(
                (event for event in events if isinstance(event, RuntimeEvent)),
                None,
            )
            finish = next(
                (event for event in reversed(events) if isinstance(event, FinishEvent)),
                None,
            )
            errors = [event.code for event in events if isinstance(event, ErrorEvent)]
            measurements.append(
                {
                    "sample": index + 1,
                    "elapsed_seconds": round(time.monotonic() - started_at, 3),
                    "startup_ms": runtime.startup_ms if runtime is not None else None,
                    "attempt": runtime.attempt if runtime is not None else None,
                    "cold_retries": sum(isinstance(event, RetryEvent) for event in events),
                    "finish_reason": finish.reason if finish is not None else None,
                    "error_codes": errors,
                }
            )
            await runner.reset(session_id)
    finally:
        await runner.close()
    passed = all(
        item["finish_reason"] == "completed"
        and isinstance(item["startup_ms"], int)
        and item["startup_ms"] <= 90_000
        and not item["error_codes"]
        for item in measurements
    )
    return {"passed": passed, "samples": measurements}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.samples <= 10:
        parser.error("samples must be between 1 and 10")
    result = asyncio.run(_run(args.root, args.samples))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["passed"] is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
