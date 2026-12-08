import asyncio
import json
import sys
from pathlib import Path

import pytest

from xdsh.core.delivery import (
    DeliveryLedgerError,
    DeliveryMessage,
    DurableDeliveryLedger,
)


def test_old_execution_cannot_overwrite_a_resumed_turn(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path / "state")
    turn = ledger.begin_direct(chat_id=42, session_key="main", session_id="test", prompt="task")
    first = ledger.claim_execution(turn.id, owner_id="host-a")
    first = ledger.bind_execution(first, runtime_generation="runtime-a")
    ledger.checkpoint(
        turn.id,
        "saved progress",
        execution=first,
        runtime_generation="runtime-a",
        sequence=7,
        phase="tool_arguments",
    )
    ledger.retire_execution(first, partial_text="saved progress")
    second = ledger.resume_execution(turn.id, expected_epoch=first.epoch, owner_id="host-b")
    second = ledger.bind_execution(second, runtime_generation="runtime-b")

    with pytest.raises(DeliveryLedgerError, match="execution"):
        ledger.checkpoint(
            turn.id,
            "stale overwrite",
            execution=first,
            runtime_generation="runtime-a",
            sequence=1000,
        )
    with pytest.raises(DeliveryLedgerError, match="execution"):
        ledger.finish(
            turn.id,
            outcome="completed",
            partial_text="stale finish",
            messages=(DeliveryMessage("text", "stale"),),
            execution=first,
        )
    with pytest.raises(DeliveryLedgerError, match="execution"):
        ledger.checkpoint(turn.id, "unfenced overwrite")

    saved = ledger.execution_checkpoint(turn.id)
    assert saved is not None and saved.partial_text == "saved progress"
    assert saved.producer_epoch == first.epoch
    ledger.checkpoint(
        turn.id,
        "new progress",
        execution=second,
        runtime_generation="runtime-b",
        sequence=1,
        phase="generating",
    )
    saved = ledger.execution_checkpoint(turn.id)
    assert saved is not None
    assert saved.lease == second and saved.producer_epoch == second.epoch
    assert saved.partial_text == "new progress"
    assert saved.runtime_generation == "runtime-b" and saved.sequence == 1


def test_runtime_binding_and_stopping_intent_gate_writes(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path / "state")
    turn = ledger.begin_direct(chat_id=42, session_key="main", session_id="test", prompt="task")
    lease = ledger.claim_execution(turn.id, owner_id="host")
    lease = ledger.bind_execution(lease, runtime_generation="runtime-a")
    ledger.checkpoint(turn.id, "first", execution=lease, runtime_generation="runtime-a", sequence=7)
    with pytest.raises(DeliveryLedgerError, match="execution"):
        ledger.checkpoint(
            turn.id,
            "wrong source",
            execution=lease,
            runtime_generation="runtime-other",
            sequence=1000,
        )
    with pytest.raises(DeliveryLedgerError, match="execution"):
        ledger.checkpoint(
            turn.id, "reordered", execution=lease, runtime_generation="runtime-a", sequence=6
        )
    ledger.checkpoint(
        turn.id,
        "stop snapshot",
        execution=lease,
        runtime_generation="runtime-a",
        sequence=8,
        phase="stopping",
    )
    with pytest.raises(DeliveryLedgerError, match="execution"):
        ledger.checkpoint(
            turn.id, "late progress", execution=lease, runtime_generation="runtime-a", sequence=9
        )
    ledger.finish(
        turn.id, outcome="cancelled", partial_text="stop snapshot", messages=(), execution=lease
    )
    saved = ledger.execution_checkpoint(turn.id)
    assert saved is not None and saved.state == "retired"
    assert saved.phase == "stopping" and saved.partial_text == "stop snapshot"


def test_reconciliation_retires_leases_and_preserves_provenance(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path / "state")
    turn = ledger.begin_direct(chat_id=42, session_key="main", session_id="test", prompt="task")
    lease = ledger.claim_execution(turn.id, owner_id="host")
    lease = ledger.bind_execution(lease, runtime_generation="runtime")
    ledger.checkpoint(
        turn.id,
        "persisted",
        execution=lease,
        runtime_generation="runtime",
        sequence=4,
        phase="tool_running",
    )
    reloaded = DurableDeliveryLedger(tmp_path / "state")
    reloaded.reconcile()
    with pytest.raises(DeliveryLedgerError, match="execution"):
        ledger.checkpoint(
            turn.id, "old writer", execution=lease, runtime_generation="runtime", sequence=5
        )
    saved = reloaded.execution_checkpoint(turn.id)
    assert saved is not None and saved.state == "retired"
    assert saved.partial_text == "persisted" and saved.runtime_generation == "runtime"
    assert saved.sequence == 4 and saved.producer_epoch == lease.epoch
    with pytest.raises(DeliveryLedgerError, match="execution"):
        reloaded.resume_execution(turn.id, expected_epoch=lease.epoch + 1, owner_id="new")


