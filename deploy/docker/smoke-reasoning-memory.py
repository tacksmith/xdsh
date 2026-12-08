"""Isolated real RC2 reasoning/tool/resume smoke; no Telegram/user data access."""
from __future__ import annotations

import asyncio
import json
import os
import shlex
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import cast

from xdsh.core.events import ErrorEvent, FinishEvent, TextEvent, ToolResultEvent
from xdsh.core.runner import REASONING_EFFORTS, ReasoningEffort
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


async def main() -> None:
    value = os.environ.get("XDSH_SMOKE_EFFORT", "medium")
    if value not in REASONING_EFFORTS:
        raise ValueError("unsupported smoke effort")
    effort = cast(ReasoningEffort, value)
    root = Path(tempfile.mkdtemp(prefix="reasoning-smoke-", dir="/state"))
    cwd = root / "workspace"
    cwd.mkdir(mode=0o700)
    runner = DshRunner(DshRunnerConfig(
        dsh_home=root / "dsh-home", model="deepseek-v4-flash-ga",
        runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
        stream_idle_timeout_seconds=60,
    ))
    try:
        for index, prompt in enumerate((
            "Reply only READY. Do not use tools. Remember the synthetic code BLUE42 "
            "for this conversation only.",
            "Write the synthetic code I gave you to ready.txt in the current workspace, "
            "read it back to verify, then reply only READY. Do not inspect other directories.",
        )):
            started = time.monotonic()
            counts: Counter[str] = Counter()
            output: list[str] = []
            completed = readback = False
            first_text: float | None = None

            async def collect(
                prompt: str = prompt, counts: Counter[str] = counts,
                output: list[str] = output, started: float = started,
            ) -> None:
                nonlocal completed, readback, first_text
                async for event in runner.run(
                    prompt, session_id="reasoning-smoke", cwd=cwd, reasoning_effort=effort,
                ):
                    counts[event.kind.value] += 1
                    if isinstance(event, TextEvent):
                        output.append(event.text)
                        if first_text is None:
                            first_text = round(time.monotonic() - started, 3)
                    if isinstance(event, ToolResultEvent):
                        readback |= not event.is_error and "BLUE42" in event.content
                    if isinstance(event, ErrorEvent):
                        # Never print an exception body or model reasoning.
                        code = event.code if event.code.replace("_", "").isalnum() else "UNKNOWN"
                        print(json.dumps({"error_code": code[:80],
                                          "seconds": round(time.monotonic() - started, 3)}),
                              flush=True)
                        raise RuntimeError("Runner returned a structured error")
                    if isinstance(event, FinishEvent):
                        completed = event.reason == "completed"

            await asyncio.wait_for(collect(), timeout=150)
            artifact_ok = index == 0 or (
                (cwd / "ready.txt").read_text().strip() == "BLUE42" and readback
            )
            passed = completed and "READY" in "".join(output) and artifact_ok
            print(json.dumps({
                "case": "medium_reply" if index == 0 else "medium_tools_resume",
                "passed": passed, "model": "deepseek-v4-flash-ga", "effort": effort,
                "first_text_seconds": first_text,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "events": dict(counts), "artifact_verified": artifact_ok,
            }), flush=True)
            if not passed:
                raise SystemExit(1)
    finally:
        await runner.close()


if __name__ == "__main__":
    asyncio.run(main())
