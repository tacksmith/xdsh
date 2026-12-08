from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from xdsh.core.delivery import (
    DeliveryLedgerError,
    DeliveryMessage,
    DurableDeliveryLedger,
)


class IdFactory:
    def __init__(self, *values: str) -> None:
        self._values: Iterator[str] = iter(values)

    def __call__(self) -> str:
        return next(self._values)


def test_late_report_appends_after_original_and_remains_idempotent_on_restart(
    tmp_path: Path,
) -> None:
    ledger = DurableDeliveryLedger(tmp_path)
    turn = ledger.begin_direct(chat_id=42, session_key="main", session_id="session", prompt="task")
    original = ledger.finish(
        turn.id, outcome="failed", partial_text="partial analysis",
        messages=(DeliveryMessage("markdown", "original report"),),
    )[0]
    args = dict(chat_id=42, turn_id=turn.id, dedupe_key="late:generation:42",
                messages=(DeliveryMessage("markdown", "late report"),))
    late = ledger.enqueue_notification(**args)  # type: ignore[arg-type]
    assert len(late) == 1 and late[0].turn_id == turn.id
    assert late[0].position > original.position
    # Native follow-up cannot jump ahead of the original answer.
    assert [item.id for item in ledger.pending_outbox(42)] == [original.id]
    ledger.claim_delivery(42, original.id)
    ledger.mark_delivered(42, original.id, telegram_message_id=10)
    assert [item.id for item in ledger.pending_outbox(42)] == [late[0].id]
    reloaded = DurableDeliveryLedger(tmp_path)
    assert reloaded.enqueue_notification(**args) == late  # type: ignore[arg-type]
    assert reloaded.health_summary().running_turns == 0
    with pytest.raises(DeliveryLedgerError):
        reloaded.enqueue_notification(
            chat_id=7, turn_id=turn.id, dedupe_key="late:wrong-chat",
            messages=(DeliveryMessage("markdown", "late report"),),
        )


def test_cancelled_turn_suppresses_late_report_and_running_turn_defers_it(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path)
    turn = ledger.begin_direct(chat_id=42, session_key="main", session_id="session", prompt="task")
    with pytest.raises(DeliveryLedgerError):
        ledger.enqueue_notification(
            chat_id=42, turn_id=turn.id, dedupe_key="late:still-running",
            messages=(DeliveryMessage("markdown", "late report"),),
        )
    ledger.finish(turn.id, outcome="cancelled", partial_text="partial", messages=())
    assert ledger.enqueue_notification(
        chat_id=42, turn_id=turn.id, dedupe_key="late:cancelled",
        messages=(DeliveryMessage("markdown", "must not deliver"),),
    ) == ()


def test_queue_turn_checkpoint_and_ordered_outbox_are_durable(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5", "c3d4e5f6", "d4e5f6a7"),
        clock=lambda: 1_000.0,
    )
    queued = ledger.enqueue(
        chat_id=42,
        session_key="main",
        prompt="分析部署狀態",
    )

    turn = ledger.begin_queued(
        queue_id=queued.id,
        session_id="telegram-chat-42",
    )
    checkpoint = ledger.checkpoint(
        turn.id,
        "部分答案 API_KEY=super-secret-value",
    )
    outbox = ledger.finish(
        turn.id,
        outcome="completed",
        partial_text=checkpoint.partial_text,
        messages=(
            DeliveryMessage("text", "完成提示"),
            DeliveryMessage("markdown", "# 最終答案"),
        ),
    )

    assert ledger.queued(42) == ()
    assert checkpoint.partial_text == "部分答案 API_KEY=[REDACTED]"
    assert [item.kind for item in outbox] == ["text", "markdown"]
    first = ledger.claim_delivery(42, outbox[0].id)
    assert first.status == "sending"
    assert ledger.mark_delivered(42, first.id, telegram_message_id=99).status == "delivered"
    assert [item.id for item in ledger.pending_outbox(42)] == [outbox[1].id]
    assert ledger.path.stat().st_mode & 0o777 == 0o600
    assert ledger.root.stat().st_mode & 0o777 == 0o700

    reloaded = DurableDeliveryLedger(tmp_path / "state")
    assert [item.text for item in reloaded.pending_outbox(42)] == ["# 最終答案"]


