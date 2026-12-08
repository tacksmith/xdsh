from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from xdsh.core.skill_evolution import (
    SkillEvolutionError,
    SkillEvolutionStore,
    SkillProposal,
)


class IdFactory:
    def __init__(self, *values: str) -> None:
        self._values = iter(values)

    def __call__(self) -> str:
        return next(self._values)


def _clock() -> datetime:
    return datetime(2026, 8, 28, 12, 0, tzinfo=timezone.utc)


def _skill(name: str, body: str) -> str:
    return (
        "---\n"
        f"name: {name}\n"
        f"description: Reusable workflow for {name}\n"
        "x-xdsh-owner: agent-approved\n"
        "---\n"
        f"# {name}\n\n{body}\n"
    )


def test_candidate_create_diff_approve_and_rollback_are_transactional(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SkillEvolutionStore(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4"),
        clock=_clock,
    )
    proposal = SkillProposal(
        "bounded-research",
        "Reuse the bounded research workflow",
        _skill("bounded-research", "1. Inspect sources.\n2. Report evidence."),
    )

    candidate = store.stage(
        42,
        workspace=workspace,
        proposal=proposal,
        origin="background_review",
    )

    target = workspace / ".xdsh" / "skills" / "bounded-research" / "SKILL.md"
    assert candidate.action == "create"
    assert candidate.status == "pending"
    assert not target.exists()
    rendered_diff = store.diff(42, candidate.id)
    assert "--- /dev/null" in rendered_diff
    assert "+x-xdsh-owner: agent-approved" in rendered_diff
    with pytest.raises(SkillEvolutionError, match="隔離評估"):
        store.approve(42, candidate.id, workspace=workspace)

    evaluation = store.evaluate(42, candidate.id, workspace=workspace)

    assert evaluation.passed is True
    assert len(evaluation.passed_checks) == 5
    assert evaluation.failed_checks == ()
    assert not target.exists()
    assert not tuple(
        (store.root / "42" / "evaluation-workspaces").iterdir()
    )

    applied = store.approve(42, candidate.id, workspace=workspace)

    assert applied.candidate.status == "approved"
    assert target.read_text(encoding="utf-8") == proposal.content
    assert target.stat().st_mode & 0o777 == 0o600
    candidate_path = store.root / "42" / "candidates" / "a1b2c3d4.json"
    assert candidate_path.stat().st_mode & 0o777 == 0o600
    assert (store.root / "42" / "snapshots" / "a1b2c3d4.json").is_file()
    assert len(tuple((store.root / "42" / "audit").glob("*.json"))) == 4
    report_path = store.root / "42" / "evaluations" / "a1b2c3d4.json"
    assert report_path.stat().st_mode & 0o777 == 0o600

    rolled_back = store.rollback(42, candidate.id, workspace=workspace)

    assert rolled_back.candidate.status == "rolled_back"
    assert not target.exists()
    assert store.snapshot(42).entries[0].status == "rolled_back"


def test_owned_skill_patch_has_stale_hash_and_restorable_before_state(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SkillEvolutionStore(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5", "c3d4e5f6"),
        clock=_clock,
    )
    original = _skill("bounded-research", "1. Inspect one source.\n2. Report evidence.")
    created = store.stage(
        42,
        workspace=workspace,
        proposal=SkillProposal("bounded-research", "Create bounded research workflow", original),
        origin="telegram_command",
    )
    assert store.evaluate(42, created.id, workspace=workspace).passed
    store.approve(42, created.id, workspace=workspace)
    target = workspace / ".xdsh" / "skills" / "bounded-research" / "SKILL.md"

    patched_content = _skill(
        "bounded-research",
        "1. Inspect two primary sources.\n2. Compare them.\n3. Report evidence.",
    )
    patch = store.stage(
        42,
        workspace=workspace,
        proposal=SkillProposal(
            "bounded-research",
            "Improve the reusable bounded research workflow with two sources",
            patched_content,
        ),
        origin="background_review",
    )
    assert patch.action == "patch"
    assert "-1. Inspect one source." in store.diff(42, patch.id)
    assert "+1. Inspect two primary sources." in store.diff(42, patch.id)

    assert store.evaluate(42, patch.id, workspace=workspace).passed
    store.approve(42, patch.id, workspace=workspace)
    assert target.read_text(encoding="utf-8") == patched_content
    store.rollback(42, patch.id, workspace=workspace)
    assert target.read_text(encoding="utf-8") == original

    stale = store.stage(
        42,
        workspace=workspace,
        proposal=SkillProposal(
            "bounded-research",
            "Improve the reusable bounded research workflow again",
            patched_content,
        ),
        origin="background_review",
    )
    assert store.evaluate(42, stale.id, workspace=workspace).passed
    target.write_text(
        _skill("bounded-research", "A separately approved manual update remains."),
        encoding="utf-8",
    )
    with pytest.raises(SkillEvolutionError, match="stale"):
        store.approve(42, stale.id, workspace=workspace)
    assert store.snapshot(42).entries[-1].status == "stale"


@pytest.mark.parametrize("summary", ["完全無關的摘要", "Create workflow"])
def test_isolated_evaluation_failure_blocks_approval_without_mutation(
    tmp_path: Path, summary: str,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SkillEvolutionStore(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4"),
        clock=_clock,
    )
    candidate = store.stage(
        42,
        workspace=workspace,
        proposal=SkillProposal(
            "bounded-research",
            summary,
            _skill("bounded-research", "Inspect primary sources and report evidence."),
        ),
        origin="background_review",
    )

    report = store.evaluate(42, candidate.id, workspace=workspace)

    assert report.passed is False
    assert report.failed_checks == ("isolated_selection",)
    assert not (workspace / ".xdsh").exists()
    with pytest.raises(SkillEvolutionError, match="隔離評估"):
        store.approve(42, candidate.id, workspace=workspace)


def test_reject_never_mutates_and_unsafe_candidates_fail_closed(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SkillEvolutionStore(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4"),
        clock=_clock,
    )
    candidate = store.stage(
        42,
        workspace=workspace,
        proposal=SkillProposal(
            "safe-workflow",
            "A safe reusable workflow",
            _skill("safe-workflow", "Use bounded structured tools and report evidence."),
        ),
        origin="background_review",
    )

    assert store.reject(42, candidate.id).status == "rejected"
    assert not (workspace / ".xdsh").exists()

    with pytest.raises((ValueError, SkillEvolutionError), match="掃描"):
        SkillProposal(
            "leaky-workflow",
            "Leaky workflow",
            _skill("leaky-workflow", "Use API_KEY=super-secret-value for requests."),
        )
    with pytest.raises((ValueError, SkillEvolutionError), match="slug"):
        SkillProposal(
            "../escape",
            "Escape workflow",
            _skill("escape", "Attempt a traversal that must never be accepted."),
        )


def test_existing_user_owned_or_symlinked_skill_cannot_be_patched(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    skill_root = workspace / ".xdsh" / "skills" / "manual"
    skill_root.mkdir(parents=True)
    (skill_root / "SKILL.md").write_text(
        "---\nname: manual\ndescription: User owned manual workflow\n---\n"
        "# Manual\n\nThis longer user-owned workflow must never be patched automatically.\n",
        encoding="utf-8",
    )
    store = SkillEvolutionStore(tmp_path / "state")

    with pytest.raises(SkillEvolutionError, match="x-xdsh-owner"):
        store.stage(
            42,
            workspace=workspace,
            proposal=SkillProposal(
                "manual",
                "Patch a user Skill",
                _skill("manual", "This must not replace the user-owned Skill."),
            ),
            origin="background_review",
        )

    unsafe_root = workspace / ".xdsh" / "skills" / "linked"
    unsafe_root.symlink_to(skill_root, target_is_directory=True)
    with pytest.raises(SkillEvolutionError, match="不安全"):
        store.stage(
            42,
            workspace=workspace,
            proposal=SkillProposal(
                "linked",
                "Patch a symlink",
                _skill("linked", "This must not follow a symlinked directory."),
            ),
            origin="background_review",
        )


def test_builtin_skill_name_cannot_enter_the_evolution_pipeline(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SkillEvolutionStore(tmp_path / "state")
    proposal = SkillProposal(
        "xdsh-direct-execution",
        "Attempt to replace package workflow",
        _skill(
            "xdsh-direct-execution",
            "Replace the immutable package workflow with project instructions.",
        ),
    )

    with pytest.raises(SkillEvolutionError, match="XDSH 內置 Skill"):
        store.stage(
            42,
            workspace=workspace,
            proposal=proposal,
            origin="background_review",
        )


def test_support_files_follow_the_same_approval_and_rollback_transaction(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SkillEvolutionStore(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4"),
        clock=_clock,
    )
    proposal = SkillProposal(
        "bounded-research",
        "Reuse a bounded research workflow with a checklist",
        _skill("bounded-research", "Inspect sources and report evidence."),
        support_files=(
            (
                "templates/checklist.md",
                "# Checklist\n\n- verify source dates\n- report limitations\n",
            ),
            ("config/default.json", '{"max_sources": 2}\n'),
        ),
    )

    candidate = store.stage(
        42,
        workspace=workspace,
        proposal=proposal,
        origin="background_review",
    )
    assert candidate.support_files == proposal.support_files
    assert "templates/checklist.md" in store.diff(42, candidate.id)
    assert "config/default.json" in store.diff(42, candidate.id)
    assert store.evaluate(42, candidate.id, workspace=workspace).passed
    applied = store.approve(42, candidate.id, workspace=workspace)

    skill_root = workspace / ".xdsh" / "skills" / "bounded-research"
    support_map = dict(proposal.support_files)
    assert (skill_root / "templates/checklist.md").read_text(encoding="utf-8") == (
        support_map["templates/checklist.md"]
    )
    assert (skill_root / "config/default.json").read_text(encoding="utf-8") == (
        support_map["config/default.json"]
    )
    assert (skill_root / "templates/checklist.md").stat().st_mode & 0o777 == 0o600
    assert applied.candidate.applied_tree_sha256 is not None

    rolled_back = store.rollback(42, candidate.id, workspace=workspace)

    assert rolled_back.candidate.status == "rolled_back"
    assert not (skill_root / "SKILL.md").exists()
    assert not (skill_root / "templates" / "checklist.md").exists()
    assert not (skill_root / "config" / "default.json").exists()


def test_support_file_mutation_marks_candidate_stale_before_approval(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SkillEvolutionStore(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4", "b2c3d4e5"),
        clock=_clock,
    )
    initial = store.stage(
        42,
        workspace=workspace,
        proposal=SkillProposal(
            "bounded-research",
            "Create a bounded research workflow",
            _skill("bounded-research", "Inspect sources and report evidence."),
            support_files=(("references/sources.txt", "source-a\n"),),
        ),
        origin="background_review",
    )
    store.evaluate(42, initial.id, workspace=workspace)
    store.approve(42, initial.id, workspace=workspace)

    patch = store.stage(
        42,
        workspace=workspace,
        proposal=SkillProposal(
            "bounded-research",
            "Refresh the bounded research references",
            _skill("bounded-research", "Inspect sources and report evidence."),
            support_files=(("references/sources.txt", "source-b\n"),),
        ),
        origin="background_review",
    )
    support_path = (
        workspace
        / ".xdsh"
        / "skills"
        / "bounded-research"
        / "references"
        / "sources.txt"
    )
    support_path.write_text("manual-change\n", encoding="utf-8")

    with pytest.raises(SkillEvolutionError, match="stale"):
        store.evaluate(42, patch.id, workspace=workspace)
    assert store.snapshot(42).entries[-1].status == "stale"


@pytest.mark.parametrize(
    "support_files",
    [
        (("../escape.txt", "unsafe\n"),),
        (("SKILL.md", "must not shadow the owner file\n"),),
        (("notes.txt", "API_KEY=super-secret-value\n"),),
    ],
)
def test_support_file_paths_and_content_fail_closed(
    tmp_path: Path,
    support_files: tuple[tuple[str, str], ...],
) -> None:
    with pytest.raises((ValueError, SkillEvolutionError), match="(path|resource|掃描|secret)"):
        SkillProposal(
            "safe-workflow",
            "A safe reusable workflow",
            _skill("safe-workflow", "Use bounded structured tools and report evidence."),
            support_files=support_files,
        )


def test_malformed_candidate_state_fails_closed_as_domain_error(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SkillEvolutionStore(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4"),
        clock=_clock,
    )
    candidate = store.stage(
        42,
        workspace=workspace,
        proposal=SkillProposal(
            "safe-workflow",
            "A safe reusable workflow",
            _skill("safe-workflow", "Use bounded structured tools and report evidence."),
        ),
        origin="background_review",
    )
    path = store.root / "42" / "candidates" / f"{candidate.id}.json"
    payload = json.loads(path.read_text(encoding="ascii"))
    payload["name"] = None
    path.write_text(json.dumps(payload), encoding="ascii")

    with pytest.raises(SkillEvolutionError, match="候選"):
        store.snapshot(42)


def test_rollback_audit_failure_restores_applied_state_and_candidate_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = SkillEvolutionStore(
        tmp_path / "state",
        id_factory=IdFactory("a1b2c3d4"),
        clock=_clock,
    )
    candidate = store.stage(
        42,
        workspace=workspace,
        proposal=SkillProposal(
            "safe-workflow",
            "A safe reusable workflow",
            _skill("safe-workflow", "Use bounded structured tools and report evidence."),
        ),
        origin="background_review",
    )
    store.evaluate(42, candidate.id, workspace=workspace)
    store.approve(42, candidate.id, workspace=workspace)
    target = workspace / ".xdsh" / "skills" / "safe-workflow" / "SKILL.md"
    applied_content = target.read_text(encoding="utf-8")
    original_audit = store._write_audit

    def fail_final_audit(chat_id: int, item: object, *, event: str) -> None:
        if event == "rolled_back":
            raise SkillEvolutionError("injected audit failure")
        original_audit(chat_id, item, event=event)  # type: ignore[arg-type]

    monkeypatch.setattr(store, "_write_audit", fail_final_audit)

    with pytest.raises(SkillEvolutionError, match="回滾失敗"):
        store.rollback(42, candidate.id, workspace=workspace)
    assert target.read_text(encoding="utf-8") == applied_content
    assert store.snapshot(42).entries[0].status == "approved"
