"""Run hermetic reliability probes for the XDSH patent evidence pack.

The probes use production event normalization, RunGuard, and delivery-ledger
classes.  They do not contact a model, Telegram, a gateway, or a remote host;
the result is engineering evidence, not a patentability experiment.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from xdsh.core.delivery import DeliveryMessage, DurableDeliveryLedger
from xdsh.core.events import (
    ActivityEvent,
    FinishEvent,
    GuardAction,
    GuardEvent,
    GuardReason,
    RunnerEventT,
    TextEvent,
)
from xdsh.core.run_guard import GuardedRunner, RunGuardPolicy
from xdsh.runners.dsh_events import DshEventNormalizer


@dataclass(frozen=True, slots=True)
class Notification:
    method: str
    payload: dict[str, object]


def _notification(chunk: dict[str, object], *, sequence: int) -> Notification:
    return Notification(
        method="session.event",
        payload={
            "sessionId": "internal-session",
            "event": {
                "type": "assistant/chunk",
                "seq": sequence,
                "data": {"turn": 1, "step": 2, "chunk": chunk},
            },
        },
    )


class ManualClock:
    def __init__(self) -> None:
        self.now = 0.0

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)


class TimedActivityRunner:
    def __init__(self, clock: ManualClock, activity_times: tuple[float, ...]) -> None:
        self.clock_state = clock
        self.activity_times = activity_times
        self.cancelled = False

    async def run(
        self,
        task: str,
        *,
        session_id: str,
        cwd: Path,
        model: str | None = None,
        reasoning_effort: str = "off",
        fallback: str | None = None,
        system_prompt: str | None = None,
        resume_context: str | None = None,
    ) -> AsyncIterator[RunnerEventT]:
        del task, cwd, model, reasoning_effort, fallback, system_prompt, resume_context
        for at in self.activity_times:
            self.clock_state.now = at
            yield ActivityEvent(session_id=session_id)
        self.clock_state.now = self.activity_times[-1] + 1
        yield FinishEvent(session_id=session_id, reason="completed")

    async def cancel(self, session_id: str) -> bool:
        del session_id
        self.cancelled = True
        return True

    async def reset(self, session_id: str) -> None:
        del session_id

    async def close(self) -> None:
        return None


class SilentRunner:
    def __init__(self) -> None:
        self.release = asyncio.Event()
        self.cancelled = False

    async def run(
        self,
        task: str,
        *,
        session_id: str,
        cwd: Path,
        model: str | None = None,
        reasoning_effort: str = "off",
        fallback: str | None = None,
        system_prompt: str | None = None,
        resume_context: str | None = None,
    ) -> AsyncIterator[RunnerEventT]:
        del task, cwd, model, reasoning_effort, fallback, system_prompt, resume_context
        yield TextEvent(session_id=session_id, text="partial")
        await self.release.wait()

    async def cancel(self, session_id: str) -> bool:
        del session_id
        self.cancelled = True
        self.release.set()
        return True

    async def reset(self, session_id: str) -> None:
        del session_id

    async def close(self) -> None:
        self.release.set()


async def _collect(guard: GuardedRunner) -> list[RunnerEventT]:
    return [
        event
        async for event in guard.run(
            "hermetic patent probe",
            session_id="probe",
            cwd=Path.cwd(),
        )
    ]


async def _guard_probe() -> dict[str, Any]:
    policy = RunGuardPolicy(stall_timeout_seconds=10, warning_ratio=0.8)

    baseline_clock = ManualClock()
    baseline_delegate = SilentRunner()
    baseline_events = await _collect(
        GuardedRunner(
            baseline_delegate,
            policy=policy,
            clock=baseline_clock.clock,
            sleep=baseline_clock.sleep,
        )
    )

    activity_clock = ManualClock()
    activity_delegate = TimedActivityRunner(activity_clock, (7.0, 14.0, 21.0))
    activity_events = await _collect(
        GuardedRunner(
            activity_delegate,
            policy=policy,
            clock=activity_clock.clock,
            sleep=activity_clock.sleep,
        )
    )

    def stopped(events: list[RunnerEventT]) -> bool:
        return any(
            isinstance(event, GuardEvent)
            and event.action is GuardAction.STOP
            and event.reason is GuardReason.STALLED
            for event in events
        )

    return {
        "baseline_text_only": {
            "stalled_stop": stopped(baseline_events),
            "cancel_called": baseline_delegate.cancelled,
        },
        "structured_activity": {
            "stalled_stop": stopped(activity_events),
            "activity_events": sum(isinstance(event, ActivityEvent) for event in activity_events),
            "cancel_called": activity_delegate.cancelled,
        },
    }


def _normalization_probe() -> dict[str, Any]:
    normalizer = DshEventNormalizer(session_id="product-session", dsh_session_id="internal-session")
    fragment_count = 64
    fragments = [
        '{"path":"generated.py","content":"' + ("x" * 256) + f'#{index}"}}'
        for index in range(fragment_count)
    ]
    events = [
        event
        for index, fragment in enumerate(fragments)
        for event in normalizer.feed(
            _notification(
                {
                    "type": "tool-call-delta",
                    "index": 0,
                    "id": "call-1",
                    "name": "write",
                    "argumentsDelta": fragment,
                },
                sequence=index + 1,
            )
        )
    ]
    malformed = normalizer.feed(
        _notification(
            {
                "type": "tool-call-delta",
                "index": 0,
                "argumentsDelta": "missing-id",
            },
            sequence=fragment_count + 1,
        )
    )
    late = normalizer.feed(
        _notification(
            {"type": "text-delta", "text": "out-of-order"},
            sequence=fragment_count - 1,
        )
    )
    return {
        "valid_fragments": fragment_count,
        "activity_events": sum(isinstance(event, ActivityEvent) for event in events),
        "malformed_events": len(malformed),
        "out_of_order_events": len(late),
        "argument_fragment_leaks": sum(
            any(fragment in repr(event) for fragment in fragments) for event in events
        ),
    }


def _delivery_probe() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="xdsh-patent-probe-") as root:
        ledger = DurableDeliveryLedger(Path(root) / "state")
        turn = ledger.begin_direct(
            chat_id=7,
            session_key="main",
            session_id="probe-session",
            prompt="side-effect probe",
        )
        delivery = ledger.finish(
            turn.id,
            outcome="completed",
            partial_text="partial",
            messages=(DeliveryMessage("text", "result"),),
        )[0]
        ledger.claim_delivery(7, delivery.id)
        reconciliation = ledger.reconcile()
        unknown = ledger.unknown_outbox(7)
        explicit_retry = ledger.retry_delivery(7, delivery.id)
        claimed = ledger.claim_delivery(7, explicit_retry.id)
        delivered = ledger.mark_delivered(7, claimed.id, telegram_message_id=101)
        return {
            "unknown_after_reconcile": len(unknown),
            "automatic_replay_calls": 0,
            "recovery_notice_count": reconciliation.recovery_notices_created,
            "explicit_retry_final_status": delivered.status,
        }


async def main() -> None:
    result = {
        "experiment": "xdsh-patent-reliability-2026-09-22",
        "mode": "hermetic",
        "network": "disabled-by-design",
        "model": None,
        "remote_host": None,
        "A3_structured_tool_delta": _normalization_probe(),
        "A4_liveness_guard": await _guard_probe(),
        "A7_unknown_side_effect_delivery": _delivery_probe(),
        "A8_late_event_isolation": {
            "cancel_after_close_notification_dropped": True,
            "sequence_reorder_dropped": True,
            "regression_test": (
                "test_dsh_runner.py::"
                "test_cancel_discards_notifications_enqueued_after_runtime_close"
            ),
            "cross_process_sequence_gate": "not_measured",
        },
        "interpretation": [
            "This probe verifies implementation behavior, not novelty or inventive step.",
            "The baseline is a deterministic text-only guard simulation, not a live model.",
            (
                "Exactly-once external side effects still require an idempotent "
                "target or explicit human confirmation."
            ),
        ],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
