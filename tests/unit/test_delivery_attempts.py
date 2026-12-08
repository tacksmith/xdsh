from pathlib import Path

import httpx
import pytest

from xdsh.core.delivery import DeliveryLedgerError, DeliveryMessage, DurableDeliveryLedger
from xdsh.telegram.api import TelegramApiError, TelegramBotApi


def test_stale_receipt_cannot_settle_a_new_attempt(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path)
    turn = ledger.begin_direct(chat_id=42, session_key="main", session_id="test", prompt="task")
    item = ledger.finish(
        turn.id,
        outcome="completed",
        partial_text="answer",
        messages=(DeliveryMessage("text", "answer"),),
    )[0]
    first = ledger.claim_delivery_attempt(42, item.id)
    ledger.abandon_delivery(42, item.id, attempt=first)
    ledger.retry_delivery(42, item.id)
    second = ledger.claim_delivery_attempt(42, item.id)
    assert second.epoch == first.epoch + 1
    with pytest.raises(DeliveryLedgerError, match="attempt"):
        ledger.mark_delivered(42, item.id, telegram_message_id=10, attempt=first)
    with pytest.raises(DeliveryLedgerError, match="attempt"):
        ledger.defer_unsent_delivery(42, item.id, attempt=first)
    with pytest.raises(DeliveryLedgerError, match="attempt"):
        ledger.abandon_delivery(42, item.id, attempt=first)
    with pytest.raises(DeliveryLedgerError, match="attempt"):
        ledger.mark_delivered(42, item.id, telegram_message_id=10)
    assert (
        ledger.mark_delivered(42, item.id, telegram_message_id=11, attempt=second).status
        == "delivered"
    )


@pytest.mark.asyncio
async def test_target_commit_without_receipt_is_not_automatically_replayed(tmp_path: Path) -> None:
    target_commits: list[str] = []

    def target(request: httpx.Request) -> httpx.Response:
        # This list is the independent target-side effect, not a ledger count.
        target_commits.append(request.url.path)
        if len(target_commits) == 1:
            raise httpx.ReadTimeout("ack lost after target commit", request=request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 11}})

    ledger = DurableDeliveryLedger(tmp_path)
    turn = ledger.begin_direct(chat_id=42, session_key="main", session_id="test", prompt="task")
    item = ledger.finish(
        turn.id,
        outcome="completed",
        partial_text="answer",
        messages=(DeliveryMessage("text", "answer"),),
    )[0]
    first = ledger.claim_delivery_attempt(42, item.id)
    api = TelegramBotApi("synthetic-only")
    api._http_client = httpx.AsyncClient(transport=httpx.MockTransport(target))
    try:
        with pytest.raises(TelegramApiError):
            await api.send_message(42, item.text)
        # Crash before acknowledging the attempt: a new host reads the same DB.
        recovered = DurableDeliveryLedger(tmp_path)
        result = recovered.reconcile()
        assert result.unknown_deliveries[0].id == item.id
        assert all(pending.id != item.id for pending in recovered.pending_outbox(42))
        assert len(target_commits) == 1
        recovered.retry_delivery(42, item.id)  # Explicit authorization, duplication is possible.
        second = recovered.claim_delivery_attempt(42, item.id)
        receipt = await api.send_message(42, item.text)
        recovered.mark_delivered(42, item.id, telegram_message_id=receipt, attempt=second)
        assert second.epoch == first.epoch + 1
        assert len(target_commits) == 2  # Honest counterexample to exactly-once.
    finally:
        await api.aclose()
