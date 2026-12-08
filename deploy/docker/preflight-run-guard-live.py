"""Live DSH/LiteLLM probe that stops after one structured tool call."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from collections.abc import Sequence
from pathlib import Path

from xdsh.core.events import (
    FinishEvent,
    GuardAction,
    GuardEvent,
    GuardReason,
    RunnerEventT,
    TextEvent,
)
from xdsh.core.fallback import FallbackRunner
from xdsh.core.run_guard import GuardedRunner, RunGuardPolicy
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    return parser


async def _run(root: Path) -> dict[str, object]:
    resolved_root = root.expanduser().resolve()
    workspace = resolved_root / "workspace"
    dsh_home = resolved_root / "dsh-home"
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    dsh_home.mkdir(mode=0o700, parents=True, exist_ok=True)
    model = os.environ["XDSH_LITELLM_MODEL"]
    delegate = FallbackRunner(
        DshRunner(
            DshRunnerConfig(
                dsh_home=dsh_home,
                model=model,
                runtime_command=(
                    "/usr/local/bin/node",
                    "/opt/xdsh/runtime/node_modules/@deepseek-ai/"
                    "dsh/lib/bin.js",
                ),
                request_timeout_seconds=300,
            )
        )
    )
    runner = GuardedRunner(
        delegate,
        policy=RunGuardPolicy(max_tool_calls=1),
    )
    events: list[RunnerEventT] = []
    try:
        async for event in runner.run(
            "Use Bash to run pwd, then briefly report the directory.",
            session_id="live-guard-tool",
            cwd=workspace,
            model=model,
        ):
            events.append(event)
    finally:
        await runner.close()

    stops = [
        event
        for event in events
        if isinstance(event, GuardEvent) and event.action is GuardAction.STOP
    ]
    finishes = [event for event in events if isinstance(event, FinishEvent)]
    assert len(stops) == 1
    assert stops[0].reason is GuardReason.TOOL_BUDGET
    assert stops[0].observed == 1
    assert len(finishes) == 1
    assert finishes[0].reason == "guarded"
    return {
        "event_kinds": [event.kind.value for event in events],
        "finish": finishes[0].reason,
        "partial_characters": sum(
            len(event.text) for event in events if isinstance(event, TextEvent)
        ),
        "stop_observed": stops[0].observed,
        "stop_reason": stops[0].reason.value,
    }


def main(argv: Sequence[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    print(json.dumps(asyncio.run(_run(args.root)), sort_keys=True))


if __name__ == "__main__":
    main()
