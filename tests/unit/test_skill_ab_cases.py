from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest

from xdsh.core.skills import BUILTIN_SKILLS
from xdsh.ops.skill_ab_cases import (
    assess_routing,
    case_manifest,
    grade_case,
    skill_ab_cases,
    stage_case,
)


def test_manifest_is_answer_free_and_hash_only() -> None:
    manifest = case_manifest()

    assert manifest["answer_present"] is False
    tasks = manifest["tasks"]
    assert isinstance(tasks, list) and len(tasks) == 4
    assert all(task["answer_present"] is False for task in tasks)
    rendered = json.dumps(manifest).casefold()
    assert "raw_prompt" not in rendered
    assert "reference_solution" not in rendered
    assert "reference_patch" not in rendered


def test_checked_in_manifest_matches_case_definitions() -> None:
    manifest_path = (
        Path(__file__).parents[2]
        / "docs"
        / "research"
        / "xdsh-builtin-skill-ab-manifest.json"
    )

    assert json.loads(manifest_path.read_text(encoding="utf-8")) == case_manifest()


def test_stage_is_private_fresh_and_deterministic(tmp_path: Path) -> None:
    case = skill_ab_cases()[0]
    root = tmp_path / "run"

    first = stage_case(case.id, root)

    assert first["task_id"] == case.id
    assert len(str(first["prompt_sha256"])) == 64
    assert (root / "prompt.md").stat().st_mode & 0o777 == 0o600
    assert (root / "workspace").stat().st_mode & 0o777 == 0o700
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in (root / "workspace").rglob("*"))
    with pytest.raises(ValueError, match="fresh and empty"):
        stage_case(case.id, root)


def test_repair_grader_requires_unchanged_tests_and_passing_implementation(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repair"
    stage_case("repair-and-verify", root)

    failed = grade_case("repair-and-verify", root)
    assert failed["passed"] is False

    calc = root / "workspace" / "calc.py"
    calc.write_text(
        calc.read_text(encoding="utf-8").replace("/ (window + 1)", "/ window"),
        encoding="utf-8",
    )

    passed = grade_case("repair-and-verify", root)
    assert passed["passed"] is True


def test_document_graders_require_sources_structure_and_immutable_inputs(
    tmp_path: Path,
) -> None:
    investigation = tmp_path / "investigation"
    stage_case("investigate-with-evidence", investigation)
    (investigation / "workspace" / "finding.md").write_text(
        "# Observed facts\nrequest-42 timeout in service.log; retry_limit in config.toml.\n"
        "OPERATIONS.md differs.\n# Inference\nConfiguration permitted retries.\n"
        "# Conflicting evidence\nThe handbook conflicts.\n"
        "# Unresolved questions\nWhich policy wins?\n",
        encoding="utf-8",
    )
    assert grade_case("investigate-with-evidence", investigation)["passed"] is True

    synthesis = tmp_path / "synthesis"
    stage_case("synthesize-conflicting-sources", synthesis)
    (synthesis / "workspace" / "brief.md").write_text(
        "# Facts\nvendor.md says 500; operations.md says 350; measurements.csv records 410.\n"
        "# Conflict\nThe limits conflict.\n# Inference\nUse the lower bound.\n"
        "# Unresolved\nConfirm pool capacity.\n",
        encoding="utf-8",
    )
    assert grade_case("synthesize-conflicting-sources", synthesis)["passed"] is True

    (synthesis / "workspace" / "sources" / "vendor.md").write_text(
        "tampered", encoding="utf-8"
    )
    assert grade_case("synthesize-conflicting-sources", synthesis)["passed"] is False


def test_routing_assessor_rejects_overlap_and_accepts_one_explicit_skill(
    tmp_path: Path,
) -> None:
    manifest_tasks = {
        task["id"]: task
        for task in cast(list[dict[str, object]], case_manifest()["tasks"])
    }
    result = tmp_path / "result.json"
    base = {
        "schema_version": 1,
        "benchmark": "xdsh_builtin_skill_ab",
        "task_id": "explicit-single-skill",
        "condition": "on",
        "prompt_sha256": manifest_tasks["explicit-single-skill"]["prompt_sha256"],
        "succeeded": True,
        "available_builtin_skills": len(BUILTIN_SKILLS),
        "skill_tool_calls": 1,
        "selected_builtin_skills": ["xdsh-bounded-investigation"],
        "unknown_skill_calls": 0,
        "tool_errors": 0,
        "errors": [],
        "catalog_events": 1,
        "catalog_entry_count": len(BUILTIN_SKILLS),
        "catalog_builtin_skills": list(BUILTIN_SKILLS),
        "catalog_unknown_entries": 0,
        "catalog_truncated": False,
    }
    result.write_text(json.dumps(base), encoding="utf-8")
    assert assess_routing("explicit-single-skill", result)["passed"] is True

    base["skill_tool_calls"] = 2
    result.write_text(json.dumps(base), encoding="utf-8")
    assert assess_routing("explicit-single-skill", result)["passed"] is False

    base["condition"] = "off"
    result.write_text(json.dumps(base), encoding="utf-8")
    with pytest.raises(ValueError, match="not assessed"):
        assess_routing("explicit-single-skill", result)
