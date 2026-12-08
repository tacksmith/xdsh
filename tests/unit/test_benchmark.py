from __future__ import annotations

import asyncio
import json
import math
import os
from pathlib import Path

import pytest

from xdsh.core.events import FinishEvent
from xdsh.ops.benchmark import (
    _progress_payload,
    _runner_succeeded,
    _runtime_command,
    _safe_error,
    _validate_task_timeout,
    _wait_for_status_interval,
    _workspace_fingerprint,
    _write_result,
)


def test_runtime_command_uses_explicit_argv_and_safe_default() -> None:
    assert _runtime_command("node /tmp/runtime.js") == ("node", "/tmp/runtime.js")
    assert len(_runtime_command(None)) == 2


def test_runtime_command_rejects_unparseable_or_empty_input() -> None:
    with pytest.raises(ValueError):
        _runtime_command('"unterminated')
    assert _runtime_command("   ") == _runtime_command(None)


def test_safe_error_redacts_tokens_and_url_credentials() -> None:
    error = RuntimeError(
        "Bearer super-secret-token https://alice:password@example.test sk-1234567890"
    )

    safe = _safe_error(error)

    assert "super-secret-token" not in safe
    assert "password" not in safe
    assert "sk-1234567890" not in safe
    assert "***" in safe


def test_safe_error_redacts_private_keys_and_telegram_tokens() -> None:
    error = RuntimeError(
        "-----BEGIN PRIVATE KEY-----private-material-----END PRIVATE KEY----- "
        "123456789:abcdefghijklmnopqrstuvwxyz123456"
    )

    safe = _safe_error(error)

    assert "private-material" not in safe
    assert "abcdefghijklmnopqrstuvwxyz123456" not in safe


def test_runner_succeeded_excludes_bounded_terminal_stops() -> None:
    assert _runner_succeeded(FinishEvent(session_id="s", reason="completed"))
    assert not _runner_succeeded(FinishEvent(session_id="s", reason="max-tokens"))
    assert not _runner_succeeded(FinishEvent(session_id="s", reason="guarded"))
    assert not _runner_succeeded(FinishEvent(session_id="s", reason="aborted", cancelled=True))
    assert not _runner_succeeded(None)


def test_workspace_fingerprint_is_content_summary_without_symlink_targets(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("alpha", encoding="utf-8")
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested" / "b.txt").write_text("beta", encoding="utf-8")
    os.symlink(tmp_path / "a.txt", tmp_path / "link.txt")

    count, total_bytes, digest = _workspace_fingerprint(tmp_path)

    assert count == 2
    assert total_bytes == len("alpha") + len("beta")
    assert len(digest) == 64


def test_write_result_is_atomic_and_mode_600(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "result.json"

    _write_result(target, {"benchmark_result": "aggregate_only"})

    assert target.read_text(encoding="utf-8") == '{"benchmark_result": "aggregate_only"}\n'
    assert target.stat().st_mode & 0o777 == 0o600


def test_benchmark_timeout_zero_disables_deadline_and_positive_is_opt_in() -> None:
    assert _validate_task_timeout(0) is None
    assert _validate_task_timeout(7 * 86_400) == 604_800.0

    for invalid in (-1, math.inf, math.nan):
        with pytest.raises(ValueError, match="zero or a finite positive number"):
            _validate_task_timeout(invalid)


def test_progress_payload_is_aggregate_only() -> None:
    payload = _progress_payload(
        benchmark_id="terminal-bench-science/linked-cell-suppression@v0.1.0",
        session_id="science-24h",
        model="local-model",
        provider="litellm-anthropic",
        state="running",
        elapsed_ms=12_000,
        last_activity_ms=500,
        event_count=7,
        event_kinds={"activity": 2, "tool_start": 1},
        tool_calls=1,
        retries=0,
        guards=0,
        input_tokens=123,
        output_tokens=45,
    )

    assert payload["benchmark_result"] == "aggregate_progress_only"
    assert payload["state"] == "running"
    assert payload["last_activity_ms"] == 500
    serialized = json.dumps(payload)
    assert "prompt" not in serialized
    assert "text" not in serialized
    assert "reasoning" not in serialized


def test_status_interval_handles_python_310_asyncio_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class LegacyAsyncioTimeout(Exception):
        pass

    async def raise_legacy_timeout(awaitable: object, *, timeout: float) -> None:
        assert timeout == 30.0
        close = getattr(awaitable, "close", None)
        if close is not None:
            close()
        raise LegacyAsyncioTimeout

    monkeypatch.setattr(asyncio, "TimeoutError", LegacyAsyncioTimeout)
    monkeypatch.setattr(asyncio, "wait_for", raise_legacy_timeout)

    assert asyncio.run(_wait_for_status_interval(asyncio.Event(), timeout=30.0)) is False


def test_checked_in_manifest_is_task_only() -> None:
    manifest_path = (
        Path(__file__).parents[2]
        / "docs"
        / "research"
        / "agent-benchmark-manifest.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    forbidden = {
        "answer",
        "final_answer",
        "gold",
        "reference_solution",
        "reference_patch",
        "test_patch",
        "grader_output",
        "raw_prompt",
    }

    def walk(value: object) -> None:
        if isinstance(value, dict):
            assert not forbidden.intersection(value)
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    assert manifest["answer_present"] is False
    assert all(task["answer_present"] is False for task in manifest["tasks"])
    walk(manifest)