def test_reconcile_never_replays_ambiguous_task_or_delivery(tmp_path: Path) -> None:
    ids = IdFactory(
        "a1b2c3d4",
        "b2c3d4e5",
        "c3d4e5f6",
        "d4e5f6a7",
        "e5f6a7b8",
        "f6a7b8c9",
        "a7b8c9d0",
        "b8c9d0e1",
    )
    ledger = DurableDeliveryLedger(
        tmp_path / "state",
        id_factory=ids,
        clock=lambda: 1_000.0,
    )
    running = ledger.begin_direct(
        chat_id=42,
        session_key="main",
        session_id="telegram-chat-42",
        prompt="可能寫入檔案的任務",
    )
    ledger.checkpoint(running.id, "已完成安全讀取")
    completed = ledger.begin_direct(
        chat_id=42,
        session_key="main",
        session_id="telegram-chat-42",
        prompt="只讀任務",
    )
    delivery = ledger.finish(
        completed.id,
        outcome="completed",
        partial_text="答案",
        messages=(DeliveryMessage("markdown", "答案"),),
    )[0]
    ledger.claim_delivery(42, delivery.id)

    result = ledger.reconcile()

    assert [(item.id, item.status) for item in result.unknown_turns] == [
        (running.id, "unknown")
    ]
    assert [(item.id, item.status) for item in result.unknown_deliveries] == [
        (delivery.id, "unknown")
    ]
    assert result.recovery_notices_created == 2
    pending = ledger.pending_outbox(42)
    assert len(pending) == 3
    assert any(running.id in item.text and "不會自動重跑" in item.text for item in pending)
    assert any("中斷前保留的部分答案" in item.text for item in pending)
    assert any(delivery.id in item.text and "不會自動重送" in item.text for item in pending)
    assert ledger.reconcile().recovery_notices_created == 0

    retry = ledger.retry_turn(42, running.id)
    assert retry.priority == 1
    assert ledger.unknown_turns(42) == ()
    assert ledger.retry_delivery(42, delivery.id).status == "pending"


def test_ambiguous_recovery_notice_does_not_create_an_unbounded_notice_chain(
    tmp_path: Path,
) -> None:
    ledger = DurableDeliveryLedger(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5", "c3d4e5f6", "d4e5f6a7"),
        clock=lambda: 1_000.0,
    )
    turn = ledger.begin_direct(
        chat_id=42,
        session_key="main",
        session_id="telegram-chat-42",
        prompt="task",
    )
    answer = ledger.finish(
        turn.id,
        outcome="completed",
        partial_text="answer",
        messages=(DeliveryMessage("markdown", "answer"),),
    )[0]
    ledger.claim_delivery(42, answer.id)
    ledger.abandon_delivery(42, answer.id)
    notice = ledger.pending_outbox(42)[0]

    ledger.claim_delivery(42, notice.id)
    ledger.abandon_delivery(42, notice.id)

    assert ledger.pending_outbox(42) == ()
    assert len(ledger.unknown_outbox(42)) == 2


def test_unknown_turn_can_be_resolved_without_retry(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5"),
        clock=lambda: 1.0,
    )
    turn = ledger.begin_direct(
        chat_id=42,
        session_key="main",
        session_id="telegram-chat-42",
        prompt="side effect task",
    )
    ledger.reconcile()

    resolved = ledger.resolve_turn(42, turn.id)

    assert resolved.status == "resolved"
    assert ledger.unknown_turns(42) == ()


def test_queue_is_scoped_bounded_and_rejects_credentials(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5"),
        max_queue_items=1,
    )
    item = ledger.enqueue(chat_id=42, session_key="main", prompt="first")

    with pytest.raises(DeliveryLedgerError, match="最多"):
        ledger.enqueue(chat_id=42, session_key="main", prompt="second")
    with pytest.raises(DeliveryLedgerError, match="憑據"):
        ledger.enqueue(
            chat_id=7,
            session_key="main",
            prompt="API_KEY=super-secret-value",
        )
    with pytest.raises(DeliveryLedgerError, match="不存在"):
        ledger.drop_queued(7, item.id)
    assert ledger.clear_queued(42) == 1


def test_queue_modes_order_and_bounded_resume_context(tmp_path: Path) -> None:
    ids = IdFactory("a1b2c3d4", "b2c3d4e5", "c3d4e5f6")
    ledger = DurableDeliveryLedger(tmp_path / "state", id_factory=ids)
    normal = ledger.enqueue(chat_id=42, session_key="main", prompt="normal")
    followup = ledger.enqueue(
        chat_id=42,
        session_key="main",
        prompt="补充",
        mode="followup",
    )
    resume = ledger.enqueue_resume(
        chat_id=42,
        session_key="main",
        prompt="continue original",
        parent_turn_id="d4e5f6a7",
        resume_context="checkpoint",
    )

    # Same-chat supplements and resumptions take the associated lane ahead of
    # ordinary FIFO items when no explicit priority rank is present.
    assert [item.id for item in ledger.queued(42)] == [resume.id, followup.id, normal.id]
    assert ledger.set_queue_mode(42, normal.id, "priority").mode == "priority"
    assert ledger.queued(42)[0].id == normal.id
    assert ledger.set_queue_mode(42, followup.id, "normal").mode == "normal"
    resumed = next(item for item in ledger.queued(42) if item.id == resume.id)
    assert resumed.mode == "resume"
    assert resumed.resume_context == "checkpoint"


