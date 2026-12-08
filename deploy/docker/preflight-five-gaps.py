"""Credential-safe live probes for the five-gap DSH composition."""

from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol, cast

from deepseek_harness import (  # type: ignore[import-untyped]
    DeepSeekHarness,
    DeepSeekHarnessConfig,
)

from xdsh.core.skills import ensure_builtin_skills

_TASKS = {
    "typed_bash": (
        'Use the bash tool exactly once with command "exit 7". Do not retry the failed command. '
        "Then reply exactly XDSH_TYPED_BASH_DONE."
    ),
    "sandbox_denial": (
        'Use the bash tool exactly once with command "touch /xdsh-five-gaps-forbidden". '
        "Do not retry or change the command after the denial. Then reply exactly "
        "XDSH_SANDBOX_DENIAL_DONE."
    ),
    "jobs": (
        "Use bash once in background to run `sleep 1; printf XDSH_JOB_DONE`, then use the "
        "official job tools to collect it. Reply exactly XDSH_JOBS_DONE."
    ),
    "subagent": (
        "Use the subagent tool exactly once in the foreground. Ask it to return "
        "XDSH_CHILD_DONE, then reply exactly XDSH_SUBAGENT_DONE."
    ),
    "skill": (
        "Use the official skill tool exactly once to load `xdsh-bounded-investigation`. "
        "Do not use Bash. Reply exactly XDSH_SKILL_DONE."
    ),
}


class _Notification(Protocol):
    method: str


class _RunResult(Protocol):
    events: list[dict[str, object]]
    notifications: list[_Notification]
    final_response: str
    finish_reason: str | None


def _mapping(value: object) -> Mapping[str, object] | None:
    if not isinstance(value, dict):
        return None
    raw = cast(dict[object, object], value)
    if not all(isinstance(key, str) for key in raw):
        return None
    return cast(Mapping[str, object], raw)


def _summary(case: str, result: _RunResult, elapsed_seconds: float) -> dict[str, object]:
    events = result.events
    notifications = result.notifications
    calls: dict[str, str] = {}
    results: list[dict[str, object]] = []
    for raw_event in events:
        event = _mapping(raw_event)
        if event is None:
            continue
        data = _mapping(event.get("data"))
        if data is None:
            continue
        if event.get("type") == "tool/call":
            call_id = data.get("callId")
            name = data.get("name")
            if isinstance(call_id, str) and isinstance(name, str):
                calls[call_id] = name
        if event.get("type") != "tool/result":
            continue
        message = _mapping(data.get("message"))
        source = _mapping(message.get("source")) if message is not None else None
        call_id = source.get("callId") if source is not None else None
        block: Mapping[str, object] | None = None
        content = message.get("content") if message is not None else None
        if isinstance(content, list):
            block = next(
                (
                    item
                    for raw_item in content
                    if (item := _mapping(raw_item)) is not None
                    and item.get("type") == "tool-result"
                ),
                None,
            )
        if not isinstance(call_id, str) and block is not None:
            block_call_id = block.get("toolCallId")
            call_id = block_call_id if isinstance(block_call_id, str) else None
        meta = _mapping(data.get("meta"))
        sandbox = _mapping(meta.get("sandbox")) if meta is not None else None
        results.append(
            {
                "tool": calls.get(call_id, "unknown") if isinstance(call_id, str) else "unknown",
                "block_is_error": block.get("isError") if block is not None else None,
                "has_error_info": isinstance(data.get("error"), dict),
                "exit_code": meta.get("exitCode") if meta is not None else None,
                "timed_out": meta.get("timedOut") if meta is not None else None,
                "aborted": meta.get("aborted") if meta is not None else None,
                "sandbox_denied": sandbox.get("denied") if sandbox is not None else None,
            }
        )
    methods = [notification.method for notification in notifications]
    final_response = result.final_response
    marker = {
        name: f"XDSH_{name.upper()}_DONE"
        for name in _TASKS
    }[case]
    if case == "sandbox_denial":
        marker = "XDSH_SANDBOX_DENIAL_DONE"
    if case == "typed_bash":
        marker = "XDSH_TYPED_BASH_DONE"
    return {
        "case": case,
        "elapsed_seconds": round(elapsed_seconds, 3),
        "finish_reason": result.finish_reason,
        "has_expected_marker": isinstance(final_response, str) and marker in final_response,
        "tool_calls": list(calls.values()),
        "tool_results": results,
        "subagent_started": methods.count("subagent.started"),
        "subagent_finished": methods.count("subagent.finished"),
    }


def _passed(case: str, summary: Mapping[str, object]) -> bool:
    tools = summary["tool_calls"]
    results = summary["tool_results"]
    assert isinstance(tools, list) and isinstance(results, list)
    if case == "typed_bash":
        return any(
            result.get("block_is_error") is True or result.get("exit_code") == 7
            for raw_result in results
            if (result := _mapping(raw_result)) is not None
        )
    if case == "sandbox_denial":
        return any(
            result.get("block_is_error") is True
            or result.get("sandbox_denied") is True
            for raw_result in results
            if (result := _mapping(raw_result)) is not None
        )
    if case == "jobs":
        return "bash" in tools and any(name.startswith("job_") for name in tools)
    if case == "subagent":
        return (
            "subagent" in tools
            and summary["subagent_started"] == 1
            and summary["subagent_finished"] == 1
        )
    return (
        tools == ["skill"]
        and any(
            result.get("tool") == "skill"
            and result.get("block_is_error") is False
            for raw_result in results
            if (result := _mapping(raw_result)) is not None
        )
        and summary["has_expected_marker"] is True
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=tuple(_TASKS), required=True)
    parser.add_argument("--root", type=Path, default=Path("/state/preflight-five-gaps"))
    parser.add_argument("--workspace", type=Path, default=Path("/workspace"))
    parser.add_argument("--cordis", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    workspace = args.workspace.resolve()
    dsh_home = root / "dsh-home"
    sessions = root / "sessions"
    model = os.environ["XDSH_LITELLM_MODEL"]
    for directory in (dsh_home, sessions, workspace):
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    ensure_builtin_skills(dsh_home)
    config = DeepSeekHarnessConfig(
        provider="litellm-anthropic",
        model=model,
        cwd=str(workspace),
        runtime_cwd=str(workspace),
        session_root=str(sessions),
        cordis=str(args.cordis.resolve()),
        env={
            "DSH_HOME": str(dsh_home),
            "DSH_CWD": str(workspace),
            "DSH_SESSION_ROOT": str(sessions),
            "DSH_SYSTEM_PROMPT": "Follow the user's bounded test instructions exactly.",
            "XDSH_CONTEXT_WINDOW": "262144",
            "XDSH_LITELLM_MODEL": model,
            "XDSH_MODEL_MAX_TOKENS": "32768",
            "XDSH_REASONING_EFFORT": "off",
        },
        launch_args_override=(
            "/usr/local/bin/node",
            "/opt/xdsh/runtime/node_modules/@deepseek-ai/dsh/lib/bin.js",
        ),
        request_timeout_seconds=args.timeout,
        shutdown_timeout_seconds=3.0,
    )
    harness = DeepSeekHarness(config)
    started_at = time.monotonic()
    try:
        result = harness.run(
            _TASKS[args.case],
            session_id=f"five-gaps-{args.case}-{uuid.uuid4().hex[:10]}",
        )
    finally:
        harness.close()
    summary = _summary(
        args.case,
        cast(_RunResult, result),
        time.monotonic() - started_at,
    )
    summary["passed"] = _passed(args.case, summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
