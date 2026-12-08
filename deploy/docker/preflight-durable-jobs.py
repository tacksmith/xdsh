"""Credential-free Wave 4 acceptance for jobs, background recovery, and Cron."""

from __future__ import annotations

import argparse
import json
import shutil
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from xdsh.core.delivery import DeliveryMessage, DurableDeliveryLedger
from xdsh.core.jobs import DurableJobBoard, JobRequest, ScheduleRequest


class _Ids:
    def __init__(self, *values: str) -> None:
        self._values: Iterator[str] = iter(values)

    def __call__(self) -> str:
        return next(self._values)


def _request(
    task: str,
    *,
    dependencies: tuple[str, ...] = (),
) -> JobRequest:
    return JobRequest(
        owner_user_id=7,
        chat_id=42,
        session_key="main",
        source_session_id="telegram-chat-42",
        task=task,
        model="test-model",
        dependencies=dependencies,
    )


def _run(root: Path) -> dict[str, object]:
    now = [1_000.0]
    board = DurableJobBoard(
        root / "state",
        id_factory=_Ids(
            "aaaa1111",
            "bbbb2222",
            "cccc3333",
            "dddd4444",
            "eeee5555",
            "ffff6666",
            "aaaa2222",
            "bbbb3333",
            "cccc4444",
            "dddd5555",
            "eeee6666",
            "ffff7777",
            "aaaa3333",
            "bbbb4444",
            "cccc5555",
            "dddd6666",
        ),
        clock=lambda: now[0],
    )
    prerequisite = board.submit(_request("collect bounded evidence"))
    dependent = board.submit(
        _request("write report", dependencies=(prerequisite.id,))
    )
    interrupted = board.submit(_request("possible side effect"))
    first = board.tick("worker-old")
    prerequisite_lease = next(
        lease for lease in first.leases if lease.job.id == prerequisite.id
    )
    interrupted_lease = next(
        lease for lease in first.leases if lease.job.id == interrupted.id
    )
    board.heartbeat(interrupted_lease, partial_text="verified partial")
    board.finish(
        prerequisite_lease,
        outcome="completed",
        result_text="evidence",
    )

    takeover = board.tick("worker-new", takeover=True)
    dependent_lease = next(
        lease for lease in takeover.leases if lease.job.id == dependent.id
    )
    board.finish(dependent_lease, outcome="completed", result_text="report")
    board.control(7, 42, interrupted.id, action="retry")
    retry_lease = board.tick("worker-new").leases[0]
    board.finish(retry_lease, outcome="completed", result_text="manual retry")

    interval = board.schedule(
        ScheduleRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="interval check",
            model="test-model",
            kind="interval",
            expression="1",
            timezone="UTC",
        )
    )
    now[0] = 1_300.0
    interval_tick = board.tick(
        "worker-new",
        allowed_owner_ids=frozenset({7}),
    )
    interval_lease = interval_tick.leases[0]
    board.finish(interval_lease, outcome="completed", result_text="interval done")
    interval_after = next(
        item for item in board.snapshot(7, 42).schedules if item.id == interval.id
    )

    cron_start = datetime(2026, 8, 29, 6, 1, tzinfo=timezone.utc).timestamp()
    now[0] = cron_start
    cron = board.schedule(
        ScheduleRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="cron check",
            model="test-model",
            kind="cron",
            expression="*/5 * * * *",
            timezone="UTC",
        )
    )

    delivery = DurableDeliveryLedger(
        root / "delivery-state",
        id_factory=_Ids(
            "a1b2c3d4",
            "b2c3d4e5",
            "c3d4e5f6",
        ),
        clock=lambda: now[0],
    )
    notification = (
        DeliveryMessage("text", "background terminal"),
        DeliveryMessage("markdown", "durable result"),
    )
    first_notification = delivery.enqueue_notification(
        chat_id=42,
        dedupe_key="job:aaaa1111:attempt:1:status:completed",
        messages=notification,
    )
    repeated_notification = delivery.enqueue_notification(
        chat_id=42,
        dedupe_key="job:aaaa1111:attempt:1:status:completed",
        messages=notification,
    )
    delivery.claim_delivery(42, first_notification[0].id)
    delivery_recovery = delivery.reconcile()

    unknown = takeover.unknown_jobs[0]
    result: dict[str, object] = {
        "passed": (
            [lease.job.id for lease in first.leases]
            == [prerequisite.id, interrupted.id]
            and dependent_lease.job.id == dependent.id
            and unknown.id == interrupted.id
            and unknown.partial_text == "verified partial"
            and retry_lease.job.attempts == 2
            and retry_lease.job.runner_session_id.endswith("-a2")
            and interval_after.last_scheduled_for == 1_060.0
            and interval_after.next_run_at == 1_360.0
            and cron.next_run_at
            == datetime(2026, 8, 29, 6, 5, tzinfo=timezone.utc).timestamp()
            and [item.id for item in first_notification]
            == [item.id for item in repeated_notification]
            and len(delivery_recovery.unknown_deliveries) == 1
            and first_notification[0].id
            not in {item.id for item in delivery.pending_outbox(42)}
            and board.path.stat().st_mode & 0o777 == 0o600
            and board.root.stat().st_mode & 0o777 == 0o700
            and delivery.path.stat().st_mode & 0o777 == 0o600
        ),
        "dependency_gated": dependent_lease.job.id == dependent.id,
        "automatic_task_replays": 0,
        "unknown_jobs": len(takeover.unknown_jobs),
        "partial_preserved": unknown.partial_text == "verified partial",
        "retry_attempt": retry_lease.job.attempts,
        "retry_fresh_session": retry_lease.job.runner_session_id.endswith("-a2"),
        "interval_coalesced_next": interval_after.next_run_at,
        "cron_next": cron.next_run_at,
        "outbox_deduplicated": [item.id for item in first_notification]
        == [item.id for item in repeated_notification],
        "automatic_ambiguous_reply_replays": 0,
        "job_database_mode": oct(board.path.stat().st_mode & 0o777),
        "delivery_database_mode": oct(delivery.path.stat().st_mode & 0o777),
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    if root.exists():
        raise SystemExit("preflight root must not already exist")
    root.mkdir(mode=0o700, parents=True)
    try:
        result = _run(root)
        print(json.dumps(result, sort_keys=True))
        if not result["passed"]:
            raise SystemExit(1)
    finally:
        shutil.rmtree(root)


if __name__ == "__main__":
    main()
