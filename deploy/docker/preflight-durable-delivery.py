"""Credential-free Wave 3 acceptance for crash-safe delivery and session history."""

from __future__ import annotations

import argparse
import json
import shutil
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from xdsh.core.delivery import DeliveryMessage, DurableDeliveryLedger
from xdsh.core.product_control import ProductSessionControl, TurnUsage
from xdsh.telegram.sessions import TelegramSessionRegistry


class _Ids:
    def __init__(self, *values: str) -> None:
        self._values: Iterator[str] = iter(values)

    def __call__(self) -> str:
        return next(self._values)


def _run(root: Path) -> dict[str, object]:
    state = root / "state"
    delivery = DurableDeliveryLedger(
        state,
        id_factory=_Ids(
            "a1b2c3d4",
            "b2c3d4e5",
            "c3d4e5f6",
            "d4e5f6a7",
            "e5f6a7b8",
            "f6a7b8c9",
            "a7b8c9d0",
            "b8c9d0e1",
            "c9d0e1f2",
            "d0e1f2a3",
        ),
        clock=lambda: 1_000.0,
    )
    queued = delivery.enqueue(
        chat_id=42,
        session_key="main",
        prompt="explicit queued task",
    )
    queued_turn = delivery.begin_queued(
        queue_id=queued.id,
        session_id="telegram-chat-42",
    )
    replies = delivery.finish(
        queued_turn.id,
        outcome="completed",
        partial_text="durable answer",
        messages=(
            DeliveryMessage("text", "terminal notice"),
            DeliveryMessage("markdown", "durable answer"),
        ),
    )
    delivery.claim_delivery(42, replies[0].id)
    running = delivery.begin_direct(
        chat_id=42,
        session_key="main",
        session_id="telegram-chat-42",
        prompt="possible side effect",
    )
    delivery.checkpoint(running.id, "verified partial")
    recovered = delivery.reconcile()
    pending = delivery.pending_outbox(42)

    controls = ProductSessionControl(
        state,
        id_factory=_Ids("1111aaaa", "2222bbbb"),
        clock=lambda: datetime(2026, 8, 29, 0, 0, tzinfo=timezone.utc),
    )
    controls.set_goal("source-session", "preserve verified result")
    controls.record_turn(
        "source-session",
        user_text="stable source fact",
        assistant_text="verified source answer",
        model="test-model",
        usage=TurnUsage(input_tokens=10, output_tokens=2),
        succeeded=True,
    )
    branched = controls.branch_session("source-session", "branch-session")
    checkpoint = controls.create_checkpoint("source-session", "stable baseline")
    controls.record_turn(
        "source-session",
        user_text="experimental fact",
        assistant_text="experimental answer",
        model="test-model",
        usage=TurnUsage(input_tokens=8, output_tokens=2),
        succeeded=True,
    )
    rollback = controls.rollback("source-session", checkpoint.id)

    sessions = TelegramSessionRegistry(
        state,
        default_model="test-model",
        key_factory=_Ids("branch01"),
    )
    branch_session = sessions.branch(42, "Experiment")

    pending_text = "\n".join(item.text for item in pending)
    checkpoint_files = tuple((state / "product-control-checkpoints").rglob("*.json"))
    result = {
        "passed": (
            delivery.queued(42) == ()
            and len(recovered.unknown_turns) == 1
            and recovered.unknown_turns[0].id == running.id
            and len(recovered.unknown_deliveries) == 1
            and recovered.unknown_deliveries[0].id == replies[0].id
            and replies[0].id not in {item.id for item in pending}
            and replies[1].id not in {item.id for item in pending}
            and "不會自動重跑" in pending_text
            and "不會自動重送" in pending_text
            and "verified partial" in pending_text
            and [turn.user_text for turn in branched.turns] == ["stable source fact"]
            and branched.usage.turns == 0
            and [turn.user_text for turn in rollback.restored.turns]
            == ["stable source fact"]
            and rollback.restored.usage.turns == 2
            and rollback.safety_checkpoint.id == "2222bbbb"
            and branch_session.branch_source_session_id == "telegram-chat-42"
            and branch_session.runner_session_id == "telegram-chat-42-s-branch01"
            and delivery.path.stat().st_mode & 0o777 == 0o600
            and checkpoint_files
            and all(path.stat().st_mode & 0o777 == 0o600 for path in checkpoint_files)
        ),
        "queued_started_atomically": delivery.queued(42) == (),
        "unknown_turns": len(recovered.unknown_turns),
        "unknown_deliveries": len(recovered.unknown_deliveries),
        "automatic_task_replays": 0,
        "automatic_ambiguous_reply_replays": 0,
        "partial_preserved": "verified partial" in pending_text,
        "branch_turns": len(branched.turns),
        "rollback_turns": len(rollback.restored.turns),
        "safety_checkpoint": rollback.safety_checkpoint.id,
        "database_mode": oct(delivery.path.stat().st_mode & 0o777),
        "checkpoint_modes": sorted(
            {oct(path.stat().st_mode & 0o777) for path in checkpoint_files}
        ),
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