def test_resume_after_priority_runs_after_parent_priority_before_backlog(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path / "state")
    parent = ledger.enqueue(
        chat_id=42,
        session_key="main",
        prompt="urgent task",
        priority=True,
    )
    backlog = ledger.enqueue(chat_id=42, session_key="main", prompt="ordinary backlog")
    continuation = ledger.enqueue_resume(
        chat_id=42,
        session_key="main",
        prompt="resume urgent task",
        parent_turn_id="d4e5f6a7",
        resume_context="checkpoint",
        after_priority=parent.priority,
    )

    assert [item.id for item in ledger.queued(42)] == [parent.id, continuation.id, backlog.id]
    assert continuation.priority == parent.priority


def test_promote_always_moves_item_ahead_of_existing_priority_backlog(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path / "state")
    older_priority = ledger.enqueue(
        chat_id=42,
        session_key="main",
        prompt="older priority",
        priority=True,
    )
    ordinary = ledger.enqueue(chat_id=42, session_key="main", prompt="urgent insertion")

    promoted = ledger.promote(42, ordinary.id)

    assert promoted.priority > older_priority.priority
    assert [item.id for item in ledger.queued(42)] == [ordinary.id, older_priority.id]


def test_queue_resume_rejects_missing_parent_and_non_resume_context(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path / "state")
    with pytest.raises(DeliveryLedgerError, match="父任務"):
        ledger.enqueue(
            chat_id=42,
            session_key="main",
            prompt="bad",
            mode="resume",
            resume_context="checkpoint",
        )
    with pytest.raises(DeliveryLedgerError, match="只有 resume"):
        ledger.enqueue(
            chat_id=42,
            session_key="main",
            prompt="bad",
            mode="normal",
            resume_context="checkpoint",
        )
    with pytest.raises(DeliveryLedgerError, match="只能用於 resume"):
        ledger.enqueue(
            chat_id=42,
            session_key="main",
            prompt="bad",
            mode="normal",
            priority_rank=1,
        )


def test_old_queue_schema_is_migrated_without_losing_items(tmp_path: Path) -> None:
    import sqlite3

    root = tmp_path / "state" / "delivery"
    root.mkdir(parents=True)
    path = root / "ledger.sqlite3"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE queue_items (
            id TEXT PRIMARY KEY,
            chat_id INTEGER NOT NULL,
            session_key TEXT NOT NULL,
            prompt TEXT NOT NULL,
            created_at REAL NOT NULL,
            priority INTEGER NOT NULL,
            status TEXT NOT NULL,
            turn_id TEXT
        );
        INSERT INTO queue_items VALUES
            ('a1b2c3d4', 42, 'main', 'legacy', 1.0, 0, 'queued', NULL);
        """
    )
    connection.commit()
    connection.close()

    ledger = DurableDeliveryLedger(tmp_path / "state")
    queued = ledger.queued(42)

    assert len(queued) == 1
    assert queued[0].mode == "normal"
    assert queued[0].prompt == "legacy"


def test_approved_direct_prompt_stores_only_redacted_copy(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path / "state")

    turn = ledger.begin_direct(
        chat_id=42,
        session_key="main",
        session_id="telegram-chat-42",
        prompt="用 API_KEY=super-secret-value 执行",
        allow_sensitive_prompt=True,
    )

    assert "super-secret-value" not in turn.prompt
    assert "API_KEY=[REDACTED]" in turn.prompt


def test_delivery_rejects_reserved_or_symlinked_state_root(tmp_path: Path) -> None:
    with pytest.raises(DeliveryLedgerError, match="不安全"):
        DurableDeliveryLedger(tmp_path / ".xclaude" / "state")

    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(DeliveryLedgerError, match="不安全"):
        DurableDeliveryLedger(link)


def test_external_job_result_notification_is_idempotent(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5"),
        clock=lambda: 1_000.0,
    )
    messages = (
        DeliveryMessage("text", "🧩 背景工作完成"),
        DeliveryMessage("markdown", "# Durable result"),
    )

    first = ledger.enqueue_notification(
        chat_id=42,
        dedupe_key="job:aaaa1111:terminal",
        messages=messages,
    )
    repeated = ledger.enqueue_notification(
        chat_id=42,
        dedupe_key="job:aaaa1111:terminal",
        messages=messages,
    )

    assert [item.id for item in repeated] == [item.id for item in first]
    assert [item.text for item in ledger.pending_outbox(42)] == [
        "🧩 背景工作完成",
    ]
