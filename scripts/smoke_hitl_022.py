#!/usr/bin/env python3
"""Native HITL round-trip smoke for XDSH 0.2.

Covers the two native human-in-the-loop surfaces:
  1. ask_user_question -> respond_hitl(answer) -> tool success;
  2. sandbox escalation -> approval request -> reject and allow-once.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import smoke_dsh022 as provider

from xdsh.core.events import (
    ApprovalRequestEvent,
    FinishEvent,
    QuestionRequestEvent,
    ToolResultEvent,
)
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


async def _approval_case(
    runner: DshRunner,
    workspace: Path,
    outcome: str,
) -> tuple[bool, str]:
    events: list[object] = []
    approvals = 0
    async for event in runner.run(
        "ESCALATE_DEMO", session_id=f"approval-{outcome}", cwd=workspace
    ):
        events.append(event)
        if isinstance(event, ApprovalRequestEvent):
            assert event.tool_name == "bash", event.tool_name
            assert runner.respond_hitl(event.request_id, outcome)
            approvals += 1
    assert approvals == 1, approvals
    results = [event for event in events if isinstance(event, ToolResultEvent)]
    assert results, [type(event).__name__ for event in events]
    finish = [event for event in events if isinstance(event, FinishEvent)][-1]
    assert finish.reason == "completed", finish.reason
    return results[-1].is_error, results[-1].content


async def run_smoke() -> dict[str, object]:
    launcher = provider._DEFAULT_BIN.resolve()
    server, port = provider._start_provider()
    root = Path(tempfile.mkdtemp(prefix="xdsh-hitl-022-"))
    workspace = root / "workspace"
    workspace.mkdir()
    home = root / "dsh-home"
    os.environ["XDSH_LITELLM_BASE_URL"] = f"http://127.0.0.1:{port}"
    os.environ["XDSH_LITELLM_API_KEY"] = "synthetic-hitl-key"
    config = DshRunnerConfig(
        dsh_home=home,
        model="fake-model",
        runtime_command=("node", str(launcher), "--profile", "sdk"),
        context_window=32768,
        model_max_tokens=4096,
        hitl_enabled=True,
        hitl_timeout_seconds=60.0,
    )
    runner = DshRunner(config, route_verifier=provider._Allow())
    summary: dict[str, object] = {}
    try:
        events: list[object] = []
        answered = 0
        async for event in runner.run(
            "ASK_DEMO", session_id="hitl-session", cwd=workspace
        ):
            events.append(event)
            if isinstance(event, QuestionRequestEvent):
                assert event.questions[0]["id"] == "q1"
                assert runner.respond_hitl(
                    event.request_id,
                    {"answers": [{"id": "q1", "selected": ["A"]}]},
                )
                answered += 1
        assert answered == 1, answered
        question_results = [
            event for event in events if isinstance(event, ToolResultEvent)
        ]
        assert question_results and not question_results[-1].is_error

        reject_error, reject_text = await _approval_case(runner, workspace, "rejected")
        assert reject_error is True, reject_text
        assert "rejected" in reject_text.lower(), reject_text

        allow_error, allow_text = await _approval_case(runner, workspace, "allowed-once")
        assert allow_error is False, allow_text
        assert "escalated-ok" in allow_text, allow_text

        bodies = server.requests  # type: ignore[attr-defined]
        assert any(b"A" in body for body in bodies), "answer not delivered to provider"
        summary = {
            "ok": True,
            "question_answered": answered,
            "approval_rejected": reject_error,
            "approval_allowed": not allow_error,
            "allowed_content": allow_text.strip(),
        }
    finally:
        await runner.close()
        server.shutdown()
        server.server_close()
        shutil.rmtree(root, ignore_errors=True)
    return summary


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_smoke()), ensure_ascii=False))
