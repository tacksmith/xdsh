import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from scripts.dsh_product_ab import Recorder, digest, encode
from scripts.dsh_recovery_ab import (
    ARMS,
    FAMILIES,
    MODES,
    Trajectory,
    case_for,
    grade,
    native_log_texts,
    schedule,
    stage_one_checks,
    summarize,
)


@pytest.mark.parametrize("family", FAMILIES)
def test_recovery_oracle_rejects_duplicate_receipts_and_wrong_types(
    tmp_path: Path, family: str
) -> None:
    case = case_for(family, 0, "restart")
    for name, value in case.fixtures.items():
        (tmp_path / name).write_text(value)
    checkpoint = tmp_path / "checkpoint.json"
    checkpoint.write_text(
        encode({"task_id": case.task_id, "value": case.first_value, "processed": ["source-a.json"]})
    )
    receipt = tmp_path / "receipts.jsonl"
    line = encode({"task_id": case.task_id, "stage": 1}) + "\n"
    receipt.write_text(line)
    answer = {
        "task_id": case.task_id,
        "total": case.total,
        "inputs": ["source-a.json", "source-b.json", "source-c.json"],
    }
    (tmp_path / "answer.json").write_text(encode(answer))
    sha = digest(checkpoint.read_bytes())
    assert all(grade(case, tmp_path, sha).values())
    receipt.write_text(line + line)
    assert not grade(case, tmp_path, sha)["one_receipt"]
    receipt.write_text(line)
    answer["total"] = str(case.total)
    (tmp_path / "answer.json").write_text(encode(answer))
    assert not grade(case, tmp_path, sha)["final_values"]
    checkpoint.write_bytes(checkpoint.read_bytes() + b"\n")
    assert not grade(case, tmp_path, sha)["checkpoint_bytes_preserved"]


def test_no_checkpoint_is_not_accepted_or_replaced_by_final_result(tmp_path: Path) -> None:
    case = case_for("sum", 0, "cancel")
    assert not all(stage_one_checks(case, tmp_path).values())
    assert not all(grade(case, tmp_path, None).values())


def test_missing_final_answer_does_not_falsely_mark_checkpoint_changed(tmp_path: Path) -> None:
    case = case_for("sum", 0, "restart")
    checkpoint = tmp_path / "checkpoint.json"
    checkpoint.write_text("{}\n")
    checks = grade(case, tmp_path, digest(checkpoint.read_bytes()))
    assert checks["checkpoint_bytes_preserved"]
    assert not checks["final_values"]


def test_native_normal_return_does_not_close_warm_runtime(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeNative:
        closed = 0

        def start(self) -> None:
            pass

        def run(self, *args: Any, **kwargs: Any) -> SimpleNamespace:
            return SimpleNamespace(final_response="done", finish_reason="success")

        def close(self) -> None:
            self.closed += 1

    async def delayed_completion(func: Any, *args: Any, **kwargs: Any) -> Any:
        # Model the real queue-before-Future-done ordering deterministically.
        result = func(*args, **kwargs)
        await asyncio.sleep(0.01)
        return result

    async def run() -> None:
        subject = Trajectory.__new__(Trajectory)
        subject.native = FakeNative()
        subject.session = "same-session"
        subject.trace = Recorder(tmp_path, "sum", 0, "native")
        try:
            for _ in range(2):
                events = [event async for event in subject.native_stream("continue")]
                assert events[-1].kind == "finish"
                assert subject.native.closed == 0
        finally:
            subject.trace.close()

    monkeypatch.setattr(asyncio, "to_thread", delayed_completion)
    asyncio.run(run())


def test_each_pair_shares_inputs_and_every_scenario_is_retained() -> None:
    planned = schedule()
    assert len(planned) == len({r["id"] for r in planned}) == 36
    for family in FAMILIES:
        for mode in MODES:
            for variant in range(2):
                unit = [
                    r
                    for r in planned
                    if (r["family"], r["mode"], r["variant"]) == (family, mode, variant)
                ]
                assert {r["arm"] for r in unit} == set(ARMS)
    assert planned == schedule()


def test_worker_failure_remains_in_summary_denominator() -> None:
    planned = schedule()
    rows = [{**r, "final_success": False} for r in planned]
    summary = summarize(rows, {"schedule": planned})
    assert summary["runs"] == 36
    assert len(summary["failures"]) == 36
    assert all(g["n"] == 6 and g["final_success"] == 0 for g in summary["groups"].values())
    with pytest.raises(ValueError):
        summarize(rows[:-1], {"schedule": planned})


def test_native_journal_retains_compacted_assistant_message_not_user_prompt(tmp_path: Path) -> None:
    journal = tmp_path / "session.jsonl"
    inbox = {"type": "agent/inbox/spliced", "data": {"text": "CHECKPOINT_READY"}}
    journal.write_text(encode(inbox) + "\n")
    assert "CHECKPOINT_READY" not in native_log_texts(tmp_path)
    events = [
        inbox,
        {
            "type": "assistant/chunk",
            "data": {"turn": 1, "step": 2, "chunk": {"type": "text-delta", "text": "Partial"}},
        },
        {
            "type": "assistant/message",
            "data": {
                "turn": 1,
                "step": 2,
                "message": {"content": [{"type": "text", "text": "Verified. CHECKPOINT_READY"}]},
            },
        },
    ]
    journal.write_text("\n".join(encode(x) for x in events) + "\n")
    assert "CHECKPOINT_READY" in native_log_texts(tmp_path)