def test_binding_a_new_runtime_revokes_the_old_token(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path)
    turn = ledger.begin_direct(chat_id=42, session_key="main", session_id="test", prompt="task")
    first = ledger.bind_execution(
        ledger.claim_execution(turn.id, owner_id="host"), runtime_generation="runtime-a"
    )
    ledger.checkpoint(
        turn.id, "from A", execution=first, runtime_generation="runtime-a", sequence=8
    )
    second = ledger.bind_execution(first, runtime_generation="runtime-b")
    assert second.epoch == first.epoch + 1
    with pytest.raises(DeliveryLedgerError, match="execution"):
        ledger.checkpoint(
            turn.id, "stale", execution=first, runtime_generation="runtime-a", sequence=1000
        )
    saved = ledger.execution_checkpoint(turn.id)
    assert saved is not None and saved.producer_epoch == first.epoch
    ledger.checkpoint(
        turn.id, "from B", execution=second, runtime_generation="runtime-b", sequence=1
    )
    assert ledger.execution_checkpoint(turn.id).partial_text == "from B"  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_a_living_old_process_is_fenced_after_handover(tmp_path: Path) -> None:
    ledger = DurableDeliveryLedger(tmp_path)
    turn = ledger.begin_direct(chat_id=42, session_key="main", session_id="test", prompt="task")
    first = ledger.bind_execution(
        ledger.claim_execution(turn.id, owner_id="old-host"), runtime_generation="runtime-a"
    )
    ledger.checkpoint(turn.id, "saved", execution=first, runtime_generation="runtime-a", sequence=7)
    child_code = """
import json, sys
from pathlib import Path
from xdsh.core.delivery import DurableDeliveryLedger, ExecutionLease, ExecutionFencedError
args = json.loads(sys.stdin.readline())
ledger = DurableDeliveryLedger(Path(args["root"]))
lease = ExecutionLease(args["turn"], args["owner"], args["epoch"])
assert ledger.execution_checkpoint(lease.turn_id).lease == lease
print("ready", flush=True)
assert sys.stdin.readline().strip() == "continue"
blocked = []
for operation in ("checkpoint", "finish"):
    try:
        if operation == "checkpoint":
            ledger.checkpoint(lease.turn_id, "stale", execution=lease,
                              runtime_generation="runtime-a", sequence=1000)
        else:
            ledger.finish(lease.turn_id, outcome="completed", partial_text="stale",
                          messages=(), execution=lease)
    except ExecutionFencedError:
        blocked.append(operation)
print(json.dumps(blocked), flush=True)
"""
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-c",
        child_code,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        assert child.stdin is not None and child.stdout is not None
        child.stdin.write(
            (
                json.dumps(
                    {
                        "root": str(tmp_path),
                        "turn": first.turn_id,
                        "owner": first.owner_id,
                        "epoch": first.epoch,
                    }
                )
                + "\n"
            ).encode()
        )
        await child.stdin.drain()
        assert await asyncio.wait_for(child.stdout.readline(), timeout=10) == b"ready\n"
        ledger.retire_execution(first, partial_text="saved")
        second = ledger.resume_execution(turn.id, expected_epoch=first.epoch, owner_id="new-host")
        second = ledger.bind_execution(second, runtime_generation="runtime-b")
        ledger.checkpoint(
            turn.id, "new saved", execution=second, runtime_generation="runtime-b", sequence=1
        )
        output, error = await asyncio.wait_for(child.communicate(b"continue\n"), timeout=10)
        assert child.returncode == 0, error.decode()
        assert json.loads(output) == ["checkpoint", "finish"]
        snapshot = ledger.execution_checkpoint(turn.id)
        assert snapshot is not None and snapshot.partial_text == "new saved"
    finally:
        if child.returncode is None:
            child.kill()
            await asyncio.wait_for(child.wait(), timeout=5)


def test_failing_terminal_commit_keeps_checkpoint_and_owner_unchanged(tmp_path: Path) -> None:
    # Exhaust IDs midway through outbox construction, after terminal update.
    ids = iter(("abcdef01", "abcdef02"))
    ledger = DurableDeliveryLedger(tmp_path, id_factory=lambda: next(ids))
    turn = ledger.begin_direct(chat_id=42, session_key="main", session_id="test", prompt="task")
    lease = ledger.claim_execution(turn.id, owner_id="host")
    ledger.checkpoint(turn.id, "saved", execution=lease)
    with pytest.raises(DeliveryLedgerError):
        ledger.finish(
            turn.id,
            outcome="completed",
            partial_text="changed",
            messages=(DeliveryMessage("text", "1"), DeliveryMessage("text", "2")),
            execution=lease,
        )
    saved = ledger.execution_checkpoint(turn.id)
    assert saved is not None and saved.state == "running" and saved.partial_text == "saved"
    assert ledger.pending_outbox(42) == ()
