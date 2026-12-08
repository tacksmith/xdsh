from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

from xdsh.core.events import (
    ErrorEvent,
    FinishEvent,
    RetryEvent,
    RunnerEventT,
    TextEvent,
    ToolStartEvent,
)
from xdsh.core.fallback import FallbackRunner
from xdsh.core.rate_limit import RateLimitedRunner, RateLimitPolicy
from xdsh.core.runner import ReasoningEffort


class ScriptedRunner:
    def __init__(self, error_code: str = "UPSTREAM") -> None:
        self.error_code = error_code
        self.calls: list[tuple[str | None, str | None]] = []
        self.cancelled: list[str] = []
        self.reset_sessions: list[str] = []
        self.closed = False

    async def run(
        self,
        task: str,
        *,
        session_id: str,
        cwd: Path,
        model: str | None = None,
        reasoning_effort: ReasoningEffort = "off",
        fallback: str | None = None,
        system_prompt: str | None = None,
        resume_context: str | None = None,
    ) -> AsyncIterator[RunnerEventT]:
        del task, cwd, reasoning_effort, fallback, system_prompt
        self.calls.append((model, resume_context))
        if model == "primary":
            yield TextEvent(session_id=session_id, text="primary progress")
            yield ErrorEvent(session_id=session_id, code=self.error_code, message="failed")
            yield FinishEvent(session_id=session_id, reason="error")
        else:
            yield TextEvent(session_id=session_id, text="fallback answer")
            yield FinishEvent(
                session_id=session_id,
                reason="completed",
                final_text="fallback answer",
            )

    async def cancel(self, session_id: str) -> bool:
        self.cancelled.append(session_id)
        return True

    async def reset(self, session_id: str) -> None:
        self.reset_sessions.append(session_id)

    async def close(self) -> None:
        self.closed = True


async def test_fallback_does_not_replay_task_after_tool_was_dispatched(tmp_path: Path) -> None:
    class WithEffect(ScriptedRunner):
        async def run(self, task: str, *, session_id: str, cwd: Path,
                      model: str | None = None, reasoning_effort: ReasoningEffort = "off",
                      fallback: str | None = None, system_prompt: str | None = None,
                      resume_context: str | None = None) -> AsyncIterator[RunnerEventT]:
            self.calls.append((model, resume_context))
            yield ToolStartEvent(session_id=session_id, call_id="once", name="bash")
            yield ErrorEvent(session_id=session_id, code="TIMEOUT", message="unconfirmed effect")
            yield FinishEvent(session_id=session_id, reason="error", final_text="Partial evidence")

    delegate = WithEffect()
    events = [e async for e in FallbackRunner(delegate).run(
        "research", session_id="s", cwd=tmp_path, model="primary", fallback="secondary")]
    assert delegate.calls == [("primary", None)]
    assert not any(isinstance(e, RetryEvent) for e in events)
    assert isinstance(events[-1], FinishEvent) and events[-1].final_text == "Partial evidence"


async def test_unverified_model_route_does_not_silently_select_fallback(tmp_path: Path) -> None:
    inner = ScriptedRunner("MODEL_ROUTE_UNVERIFIED")
    runner = FallbackRunner(inner)
    events = [event async for event in runner.run(
        "task", session_id="identity", cwd=tmp_path, model="primary", fallback="secondary",
    )]
    assert [model for model, _ in inner.calls] == ["primary"]
    assert not any(isinstance(event, RetryEvent) for event in events)
    assert any(isinstance(event, ErrorEvent) for event in events)


