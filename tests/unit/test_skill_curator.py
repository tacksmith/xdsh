from __future__ import annotations

from pathlib import Path

import pytest

from xdsh.core.metrics import SkillOutcomeSummary
from xdsh.core.skill_curator import (
    SkillArchiveStore,
    SkillCurationError,
    SkillCurationSuggestion,
    SkillCurator,
)


def _owned_skill(root: Path, name: str = "legacy") -> Path:
    target = root / ".xdsh" / "skills" / name
    target.mkdir(parents=True)
    (target / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\n"
        "description: A project workflow\n"
        "x-xdsh-owner: agent-approved\n"
        "---\n"
        "# Workflow\n\nUse the bounded workflow.\n",
        encoding="utf-8",
    )
    return target


def test_curator_suggestions_are_bounded_and_non_mutating() -> None:
    now = 100 * 86_400
    curator = SkillCurator(minimum_runs=3)
    outcomes = (
        SkillOutcomeSummary(
            skill="old-workflow",
            runs=2,
            succeeded=2,
            success_rate=1.0,
            last_used_at=now - 31 * 86_400,
        ),
        SkillOutcomeSummary(
            skill="flaky-workflow",
            runs=4,
            succeeded=1,
            success_rate=0.25,
            last_used_at=now - 1_000,
        ),
        SkillOutcomeSummary(
            skill="xdsh-direct-execution",
            runs=20,
            succeeded=0,
            success_rate=0.0,
            last_used_at=now - 90 * 86_400,
        ),
    )

    suggestions = curator.suggest(
        ("flaky-workflow", "old-workflow", "xdsh-direct-execution"),
        outcomes,
        now=now,
    )

    assert tuple((item.name, item.action) for item in suggestions) == (
        ("flaky-workflow", "review"),
        ("old-workflow", "archive"),
    )
    assert all("API_KEY" not in item.reason for item in suggestions)


def test_archive_requires_approval_and_supports_verified_rollback(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = _owned_skill(workspace)
    (target / "guide.md").write_text("A bounded support note.\n", encoding="utf-8")
    ids = iter(("a1b2c3d4",))
    store = SkillArchiveStore(tmp_path / "state", id_factory=lambda: next(ids))

    candidate = store.stage(
        42,
        workspace=workspace,
        name="legacy",
        reason="No longer used in the current workflow",
    )

    assert candidate.status == "pending"
    assert target.exists()
    assert "No file is changed" in store.diff(42, candidate.id)
    approved = store.approve(42, candidate.id, workspace=workspace)
    archive = workspace / ".xdsh" / "skills-archive" / "legacy-a1b2c3d4"
    assert approved.candidate.status == "approved"
    assert not target.exists()
    assert (archive / "guide.md").read_text(encoding="utf-8") == "A bounded support note.\n"

    restored = store.rollback(42, candidate.id, workspace=workspace)
    assert restored.candidate.status == "rolled_back"
    assert target.exists()
    assert not archive.exists()


def test_archive_marks_stale_and_reject_never_mutates(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = _owned_skill(workspace)
    ids = iter(("a1b2c3d4", "b2c3d4e5"))
    store = SkillArchiveStore(tmp_path / "state", id_factory=lambda: next(ids))

    stale = store.stage(42, workspace=workspace, name="legacy")
    (target / "SKILL.md").write_text(
        (target / "SKILL.md").read_text(encoding="utf-8") + "changed\n",
        encoding="utf-8",
    )
    with pytest.raises(SkillCurationError, match="stale"):
        store.approve(42, stale.id, workspace=workspace)
    assert store.snapshot(42).entries[0].status == "stale"
    assert target.exists()

    rejected = store.stage(42, workspace=workspace, name="legacy")
    assert store.reject(42, rejected.id).status == "rejected"
    assert target.exists()


def test_archive_rejects_builtins_and_symlinked_trees(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _owned_skill(workspace)
    store = SkillArchiveStore(tmp_path / "state")

    with pytest.raises(SkillCurationError, match="內置"):
        store.stage(42, workspace=workspace, name="xdsh-direct-execution")

    linked = workspace / ".xdsh" / "skills" / "linked"
    linked.symlink_to(workspace / ".xdsh" / "skills" / "legacy", target_is_directory=True)
    with pytest.raises(SkillCurationError, match="unsafe|missing"):
        store.stage(42, workspace=workspace, name="linked")


def test_archive_audit_failure_restores_active_tree_and_pending_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    target = _owned_skill(workspace)
    ids = iter(("a1b2c3d4",))
    store = SkillArchiveStore(tmp_path / "state", id_factory=lambda: next(ids))
    candidate = store.stage(42, workspace=workspace, name="legacy")
    original_audit = store._write_audit

    def fail_final_audit(chat_id: int, item: object, *, event: str) -> None:
        if event == "archived":
            raise SkillCurationError("injected audit failure")
        original_audit(chat_id, item, event=event)  # type: ignore[arg-type]

    monkeypatch.setattr(store, "_write_audit", fail_final_audit)

    with pytest.raises(SkillCurationError, match="歸檔失敗"):
        store.approve(42, candidate.id, workspace=workspace)
    assert target.exists()
    assert store.snapshot(42).entries[0].status == "pending"


@pytest.mark.parametrize(
    "payload",
    (
        '{"version":1,"version":1}',
        '{"version":NaN}',
    ),
)
def test_malformed_archive_state_fails_closed_as_domain_error(
    tmp_path: Path,
    payload: str,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _owned_skill(workspace)
    store = SkillArchiveStore(tmp_path / "state", id_factory=lambda: "a1b2c3d4")
    candidate = store.stage(42, workspace=workspace, name="legacy")
    state_path = store.root / "42" / "candidates" / f"{candidate.id}.json"
    state_path.write_text(payload, encoding="ascii")

    with pytest.raises(SkillCurationError):
        store.snapshot(42)


def test_curation_rejects_huge_integer_metrics_without_overflow() -> None:
    with pytest.raises(ValueError, match="success rate"):
        SkillCurationSuggestion(
            name="legacy",
            action="review",
            reason="Needs a human review",
            runs=1,
            succeeded=0,
            success_rate=10**1_000,
            last_used_at=0.0,
        )
