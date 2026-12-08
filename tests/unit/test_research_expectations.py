"""Public acceptance regressions: a scientific difference is not a broken artifact."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest

from xdsh.core.artifact_acceptance import PREFIX, ArtifactAcceptance, capture_acceptance
from xdsh.core.events import FinishEvent, RunnerEventT, ToolResultEvent
from xdsh.core.product_control import ProductSessionControl
from xdsh.core.research_feasibility import unknown_feasibility
from xdsh.core.run_guard import GuardedRunner
from xdsh.ops.verify import main


def test_exploratory_threshold_does_not_fail_a_valid_measurement(tmp_path: Path) -> None:
    (tmp_path / "plan.json").write_text('{"parameters":{"center":false}}')
    (tmp_path / "result.json").write_text(
        '{"parameters":{"center":false},"marker_rank":11}',
    )
    spec = {"unchanged": ["plan.json"], "json": [{
        "path": "result.json", "source_json": {"/parameters": {
            "path": "plan.json", "pointer": "/parameters"}},
        "numbers": {"/marker_rank": {}},
        "expectations": {"/marker_rank": {
            "kind": "exploratory", "bounds": {"maximum": 5},
        }},
    }]}
    (tmp_path / "checks.json").write_text(json.dumps(spec))
    pending = capture_acceptance(PREFIX + json.dumps({
        "unchanged": [], "json": [], "deferred": {
            "path": "checks.json", "profile": "research",
        },
    }), tmp_path)
    assert pending is not None
    assert pending.verify() == ()
    result = pending.capture_deferred().evaluate()
    assert len(result.expectations) == 1
    comparison = result.expectations[0]
    assert comparison.kind == "exploratory"
    assert comparison.matched is False and comparison.blocking is False


@pytest.mark.parametrize("source", [
    {},
    {"kind": "literature", "bounds": {"maximum": 5}},
    {"kind": "literature", "bounds": {"maximum": 10},
     "citation": "doi:synthetic-test", "locator": "Table 1"},
    {"kind": "exploratory", "bounds": {"maximum": 5},
     "citation": "doi:synthetic-test", "locator": "Table 1"},
])
def test_literature_reference_must_locate_the_same_declared_expectation(
    tmp_path: Path, source: object,
) -> None:
    (tmp_path / "plan.json").write_text(json.dumps({"parameters": {}, "target": source}))
    spec = {"unchanged": ["plan.json"], "json": [{
        "path": "result.json", "source_json": {"/parameters": {
            "path": "plan.json", "pointer": "/parameters"}},
        "expectations": {"/marker_rank": {
            "kind": "literature", "bounds": {"maximum": 5},
            "reference": {"path": "plan.json", "pointer": "/target"},
        }},
    }]}
    (tmp_path / "checks.json").write_text(json.dumps(spec))
    pending = capture_acceptance(PREFIX + json.dumps({
        "unchanged": [], "json": [], "deferred": {
            "path": "checks.json", "profile": "research",
        },
    }), tmp_path)
    assert pending is not None
    with pytest.raises(ValueError, match="expectation_reference_invalid"):
        pending.capture_deferred()


def test_sourced_preflight_reports_subset_and_memory_risk_without_stopping_work(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "plan.json").write_text('{"parameters":{}}')
    spec = {"research_revision": 2, "unchanged": ["plan.json"], "json": [{
        "path": "result.json", "source_json": {"/parameters": {
            "path": "plan.json", "pointer": "/parameters"}}, "numbers": {"/value": {}},
    }], "feasibility": {
        "scope": "subset", "unit": "samples", "requested_units": 1000, "planned_units": 100,
        "estimated_peak_bytes": 8000, "available_bytes": 4000,
        "strategy": "in_memory", "estimate_basis": "Synthetic size calculation, not a live run",
    }}
    (tmp_path / "checks.json").write_text(json.dumps(spec))
    assert main(["--workspace", str(tmp_path), "--contract", "checks.json",
                 "--profile", "research", "--preflight"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["checks_passed"] is None
    assert report["feasibility"]["notices"] == ["partial_scope", "memory_risk"]
    assert report["feasibility"]["assurance"] == "declared_estimates_not_live_measurement"
    assert not (tmp_path / "result.json").exists()


@pytest.mark.parametrize("rule", [
    {"numbers": {"/rank": {"maximum": 5}}},
    {"equals": {"/rank": 5}},
])
def test_revision_two_rejects_unclassified_scalar_targets(
    tmp_path: Path, rule: dict[str, object],
) -> None:
    with pytest.raises(ValueError, match="unclassified scientific target"):
        capture_acceptance(PREFIX + json.dumps({
            "research_revision": 2, "feasibility": unknown_feasibility(),
            "unchanged": [], "json": [{"path": "result.json", **rule}],
        }), tmp_path)


def test_source_aware_host_cannot_freeze_an_old_unclassified_draft(tmp_path: Path) -> None:
    (tmp_path / "plan.json").write_text('{"parameters":{}}')
    (tmp_path / "checks.json").write_text(json.dumps({
        "unchanged": ["plan.json"], "json": [{"path": "result.json", "source_json": {
            "/parameters": {"path": "plan.json", "pointer": "/parameters"}},
            "numbers": {"/rank": {"maximum": 5}},
        }],
    }))
    pending = capture_acceptance(PREFIX + json.dumps({
        "research_revision": 2, "unchanged": [], "json": [],
        "deferred": {"path": "checks.json", "profile": "research"},
    }), tmp_path)
    assert pending is not None
    with pytest.raises(ValueError, match="research_revision_required"):
        pending.capture_deferred()


def test_host_store_retains_revision_and_feasibility_across_restart(tmp_path: Path) -> None:
    from xdsh.core.acceptance_store import AcceptanceStore

    workspace = tmp_path / "work"
    workspace.mkdir()
    (workspace / "plan.json").write_text('{"parameters":{}}')
    (workspace / "checks.json").write_text(json.dumps({
        "research_revision": 2, "feasibility": unknown_feasibility(),
        "unchanged": ["plan.json"], "json": [{"path": "result.json", "source_json": {
            "/parameters": {"path": "plan.json", "pointer": "/parameters"}},
            "numbers": {"/value": {}},
        }],
    }))
    pending = capture_acceptance(PREFIX + json.dumps({
        "research_revision": 2, "unchanged": [], "json": [],
        "deferred": {"path": "checks.json", "profile": "research"},
    }), workspace)
    assert pending is not None
    store = AcceptanceStore(tmp_path / "state")
    store.freeze(store.begin(pending, "s"), pending.capture_deferred(),
                 capture_point="tool_boundary")
    frozen = AcceptanceStore(tmp_path / "state").load(workspace, "checks.json")
    assert frozen.snapshot is not None and frozen.snapshot.research_revision == 2
    summary = frozen.snapshot.feasibility_summary()
    assert summary is not None and summary["scope"] == "unknown"


def test_new_product_research_requests_require_the_source_aware_policy(tmp_path: Path) -> None:
    task = ProductSessionControl(tmp_path / "state").prepare_task(
        "s", "Please reproduce the paper analysis.", workspace=tmp_path,
    ).task
    header = json.loads(task.splitlines()[0][len(PREFIX):])
    assert header.get("research_revision") == 2
    assert "--research-revision 2" in task
    assert "exploratory" in task and "literature" in task and "feasibility" in task


class ExploratoryRunner:
    """Replace only the external agent, never the guard or artifact verifier."""

    def __init__(self) -> None:
        self.calls = 0

    async def run(self, task: str, *, session_id: str, cwd: Path,
                  **options: object) -> AsyncIterator[RunnerEventT]:
        self.calls += 1
        path = json.loads(task.splitlines()[0][len(PREFIX):])["deferred"]["path"]
        (cwd / "plan.json").write_text('{"parameters":{}}')
        feasibility = unknown_feasibility()
        feasibility.update(scope="subset", requested_units=1000, planned_units=100)
        (cwd / path).write_text(json.dumps({
            "research_revision": 2, "feasibility": feasibility,
            "unchanged": ["plan.json"], "json": [{"path": "result.json", "source_json": {
                "/parameters": {"path": "plan.json", "pointer": "/parameters"}},
                "expectations": {"/marker_rank": {
                    "kind": "exploratory", "bounds": {"maximum": 5},
                }},
            }],
        }))
        yield ToolResultEvent(session_id=session_id, call_id="plan", name="write")
        (cwd / "result.json").write_text('{"parameters":{},"marker_rank":11}')
        yield FinishEvent(session_id=session_id, reason="completed",
                          final_text="Measured rank: 11.")

    async def cancel(self, session_id: str) -> bool:
        return True

    async def reset(self, session_id: str) -> None:
        pass

    async def close(self) -> None:
        pass


@pytest.mark.asyncio
async def test_host_keeps_deviations_visible_without_repairing_towards_guessed_targets(
    tmp_path: Path,
) -> None:
    task = ProductSessionControl(tmp_path / "state").prepare_task(
        "s", "Please reproduce the paper analysis.", workspace=tmp_path,
    ).task
    delegate = ExploratoryRunner()
    events = [e async for e in GuardedRunner(delegate).run(task, session_id="s", cwd=tmp_path)]
    finish = events[-1]
    assert isinstance(finish, FinishEvent) and finish.reason == "completed"
    assert delegate.calls == 1 and finish.final_text == "Measured rank: 11."
    assert "scientific_difference" in finish.research_advisories
    assert "partial_scope" in finish.research_advisories
    from xdsh.telegram.render import ProgressRenderer

    renderer = ProgressRenderer(language="zh-CN")
    renderer.accept(finish)
    card = renderer.render(final=True, elapsed_seconds=10) or ""
    assert "科学对照存在差异" in card and "仅声明子集" in card
    assert "不等于完整复现" in card


def sourced_comparison(root: Path, kind: str = "literature") -> ArtifactAcceptance:
    (root / "plan.json").write_text(json.dumps({"parameters": {}, "target": {
        "kind": kind, "bounds": {"maximum": 5},
        "citation": "PRIVATE_SOURCE_DO_NOT_ECHO", "locator": "Table 1, synthetic fixture",
    }}))
    (root / "result.json").write_text('{"parameters":{},"rank":11}')
    spec = {"research_revision": 2, "feasibility": unknown_feasibility(),
            "unchanged": ["plan.json"], "json": [{"path": "result.json", "source_json": {
                "/parameters": {"path": "plan.json", "pointer": "/parameters"}},
                "numbers": {"/rank": {}}, "expectations": {"/rank": {
                    "kind": kind, "bounds": {"maximum": 5},
                    "reference": {"path": "plan.json", "pointer": "/target"},
                }},
            }]}
    (root / "checks.json").write_text(json.dumps(spec))
    pending = capture_acceptance(PREFIX + json.dumps({
        "research_revision": 2, "unchanged": [], "json": [],
        "deferred": {"path": "checks.json", "profile": "research"},
    }), root)
    assert pending is not None
    return pending


@pytest.mark.parametrize(("kind", "code"), [
    ("exploratory", 0), ("literature", 0), ("integrity", 1), ("user", 1),
])
def test_declared_kinds_have_distinct_cli_outcomes_without_claiming_scientific_validity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str, code: int,
) -> None:
    snapshot = sourced_comparison(tmp_path, kind).capture_deferred()
    assert bool(snapshot.verify()) == bool(code)
    assert main(["--workspace", str(tmp_path), "--contract", "checks.json",
                 "--profile", "research", "--details"]) == code
    output = capsys.readouterr().out
    assert "PRIVATE_SOURCE_DO_NOT_ECHO" not in output
    report = json.loads(output)
    assert report["scientific_validity"] == "not_assessed"
    assert report["expectation_provenance"] == "declared_not_independently_verified"
    assert report["advisory_differences"] == (0 if code else 1)
    assert report["expectations"] == [{"path": "result.json", "pointer": "/rank", "kind": kind,
                                       "matched": False, "blocking": bool(code), "actual": 11}]


@pytest.mark.parametrize("body", [
    '{"parameters":{}}', '{"parameters":{},"rank":null}', '{"parameters":{},"rank":true}',
    '{"parameters":{},"rank":"11"}', '{"parameters":{},"rank":NaN}',
    '{"parameters":{},"rank":Infinity}', '{"parameters":{},"rank":1,"rank":2}',
    None,
])
def test_advisory_comparisons_never_excuse_invalid_or_missing_outputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], body: str | None,
) -> None:
    frozen = sourced_comparison(tmp_path).capture_deferred()
    if body is None:
        (tmp_path / "result.json").unlink()
    else:
        (tmp_path / "result.json").write_text(body)
    assert frozen.verify()
    assert main(["--workspace", str(tmp_path), "--contract", "checks.json",
                 "--profile", "research"]) == 1
    assert json.loads(capsys.readouterr().out)["advisory_differences"] == 0


def test_literature_source_changes_still_fail_even_for_advisory_targets(tmp_path: Path) -> None:
    frozen = sourced_comparison(tmp_path).capture_deferred()
    original = json.loads((tmp_path / "plan.json").read_text())
    original["target"]["bounds"]["maximum"] = 20
    (tmp_path / "plan.json").write_text(json.dumps(original))
    issues = frozen.verify()
    assert "source_changed:plan.json" in issues
    assert "expectation_reference_invalid:result.json:/rank" in issues


@pytest.mark.parametrize("change", [
    {"kind": "unknown"}, {"kind": []}, {"bounds": {}}, {"bounds": {"maximum": True}},
    {"bounds": {"maximum": "5"}}, {"bounds": {"maximum": 4, "minimum": 5}},
    {"bounds": {"eq": 5}}, {"equals": 5},
    {"reference": {"path": "../source.json", "pointer": "/target"}},
    {"reference": {"path": "plan.json", "pointer": "target"}},
    {"reference": None}, {"unexpected": "PRIVATE_INVALID_VALUE"},
])
def test_malformed_expectations_fail_closed_without_echoing_bodies(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: dict[str, Any],
) -> None:
    sourced_comparison(tmp_path)
    spec = json.loads((tmp_path / "checks.json").read_text())
    spec["json"][0]["expectations"]["/rank"].update(change)
    (tmp_path / "checks.json").write_text(json.dumps(spec))
    assert main(["--workspace", str(tmp_path), "--contract", "checks.json",
                 "--profile", "research", "--preflight"]) == 2
    output = capsys.readouterr().out
    assert "PRIVATE_INVALID_VALUE" not in output
    assert json.loads(output)["reason"] == "expectation_schema_invalid"


@pytest.mark.parametrize("change", [
    {"scope": "full"}, {"scope": "full", "requested_units": 1000, "planned_units": 100},
    {"scope": "subset", "requested_units": 100, "planned_units": 100},
    {"planned_units": 1000, "requested_units": 100}, {"planned_units": True},
    {"estimated_peak_bytes": -1}, {"available_bytes": 2**63}, {"available_bytes": "4000"},
    {"strategy": "raise_quota"}, {"unit": ""}, {"estimate_basis": "\n"}, {"extra": True},
])
def test_invalid_feasibility_cannot_masquerade_as_full_or_measured(
    tmp_path: Path, change: dict[str, Any],
) -> None:
    plan = unknown_feasibility()
    plan.update(change)
    with pytest.raises(ValueError, match="invalid research feasibility"):
        capture_acceptance(PREFIX + json.dumps({
            "research_revision": 2, "unchanged": [], "json": [{"path": "result.json"}],
            "feasibility": plan,
        }), tmp_path)


def test_bound_cli_cannot_downgrade_the_host_draft(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    from xdsh.core.acceptance_store import AcceptanceStore

    workspace = tmp_path / "work"
    workspace.mkdir()
    pending = sourced_comparison(workspace)
    store = AcceptanceStore(tmp_path / "host-state")
    bound = store.begin(pending, "s")
    args = ["--workspace", str(workspace), "--contract", "checks.json", "--profile", "research",
            "--baseline", str(bound.path), "--preflight"]
    assert main([*args, "--research-revision", "1"]) == 2
    assert json.loads(capsys.readouterr().out)["reason"] == "research_revision_required"
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["research_revision"] == 2
    assert store.load(workspace, "checks.json").snapshot is None
    bound = store.freeze(bound, pending.capture_deferred(), capture_point="tool_boundary")
    # A draft cannot downgrade the authoritative policy after a restart, either.
    downgraded = capture_acceptance(PREFIX + json.dumps({
        "unchanged": [], "json": [], "deferred": {"path": "checks.json", "profile": "research"},
    }), workspace)
    assert downgraded is not None
    with pytest.raises(ValueError, match="policy mismatch"):
        store.begin(downgraded, "s")
    assert main(args[:-1]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["baseline_id"] == bound.baseline_id and report["advisory_differences"] == 1


def test_legacy_numeric_contract_and_baseline_are_not_reinterpreted(tmp_path: Path) -> None:
    (tmp_path / "result.json").write_text('{"rank":11}')
    snapshot = capture_acceptance(PREFIX + json.dumps({
        "unchanged": [], "json": [{"path": "result.json", "numbers": {"/rank": {"maximum": 5}}}],
    }), tmp_path)
    assert snapshot is not None
    assert snapshot.research_revision == 1
    assert snapshot.verify() == ("number_mismatch:result.json:/rank",)


@pytest.mark.parametrize(("language", "phrase"), [
    ("en", "scientific comparison differs"), ("zh-CN", "科学对照存在差异"),
    ("zh-TW", "科學對照存在差異"), ("ja", "科学的比較に差異"), ("ko", "과학적 비교에 차이"),
    ("es", "diferencia científica"), ("fr", "écart scientifique"),
    ("de", "wissenschaftliche Abweichung"), ("pt-BR", "diferença científica"),
    ("ru", "научное расхождение"), ("ar", "اختلاف في المقارنة العلمية"),
    ("hi", "वैज्ञानिक तुलना में अंतर"), ("id", "perbandingan ilmiah berbeda"),
])
def test_science_notice_follows_language_without_polluting_json_answers(
    language: str, phrase: str,
) -> None:
    from xdsh.telegram.render import ProgressRenderer, TurnRenderer

    answer = '{"result":11}'
    finish = FinishEvent(session_id="s", reason="completed", final_text=answer,
                         research_advisories=("scientific_difference", "partial_scope"))
    progress = ProgressRenderer(language=language)
    progress.accept(finish)
    assert phrase in (progress.render(final=True, elapsed_seconds=10) or "")
    renderer = TurnRenderer(language=language, max_answer_chars=1000)
    renderer.accept(finish)
    assert "".join(renderer.answer_chunks()) == answer


@pytest.mark.parametrize("notice", [("PRIVATE_BAD_CATEGORY",), ["scientific_difference"],
                                   ("scientific_difference",) * 7])
def test_only_bounded_host_notice_categories_enter_events(notice: Any) -> None:
    with pytest.raises(ValueError, match="research advisory"):
        FinishEvent(session_id="s", reason="completed", research_advisories=notice)


def test_two_exploratory_deviations_do_not_hide_a_real_missing_stage(tmp_path: Path) -> None:
    pending = sourced_comparison(tmp_path, "exploratory")
    spec = json.loads((tmp_path / "checks.json").read_text())
    spec["json"][0]["expectations"]["/pseudotime"] = {
        "kind": "exploratory", "bounds": {"maximum": 0.1},
    }
    spec["json"].append({"path": "required-stage.json", "numbers": {"/count": {}}})
    (tmp_path / "checks.json").write_text(json.dumps(spec))
    (tmp_path / "result.json").write_text('{"parameters":{},"rank":11,"pseudotime":0.10272657}')
    frozen = pending.capture_deferred()
    result = frozen.evaluate()
    assert result.issues == ("json_unavailable:required-stage.json",)
    assert len(result.expectations) == 2
    assert all(not item.matched and not item.blocking for item in result.expectations)
    (tmp_path / "required-stage.json").write_text('{"count":100}')
    assert frozen.verify() == ()


def test_zero_available_bytes_is_a_resource_warning_not_an_invalid_or_unlimited_budget(
    tmp_path: Path,
) -> None:
    plan = unknown_feasibility()
    plan.update(estimated_peak_bytes=100, available_bytes=0, strategy="staged")
    snapshot = capture_acceptance(PREFIX + json.dumps({
        "research_revision": 2, "feasibility": plan, "unchanged": [],
        "json": [{"path": "result.json", "numbers": {"/value": {}}}],
    }), tmp_path)
    assert snapshot is not None
    summary = snapshot.feasibility_summary()
    assert summary is not None and summary["available_bytes"] == 0
    assert "memory_risk" in snapshot.feasibility_notices()
