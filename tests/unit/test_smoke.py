from __future__ import annotations

import errno
import os

import pytest

from xdsh.core.events import (
    ErrorEvent,
    FinishEvent,
    RetryEvent,
    TextEvent,
    ToolResultEvent,
    ToolStartEvent,
)
from xdsh.ops import smoke


def test_pty_preflight_explains_nested_dsh_sandbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def denied_openpty() -> tuple[int, int]:
        raise OSError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(os, "openpty", denied_openpty)

    with pytest.raises(smoke.SmokeFailure, match="top-level process") as failure:
        smoke._require_pty()

    assert "DSH Bash tool" in str(failure.value)
    assert "workspace-write" in str(failure.value)


def test_pty_preflight_closes_both_descriptors(monkeypatch: pytest.MonkeyPatch) -> None:
    read_fd, write_fd = os.pipe()
    monkeypatch.setattr(os, "openpty", lambda: (read_fd, write_fd))

    smoke._require_pty()

    with pytest.raises(OSError, match="Bad file descriptor"):
        os.fstat(read_fd)
    with pytest.raises(OSError, match="Bad file descriptor"):
        os.fstat(write_fd)


def test_event_diagnostic_summary_is_bounded_and_content_free() -> None:
    events = [
        TextEvent(session_id="s", text="private answer and token=never-show-this"),
        ToolStartEvent(
            session_id="s",
            call_id="call-1",
            name="bash",
            arguments={"command": "cat private.txt"},
        ),
        ToolResultEvent(
            session_id="s",
            call_id="call-1",
            content="private tool output",
            is_error=True,
        ),
        RetryEvent(session_id="s", status_code=429, attempt=2, max_attempts=3),
        ErrorEvent(session_id="s", code="UPSTREAM", status_code=429, message="secret detail"),
        FinishEvent(session_id="s", reason="completed", final_text="private final answer"),
    ]

    summary = smoke._event_diagnostic_summary(events)

    assert len(summary) <= smoke._MAX_DIAGNOSTIC_SUMMARY_CHARS
    assert "text=1" in summary
    assert "tool_start=1" in summary
    assert "tool_result=1" in summary
    assert "error=1" in summary
    assert "finish=1" in summary
    assert "upstream_statuses=429" in summary
    assert "final_chars=20" in summary
    assert "private" not in summary
    assert "token=never-show-this" not in summary
    assert "cat private.txt" not in summary


def test_event_diagnostic_summary_handles_empty_and_large_streams() -> None:
    assert smoke._event_diagnostic_summary([]) == "events=none"

    summary = smoke._event_diagnostic_summary(
        [TextEvent(session_id="s", text="x" * 500) for _ in range(2000)]
    )

    assert len(summary) <= smoke._MAX_DIAGNOSTIC_SUMMARY_CHARS
    assert "text=2000" in summary


def test_diagnostic_atom_redacts_secret_shaped_error_codes() -> None:
    assert smoke._diagnostic_atom("provider/path\nTOKEN=secret-value") == (
        "provider_path_TOKEN_REDACTED"
    )


def test_continuation_smoke_is_context_only_and_does_not_leak_recall_answer() -> None:
    seed, recall = smoke._continuation_prompts("OPAQUE_MARKER")
    assert "OPAQUE_MARKER" in seed
    assert "OPAQUE_MARKER" not in recall
    for prompt in (seed, recall):
        assert "Do not use tools" in prompt
        assert "durable memory" in prompt
    smoke._require_context_only([FinishEvent(session_id="s", reason="completed")])
    with pytest.raises(smoke.SmokeFailure, match="context-only"):
        smoke._require_context_only([
            ToolStartEvent(session_id="s", call_id="one", name="write"),
        ])
