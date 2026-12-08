"""Credential-free container preflight for runner-neutral task protection."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path

from xdsh.core.events import (
    ActivityEvent,
    FinishEvent,
    GuardAction,
    GuardEvent,
    GuardReason,
    RetryEvent,
    RunnerEventT,
    TextEvent,
    ToolStartEvent,
    UsageEvent,
)
from xdsh.core.run_guard import GuardedRunner, RunGuardPolicy
from xdsh.core.runner import ReasoningEffort
from xdsh.runners.dsh_events import DshEventNormalizer
from xdsh.telegram.render import TurnRenderer


class _ScriptedRunner:
    def __init__(self, events: tuple[RunnerEventT, ...]) -> None:
        self.events = events
        self.cancelled = 0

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
        del task, cwd, model, reasoning_effort, fallback, system_prompt, resume_context
        for event in self.events:
            yield event

    async def cancel(self, session_id: str) -> bool:
        del session_id
        self.cancelled += 1
        return True

    async def reset(self, session_id: str) -> None:
        del session_id

    async def close(self) -> None:
        return None


class _BlockingRunner(_ScriptedRunner):
    def __init__(self) -> None:
        super().__init__(())
        self.release = asyncio.Event()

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
        del task, cwd, model, reasoning_effort, fallback, system_prompt, resume_context
        yield TextEvent(session_id=session_id, text="bounded partial")
        await self.release.wait()


class _ManualTime:
    def __init__(self) -> None:
        self.now = 0.0

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


class _TimedActivityRunner(_ScriptedRunner):
    def __init__(
        self,
        manual: _ManualTime,
        *,
        activity_times: tuple[float, ...],
        finish_at: float,
    ) -> None:
        super().__init__(())
        self.manual = manual
        self.activity_times = activity_times
        self.finish_at = finish_at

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
        del task, cwd, model, reasoning_effort, fallback, system_prompt, resume_context
        for activity_at in self.activity_times:
            self.manual.now = activity_at
            yield ActivityEvent(session_id=session_id)
        self.manual.now = self.finish_at
        yield FinishEvent(session_id=session_id, reason="completed")


async def _collect(runner: GuardedRunner, session_id: str) -> tuple[RunnerEventT, ...]:
    events = [
        event
        async for event in runner.run(
            "offline preflight",
            session_id=session_id,
            cwd=Path("/workspace"),
        )
    ]
    return tuple(events)


def _stop(events: tuple[RunnerEventT, ...]) -> GuardEvent:
    return next(
        event
        for event in events
        if isinstance(event, GuardEvent) and event.action is GuardAction.STOP
    )


async def _main() -> None:
    normalizer = DshEventNormalizer(
        session_id="long-active",
        dsh_session_id="dsh-long-active",
    )
    secret_fragment = '{"content":"must-not-cross-the-event-boundary"}'
    normalized_activity = normalizer.feed(
        {
            "method": "session.event",
            "params": {
                "sessionId": "dsh-long-active",
                "event": {
                    "type": "assistant/chunk",
                    "seq": 1,
                    "time": 1,
                    "data": {
                        "chunk": {
                            "type": "tool-call-delta",
                            "index": 0,
                            "id": "call-1",
                            "name": "write",
                            "argumentsDelta": secret_fragment,
                        }
                    },
                },
            },
        }
    )
    assert len(normalized_activity) == 1
    assert isinstance(normalized_activity[0], ActivityEvent)
    assert secret_fragment not in repr(normalized_activity[0])

    long_manual = _ManualTime()
    long_delegate = _TimedActivityRunner(
        long_manual,
        activity_times=tuple(float(second) for second in range(300, 172_801, 300)),
        finish_at=172_900.0,
    )
    long_events = await _collect(
        GuardedRunner(
            long_delegate,
            policy=RunGuardPolicy(stall_timeout_seconds=600),
            clock=long_manual.clock,
            sleep=long_manual.sleep,
        ),
        "long-active",
    )
    assert long_delegate.cancelled == 0
    assert isinstance(long_events[-1], FinishEvent)
    assert not any(isinstance(event, GuardEvent) for event in long_events)

    retry_delegate = _ScriptedRunner(
        (
            TextEvent(session_id="retry", text="partial"),
            RetryEvent(session_id="retry"),
            RetryEvent(session_id="retry"),
            RetryEvent(session_id="retry"),
            TextEvent(session_id="retry", text="unreachable"),
        )
    )
    retry_events = await _collect(
        GuardedRunner(
            retry_delegate,
            policy=RunGuardPolicy(max_retries_without_progress=3),
        ),
        "retry",
    )
    retry_stop = _stop(retry_events)
    assert retry_stop.reason is GuardReason.RETRY_BUDGET
    assert retry_delegate.cancelled == 1

    token_delegate = _ScriptedRunner(
        (
            UsageEvent(session_id="token", input_tokens=60, output_tokens=10),
            UsageEvent(session_id="token", input_tokens=35, output_tokens=5),
        )
    )
    token_events = await _collect(
        GuardedRunner(
            token_delegate,
            policy=RunGuardPolicy(max_total_tokens=100),
        ),
        "token",
    )
    token_stop = _stop(token_events)
    assert token_stop.reason is GuardReason.TOKEN_BUDGET

    tool_delegate = _ScriptedRunner(
        (
            ToolStartEvent(
                session_id="tool",
                call_id="same-1",
                name="bash",
                arguments={"command": "touch /outside"},
            ),
            ToolStartEvent(
                session_id="tool",
                call_id="different-1",
                name="bash",
                arguments={"command": "pwd"},
            ),
            ToolStartEvent(
                session_id="tool",
                call_id="same-2",
                name="bash",
                arguments={"command": "touch /outside"},
            ),
            ToolStartEvent(
                session_id="tool",
                call_id="different-2",
                name="bash",
                arguments={"command": "ls"},
            ),
            ToolStartEvent(
                session_id="tool",
                call_id="same-3",
                name="bash",
                arguments={"command": "touch /outside"},
            ),
        )
    )
    tool_events = await _collect(
        GuardedRunner(
            tool_delegate,
            policy=RunGuardPolicy(max_same_tool_calls=3),
        ),
        "tool",
    )
    assert _stop(tool_events).reason is GuardReason.REPEATED_TOOL

    blocking_delegate = _BlockingRunner()
    manual = _ManualTime()
    stall_events = await _collect(
        GuardedRunner(
            blocking_delegate,
            policy=RunGuardPolicy(stall_timeout_seconds=10),
            clock=manual.clock,
            sleep=manual.sleep,
        ),
        "stall",
    )
    stall_stop = _stop(stall_events)
    assert stall_stop.reason is GuardReason.STALLED

    renderer = TurnRenderer(max_answer_chars=1_000)
    for event in stall_events:
        renderer.accept(event)
    assert renderer.answer_chunks() == ("bounded partial",)
    assert renderer.finish == FinishEvent(session_id="stall", reason="guarded")

    normal_events = await _collect(
        GuardedRunner(
            _ScriptedRunner(
                (
                    TextEvent(session_id="normal", text="done"),
                    FinishEvent(session_id="normal", reason="completed"),
                )
            )
        ),
        "normal",
    )
    assert not any(isinstance(event, GuardEvent) for event in normal_events)
    normal_finish = normal_events[-1]
    assert isinstance(normal_finish, FinishEvent)

    print(
        json.dumps(
            {
                "long_active_hours": round(long_manual.now / 3_600, 1),
                "normal_finish": normal_finish.reason,
                "partial_retained": len(renderer.answer_chunks()[0]),
                "retry_stop": retry_stop.observed,
                "stall_stop_seconds": stall_stop.observed,
                "token_stop": token_stop.observed,
                "tool_stop": _stop(tool_events).observed,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    asyncio.run(_main())
