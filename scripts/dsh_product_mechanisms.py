"""Actual isolated product-state probes, not model-quality or DSH TUI scores."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from xdsh.core.delivery import DeliveryMessage, DurableDeliveryLedger, ExecutionFencedError
from xdsh.core.product_control import ProductSessionControl, SkillInfo, TurnUsage
from xdsh.core.skill_evolution import SkillEvolutionError, SkillEvolutionStore, SkillProposal


def exercise(root: Path) -> dict[str, Any]:
    """Call production interfaces; new empty state, no live tasks or network."""
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    workspace = root / "workspace"
    workspace.mkdir(mode=0o700)
    checks: dict[str, bool] = {}
    control = ProductSessionControl(root / "control")
    control.record_turn(
        "state",
        user_text="Verify three stages",
        assistant_text="First stage verified",
        model="test-model",
        usage=TurnUsage(input_tokens=10),
        succeeded=True,
    )
    checkpoint = control.create_checkpoint("state", "verified stage")
    control.record_turn(
        "state",
        user_text="Next stage",
        assistant_text="Second stage verified",
        model="test-model",
        usage=TurnUsage(input_tokens=20),
        succeeded=True,
    )
    rolled_back = control.rollback("state", checkpoint.id)
    restored = ProductSessionControl(root / "control")
    checks["checkpoint_restore"] = (
        len(restored.snapshot("state").turns) == 1
        and restored.snapshot("state").usage.input_tokens == 30
    )
    checks["rollback_safety_snapshot"] = len(rolled_back.safety_checkpoint.turns) == 2
    control.record_turn(
        "state",
        user_text="Audit the unfinished third stage",
        assistant_text="Partial",
        model="test-model",
        usage=TurnUsage(),
        succeeded=False,
    )
    reloaded = ProductSessionControl(root / "control")
    prepared = reloaded.prepare_task("state", "continue", workspace=workspace)
    checks["explicit_continue_keeps_identity"] = (
        "Audit the unfinished third stage" in prepared.task
        and "not restart completed" in prepared.task
        and "First stage verified" in (prepared.resume_context or "")
    )

    skill = (
        "---\nname: matrix-audit\ndescription: matrix audit\n"
        "x-xdsh-owner: agent-approved\n---\n# Matrix audit\nVerify rows and report evidence.\n"
    )
    store = SkillEvolutionStore(root / "skills")
    candidate = store.stage(
        1,
        workspace=workspace,
        origin="controlled_probe",
        proposal=SkillProposal("matrix-audit", "Use matrix-audit for matrix audit", skill),
    )
    target = workspace / ".xdsh/skills/matrix-audit/SKILL.md"
    checks["no_apply_before_approval"] = not target.exists()
    try:
        store.approve(1, candidate.id, workspace=workspace)
        checks["requires_isolated_evaluation"] = False
    except SkillEvolutionError:
        checks["requires_isolated_evaluation"] = not target.exists()
    evaluation = store.evaluate(1, candidate.id, workspace=workspace)
    checks["isolated_evaluation"] = evaluation.passed and not target.exists()
    applied = store.approve(1, candidate.id, workspace=workspace, scope="personal")
    personal = SkillEvolutionStore(root / "skills").personal_skills(1)
    checks["approved_personal_bytes"] = len(personal) == 1 and applied.target.read_text() == skill
    info = SkillInfo(
        name="matrix-audit",
        description="matrix audit",
        content=skill,
        enabled=True,
    )
    other = reloaded.prepare_task(
        "different-session",
        "Use matrix-audit for matrix audit",
        workspace=workspace,
        personal_skills=(info,),
    )
    checks["personal_reuse_across_sessions"] = "matrix-audit" in other.selected_skills
    store.rollback(1, candidate.id, workspace=workspace)
    checks["verified_skill_rollback"] = not applied.target.exists() and not store.personal_skills(1)

    # A normal optimistic-concurrency conflict must not overwrite approved bytes.
    created = store.stage(
        2,
        workspace=workspace,
        origin="controlled_probe",
        proposal=SkillProposal("matrix-audit", "Use matrix-audit for matrix audit", skill),
    )
    store.evaluate(2, created.id, workspace=workspace)
    store.approve(2, created.id, workspace=workspace)
    amended = skill.replace("Verify rows", "Verify rows and units")
    patch = store.stage(
        2,
        workspace=workspace,
        origin="controlled_probe",
        proposal=SkillProposal("matrix-audit", "Improve matrix-audit matrix audit", amended),
    )
    store.evaluate(2, patch.id, workspace=workspace)
    newer = skill.replace("Verify rows", "Verify columns")
    target.write_text(newer)
    try:
        store.approve(2, patch.id, workspace=workspace)
        checks["before_hash_rejects_stale_apply"] = False
    except SkillEvolutionError:
        checks["before_hash_rejects_stale_apply"] = target.read_text() == newer

    ledger = DurableDeliveryLedger(root / "ledger")
    turn = ledger.begin_direct(
        chat_id=1, session_key="main", session_id="probe", prompt="Audit stages"
    )
    lease = ledger.claim_execution(turn.id, owner_id="observer-1")
    lease = ledger.bind_execution(lease, runtime_generation="probe-generation-1")
    ledger.checkpoint(
        turn.id,
        "Verified first stage",
        execution=lease,
        runtime_generation="probe-generation-1",
        sequence=10,
    )
    ledger.retire_execution(lease, partial_text="Verified first stage")
    durable = DurableDeliveryLedger(root / "ledger")
    saved = durable.execution_checkpoint(turn.id)
    checks["partial_survives_reload"] = (
        saved is not None
        and saved.partial_text == "Verified first stage"
        and saved.partial_hash == hashlib.sha256(b"Verified first stage").hexdigest()
    )
    resumed = durable.resume_execution(turn.id, expected_epoch=lease.epoch, owner_id="observer-2")
    try:
        ledger.checkpoint(
            turn.id,
            "Obsolete late output",
            execution=lease,
            runtime_generation="probe-generation-1",
            sequence=11,
        )
        checks["old_execution_cannot_overwrite"] = False
    except ExecutionFencedError:
        checks["old_execution_cannot_overwrite"] = True
    resumed = durable.bind_execution(resumed, runtime_generation="probe-generation-2")
    durable.finish(
        turn.id,
        outcome="completed",
        partial_text="Verified first and second stages",
        messages=(),
        execution=resumed,
        runtime_generation="probe-generation-2",
    )
    kwargs = dict(
        chat_id=1,
        turn_id=turn.id,
        dedupe_key="probe:completed",
        messages=(DeliveryMessage("text", "Verified result"),),
    )
    first = durable.enqueue_notification(**kwargs)  # type: ignore[arg-type]
    second = DurableDeliveryLedger(root / "ledger").enqueue_notification(**kwargs)  # type: ignore[arg-type]
    checks["outbox_deduplicates_after_reload"] = len(first) == 1 and first == second
    files = [p for p in root.rglob("*") if p.is_file()]
    report = {
        "scope": "deterministic_product_mechanisms_not_model_quality",
        "checks": checks,
        "passed": all(checks.values()),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "evidence_hashes": {
            p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in files
        },
        "native_ui_baseline": "not evaluated; no native DSH feature absence inferred",
    }
    (root / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    base = Path(__file__).resolve().parents[1] / "xdsh-mac/checks"
    if root.parent.parent != base or not root.parent.name.startswith("dsh-product-control-"):
        parser.error("probe root must be a new child of an isolated product comparison directory")
    os.umask(0o077)
    report = exercise(root)
    print(json.dumps({"passed": report["passed"], "checks": report["checks"]}))


if __name__ == "__main__":
    main()