async def test_fallback_runner_suppresses_primary_terminal_failure_and_retries_once(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    inner = ScriptedRunner()
    runner = FallbackRunner(inner)

    events = [
        event
        async for event in runner.run(
            "task",
            session_id="session",
            cwd=workspace,
            model="primary",
            fallback="secondary",
            resume_context="bounded history",
        )
    ]

    assert inner.calls == [
        ("primary", "bounded history"),
        ("secondary", "bounded history"),
    ]
    assert sum(isinstance(event, RetryEvent) for event in events) == 1
    assert not any(isinstance(event, ErrorEvent) for event in events)
    finishes = [event for event in events if isinstance(event, FinishEvent)]
    assert len(finishes) == 1
    assert finishes[0].reason == "completed"


async def test_fallback_runner_never_retries_a_cancelled_turn(tmp_path: Path) -> None:
    class CancelledRunner(ScriptedRunner):
        async def run(
            self,
            task: str,
            *,
            session_id: str,
            cwd: Path,
            model: str | None = None,
            reasoning_effort: ReasoningEffort = "off",
            fallback: str | None = None,
            system_prompt: str | None = None,
            resume_context: str | None = None,
        ) -> AsyncIterator[RunnerEventT]:
            del task, cwd, reasoning_effort, fallback, system_prompt
            self.calls.append((model, resume_context))
            yield FinishEvent(session_id=session_id, reason="aborted", cancelled=True)

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    inner = CancelledRunner()
    runner = FallbackRunner(inner)

    events = [
        event
        async for event in runner.run(
            "task",
            session_id="session",
            cwd=workspace,
            model="primary",
            fallback="secondary",
        )
    ]

    assert inner.calls == [("primary", None)]
    assert len(events) == 1
    assert isinstance(events[0], FinishEvent) and events[0].cancelled


async def test_fallback_runner_suppresses_recovered_terminal_error_without_switching(
    tmp_path: Path,
) -> None:
    class RecoveredRunner(ScriptedRunner):
        async def run(
            self,
            task: str,
            *,
            session_id: str,
            cwd: Path,
            model: str | None = None,
            reasoning_effort: ReasoningEffort = "off",
            fallback: str | None = None,
            system_prompt: str | None = None,
            resume_context: str | None = None,
        ) -> AsyncIterator[RunnerEventT]:
            del task, cwd, reasoning_effort, fallback, system_prompt
            self.calls.append((model, resume_context))
            yield ErrorEvent(session_id=session_id, code="TRANSIENT", message="retry")
            yield FinishEvent(session_id=session_id, reason="completed", final_text="ok")

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    inner = RecoveredRunner()
    runner = FallbackRunner(inner)

    events = [
        event
        async for event in runner.run(
            "task",
            session_id="session",
            cwd=workspace,
            model="primary",
            fallback="secondary",
        )
    ]

    assert inner.calls == [("primary", None)]
    assert not any(isinstance(event, ErrorEvent | RetryEvent) for event in events)
    assert len(events) == 1 and isinstance(events[0], FinishEvent)


async def test_rate_limited_primary_does_not_immediately_replay_on_fallback(
    tmp_path: Path,
) -> None:
    class RateLimitedPrimary(ScriptedRunner):
        async def run(
            self,
            task: str,
            *,
            session_id: str,
            cwd: Path,
            model: str | None = None,
            reasoning_effort: ReasoningEffort = "off",
            fallback: str | None = None,
            system_prompt: str | None = None,
            resume_context: str | None = None,
        ) -> AsyncIterator[RunnerEventT]:
            del task, cwd, reasoning_effort, fallback, system_prompt, resume_context
            self.calls.append((model, None))
            yield TextEvent(session_id=session_id, text="partial")
            yield ErrorEvent(
                session_id=session_id,
                code="RATE_LIMIT",
                message="last status 429 too many requests",
                status_code=429,
                retryable=True,
            )
            yield FinishEvent(session_id=session_id, reason="rate_limited")

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    inner = RateLimitedPrimary()
    protected = RateLimitedRunner(
        inner,
        policy=RateLimitPolicy(
            max_concurrent_requests=1,
            min_interval_seconds=0,
            max_rate_limit_retries=1,
            base_backoff_seconds=1,
            max_backoff_seconds=2,
            max_retry_after_seconds=2,
            acquire_timeout_seconds=1,
            jitter_ratio=0,
        ),
    )
    runner = FallbackRunner(protected)

    events = [
        event
        async for event in runner.run(
            "task",
            session_id="session",
            cwd=workspace,
            model="primary",
            fallback="secondary",
        )
    ]

    assert inner.calls == [("primary", None)]
    assert any(isinstance(event, ErrorEvent) and event.status_code == 429 for event in events)
    assert isinstance(events[-1], FinishEvent)
    assert events[-1].reason == "rate_limited"


async def test_fallback_runner_lifecycle_delegates_to_inner(tmp_path: Path) -> None:
    inner = ScriptedRunner()
    runner = FallbackRunner(inner)

    assert await runner.cancel("session") is True
    await runner.reset("session")
    await runner.close()

    assert inner.cancelled == ["session"]
    assert inner.reset_sessions == ["session"]
    assert inner.closed is True
