"""Credential-safe live acceptance for approval-gated Skill evolution."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
from pathlib import Path

from xdsh.core.skill_evolution import SkillEvolutionStore
from xdsh.ops.litellm_learning import LiteLlmLearningReviewer


async def _run(root: Path) -> dict[str, object]:
    resolved_root = root.expanduser().resolve()
    state = resolved_root / "state"
    workspace = resolved_root / "workspace"
    workspace.mkdir(mode=0o700, parents=True, exist_ok=False)
    reviewer = LiteLlmLearningReviewer(
        base_url=os.environ["XDSH_LITELLM_BASE_URL"],
        model=os.environ["XDSH_LITELLM_MODEL"],
        timeout_seconds=60.0,
    )
    proposal = await reviewer.review_skill(
        user_text=(
            "Build a reusable bounded workflow: inspect two primary-source files with "
            "structured reads, compare evidence, run one verification, then report limits."
        ),
        final_text=(
            "The workflow succeeded: two primary sources were inspected, their claims were "
            "compared, one verification passed, and remaining limitations were reported."
        ),
        tool_names=("read", "read", "search", "bash"),
        existing_skills=(),
    )
    if proposal is None:
        return {"passed": False, "reviewer_proposed": False}
    store = SkillEvolutionStore(state, id_factory=lambda: "a1b2c3d4")
    candidate = store.stage(
        42,
        workspace=workspace,
        proposal=proposal,
        origin="live_preflight",
    )
    diff = store.diff(42, candidate.id)
    evaluation = store.evaluate(42, candidate.id, workspace=workspace)
    applied = store.approve(42, candidate.id, workspace=workspace)
    target = applied.target
    applied_mode = target.stat().st_mode & 0o777
    applied_hash_matches = (
        store.snapshot(42).entries[0].applied_sha256 == candidate.proposed_sha256
    )
    rolled_back = store.rollback(42, candidate.id, workspace=workspace)
    result = {
        "passed": (
            candidate.action == "create"
            and candidate.status == "pending"
            and "SKILL.md" in diff
            and evaluation.passed
            and applied.candidate.status == "approved"
            and applied_mode == 0o600
            and applied_hash_matches
            and rolled_back.candidate.status == "rolled_back"
            and not target.exists()
        ),
        "reviewer_proposed": True,
        "action": candidate.action,
        "diff_present": "SKILL.md" in diff,
        "evaluation_passed": evaluation.passed,
        "evaluation_checks": len(evaluation.passed_checks),
        "applied_mode": oct(applied_mode),
        "applied_hash_matches": applied_hash_matches,
        "rollback_status": rolled_back.candidate.status,
        "target_absent_after_rollback": not target.exists(),
        "audit_events": len(tuple((store.root / "42" / "audit").glob("*.json"))),
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    if root.exists():
        raise SystemExit("preflight root must not already exist")
    try:
        result = asyncio.run(_run(root))
        print(json.dumps(result, sort_keys=True))
        if not result["passed"]:
            raise SystemExit(1)
    finally:
        if root.exists():
            shutil.rmtree(root)


if __name__ == "__main__":
    main()
