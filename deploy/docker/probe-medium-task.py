"""Small real DSH task at the interactive user's current medium effort."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import time
from collections import Counter
from pathlib import Path

from xdsh.core.events import ErrorEvent, FinishEvent, TextEvent, ToolResultEvent
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


async def main(root: Path) -> None:
    root.mkdir(mode=0o700, exist_ok=False)
    cwd = root / "workspace"
    cwd.mkdir(mode=0o700)
    runner = DshRunner(DshRunnerConfig(
        dsh_home=root / "dsh-home", model="deepseek-v4-flash",
        runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
        stream_idle_timeout_seconds=30,
    ))
    started = time.monotonic()
    events: Counter[str] = Counter()
    first_model = first_text = None
    completed = False
    readback_verified = False
    try:
        async def collect() -> None:
            nonlocal first_model, first_text, completed, readback_verified
            async for event in runner.run(
                "In this isolated empty workspace, write exactly READY followed by a newline "
                "to ready.txt, read it back to verify, then reply only READY. "
                "Do not inspect other directories or perform unrelated work.",
                session_id="medium-task", cwd=cwd, reasoning_effort="medium",
            ):
                kind = event.kind.value
                events[kind] += 1
                elapsed = round(time.monotonic() - started, 3)
                if kind != "runtime" and first_model is None:
                    first_model = elapsed
                if isinstance(event, TextEvent) and first_text is None:
                    first_text = elapsed
                if isinstance(event, ToolResultEvent) and not event.is_error:
                    readback_verified |= "READY" in event.content
                if isinstance(event, ErrorEvent):
                    raise RuntimeError("Structured runner error; response body withheld")
                if isinstance(event, FinishEvent):
                    completed = event.reason == "completed"

        await asyncio.wait_for(collect(), timeout=90)
        artifact_ok = (cwd / "ready.txt").read_text() == "READY\n"
        # A combined write+read Bash operation is a valid direct solution.
        # Require evidence of readback, not an arbitrary two-tool minimum.
        passed = completed and artifact_ok and readback_verified and events["tool_start"] >= 1
        print(json.dumps({
            "passed": passed, "model": "deepseek-v4-flash", "effort": "medium",
            "first_model_seconds": first_model, "first_text_seconds": first_text,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "artifact_verified": artifact_ok, "readback_verified": readback_verified,
            "events": dict(events),
        }, sort_keys=True))
        if not passed:
            raise SystemExit(1)
    finally:
        await runner.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/state/medium-task"))
    asyncio.run(main(parser.parse_args().root))
