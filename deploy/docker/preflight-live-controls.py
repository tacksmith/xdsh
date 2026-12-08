"""Live, credential-safe probes for cold resume, fallback, and workspace review."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

from xdsh.core.events import ErrorEvent, FinishEvent, RetryEvent, RunnerEventT
from xdsh.core.fallback import FallbackRunner
from xdsh.core.models import LiteLlmModelCatalog
from xdsh.core.product_control import ProductSessionControl, TurnUsage
from xdsh.ops.litellm_review import LiteLlmWorkspaceReviewer
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--model", default=os.environ.get("XDSH_LITELLM_MODEL"))
    parser.add_argument(
        "--runtime-command",
        default=os.environ.get("XDSH_DSH_RUNTIME_COMMAND"),
    )
    parser.add_argument("--task-timeout", type=float, default=180.0)
    return parser


async def _collect(stream: AsyncIterator[RunnerEventT]) -> list[RunnerEventT]:
    return [event async for event in stream]


def _final_text(events: Sequence[RunnerEventT]) -> str:
    return "\n".join(
        event.final_text for event in events if isinstance(event, FinishEvent)
    )


def _completed(events: Sequence[RunnerEventT]) -> bool:
    return any(
        isinstance(event, FinishEvent)
        and not event.cancelled
        and event.reason.casefold() in {"completed", "complete", "success", "succeeded"}
        for event in events
    )


def _runner(
    root: Path,
    *,
    model: str,
    runtime_command: tuple[str, ...],
    timeout: float,
) -> DshRunner:
    return DshRunner(
        DshRunnerConfig(
            dsh_home=root,
            model=model,
            runtime_command=runtime_command,
            request_timeout_seconds=timeout,
        )
    )


async def _run(args: argparse.Namespace) -> dict[str, object]:
    root = args.root.expanduser().resolve()
    if root == Path(root.anchor) or ".xclaude" in root.parts or ".dsh" in root.parts:
        raise RuntimeError("live-control root is unsafe")
    if not isinstance(args.model, str) or not args.model.strip():
        raise RuntimeError("model is required")
    runtime_command = tuple(shlex.split(args.runtime_command or ""))
    if not runtime_command:
        raise RuntimeError("runtime command is required")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    workspace = root / "workspace"
    workspace.mkdir(mode=0o700)
    controls = ProductSessionControl(root / "state")
    session_id = f"live-resume-{uuid.uuid4().hex[:10]}"
    marker = f"XDSH_COLD_RESUME_{uuid.uuid4().hex[:10]}"

    first = _runner(
        root / "dsh-home",
        model=args.model,
        runtime_command=runtime_command,
        timeout=args.task_timeout,
    )
    resume_started = time.monotonic()
    try:
        seed_events = await asyncio.wait_for(
            _collect(
                first.run(
                    f'Remember the opaque marker "{marker}". Reply with exactly "STORED".',
                    session_id=session_id,
                    cwd=workspace,
                )
            ),
            timeout=args.task_timeout,
        )
    finally:
        await first.close()
    if not _completed(seed_events) or "STORED" not in _final_text(seed_events):
        raise RuntimeError("cold-resume seed failed")
    controls.record_turn(
        session_id,
        user_text=f'Remember the opaque marker "{marker}".',
        assistant_text="STORED",
        model=args.model,
        usage=TurnUsage(),
        succeeded=True,
    )
    prepared = controls.prepare_task(
        session_id,
        "What opaque marker did I ask you to remember? Reply with that marker only.",
        workspace=workspace,
    )
    if prepared.resume_context is None:
        raise RuntimeError("cold-resume context was not prepared")
    second = _runner(
        root / "dsh-home",
        model=args.model,
        runtime_command=runtime_command,
        timeout=args.task_timeout,
    )
    try:
        resumed_events = await asyncio.wait_for(
            _collect(
                second.run(
                    prepared.task,
                    session_id=session_id,
                    cwd=workspace,
                    resume_context=prepared.resume_context,
                )
            ),
            timeout=args.task_timeout,
        )
    finally:
        await second.close()
    if not _completed(resumed_events) or marker not in _final_text(resumed_events):
        raise RuntimeError("cold-resume marker was not recalled")
    resume_elapsed = time.monotonic() - resume_started

    fallback_marker = f"XDSH_FALLBACK_{uuid.uuid4().hex[:10]}"
    fallback_session = f"live-fallback-{uuid.uuid4().hex[:10]}"
    directory = await LiteLlmModelCatalog(
        os.environ["XDSH_LITELLM_BASE_URL"]
    ).snapshot()
    primary_failure_model = next(
        (model for model in directory.models if "glm" in model.casefold()),
        None,
    )
    if primary_failure_model is None:
        raise RuntimeError("catalog has no verified high-reasoning rejection route")
    fallback_model = args.model
    if fallback_model == primary_failure_model:
        fallback_model = next(
            (
                model
                for model in directory.models
                if model != primary_failure_model and "glm" not in model.casefold()
            ),
            "",
        )
    if not fallback_model:
        raise RuntimeError("catalog has no distinct fallback route")
    fallback = FallbackRunner(
        _runner(
            root / "fallback-dsh-home",
            model=fallback_model,
            runtime_command=runtime_command,
            timeout=args.task_timeout,
        )
    )
    fallback_started = time.monotonic()
    try:
        fallback_events = await asyncio.wait_for(
            _collect(
                fallback.run(
                    f'Reply with exactly "{fallback_marker}". Do not use tools.',
                    session_id=fallback_session,
                    cwd=workspace,
                    model=primary_failure_model,
                    reasoning_effort="high",
                    fallback=fallback_model,
                )
            ),
            timeout=args.task_timeout * 2,
        )
    finally:
        await fallback.close()
    if not any(isinstance(event, RetryEvent) for event in fallback_events):
        finish_reasons = [
            event.reason for event in fallback_events if isinstance(event, FinishEvent)
        ]
        raise RuntimeError(
            "fallback switch event was not emitted; "
            f"event_kinds={[event.kind.value for event in fallback_events]}; "
            f"finish_reasons={finish_reasons}"
        )
    if any(isinstance(event, ErrorEvent) for event in fallback_events):
        raise RuntimeError("recovered primary error leaked past fallback policy")
    if not _completed(fallback_events) or fallback_marker not in _final_text(fallback_events):
        raise RuntimeError("fallback model did not complete the task")
    fallback_elapsed = time.monotonic() - fallback_started

    review_source = workspace / "review_target.py"
    review_source.write_text("def add(left: int, right: int) -> int:\n    return left + right\n")
    reviewer = LiteLlmWorkspaceReviewer(
        base_url=os.environ["XDSH_LITELLM_BASE_URL"],
        model=args.model,
        timeout_seconds=args.task_timeout,
        max_files=4,
        max_chars=8_000,
        max_file_chars=4_000,
        max_output_tokens=512,
    )
    review_started = time.monotonic()
    review = await reviewer.review(workspace=workspace, scope=review_source.name)
    review_elapsed = time.monotonic() - review_started

    return {
        "status": "passed",
        "cold_resume": {
            "elapsed_seconds": round(resume_elapsed, 3),
            "generation_advanced": True,
            "marker_recalled": True,
        },
        "fallback": {
            "elapsed_seconds": round(fallback_elapsed, 3),
            "switches": sum(isinstance(event, RetryEvent) for event in fallback_events),
            "completed": True,
            "primary_failure_route": primary_failure_model,
            "fallback_route": fallback_model,
        },
        "review": {
            "elapsed_seconds": round(review_elapsed, 3),
            "files": review.files_reviewed,
            "evidence_characters": review.evidence_characters,
            "output_characters": len(review.markdown),
            "truncated": review.truncated,
            "tools": 0,
        },
    }


def main(argv: Sequence[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    try:
        result = asyncio.run(_run(args))
    except BaseException as error:
        print(
            json.dumps(
                {
                    "status": "failed",
                    "error_type": type(error).__name__,
                    "error": str(error),
                },
                ensure_ascii=False,
            )
        )
        raise SystemExit(1) from error
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
