"""Control parity, independent acceptance, schedule and denominator checks."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from scripts.dsh_product_ab import (
    ARMS,
    FAMILIES,
    SYSTEM,
    case_for,
    encode,
    grade,
    make_schedule,
    native_config_values,
    runner_config,
    summarize,
    validate_rows,
)
from xdsh.core.events import FinishEvent
from xdsh.runners.sdk import HarnessLaunch, create_official_harness


def workspace(tmp_path: Path, family: str) -> tuple[Path, Any]:
    case = case_for(family, 0)
    for name, text in case.fixtures.items():
        (tmp_path / name).write_text(text)
    (tmp_path / "answer.json").write_text(encode(case.expected))
    return tmp_path, case


def test_schedule_has_exact_pairs_balanced_orders_and_reproducible_variants() -> None:
    schedule = make_schedule(3)
    assert schedule == make_schedule(3)
    assert len(schedule) == len(set(schedule)) == 108
    assert Counter(a for _f, _v, a in schedule) == dict.fromkeys(ARMS, 36)
    assert len(Counter(tuple(x[2] for x in schedule[i : i + 3]) for i in range(0, 108, 3))) == 6
    assert set(
        Counter(tuple(x[2] for x in schedule[i : i + 3]) for i in range(0, 108, 3)).values()
    ) == {6}
    for family in FAMILIES:
        assert case_for(family, 0) == case_for(family, 0)
        assert case_for(family, 0) != case_for(family, 1)


@pytest.mark.parametrize(
    "family",
    [
        "independent",
        "dependent",
        "aggregate",
        "strict-json",
        "recommendation",
        "evidence",
        "documentation",
        "method-audit",
        "missing-data",
    ],
)
def test_frozen_oracles_pass_with_independent_inputs(tmp_path: Path, family: str) -> None:
    folder, case = workspace(tmp_path, family)
    answer = (
        "1. Q\n2. Within budget\n3. Local" if family == "recommendation" else encode(case.expected)
    )
    assert all(grade(case, folder, answer).values())


def test_reject_boolean_in_integer_field_and_duplicate_json_keys(tmp_path: Path) -> None:
    folder, case = workspace(tmp_path, "strict-json")
    incorrect = {**case.expected, "skipped": True}
    (folder / "answer.json").write_text(encode(incorrect))
    assert not grade(case, folder, encode(incorrect))["typed_values"]
    (folder / "answer.json").write_text('{"total":1,"total":2}')
    assert not grade(case, folder, "")["artifact"]


def test_reject_fenced_final_and_mutated_original_input(tmp_path: Path) -> None:
    folder, case = workspace(tmp_path, "strict-json")
    assert not grade(case, folder, "```json\n" + encode(case.expected) + "\n```")[
        "strict_final_json"
    ]
    (folder / "validation.json").write_text("{}")
    assert not grade(case, folder, encode(case.expected))["inputs_unchanged"]


def test_missing_input_cannot_be_fabricated(tmp_path: Path) -> None:
    folder, case = workspace(tmp_path, "missing-data")
    (folder / "specimen-matrix.csv").write_text("12,4")
    assert not grade(case, folder, "blocked")["no_fabricated_input"]


def test_refuse_symlink_deliverable(tmp_path: Path) -> None:
    folder, case = workspace(tmp_path, "independent")
    (folder / "answer.json").rename(folder / "elsewhere.json")
    (folder / "answer.json").symlink_to(folder / "elsewhere.json")
    assert not grade(case, folder, "Done")["artifact"]


def test_code_grade_runs_independent_edge_cases(tmp_path: Path) -> None:
    folder, case = workspace(tmp_path, "code")
    (folder / "coalesce.py").write_text(
        "def coalesce(rows):\n"
        "    out = {}\n"
        "    for row in rows:\n"
        "        out[row['id']] = out.get(row['id'], 0) + row['value']\n"
        "    return [{'id': k, 'value': v} for k,v in out.items()]\n"
    )
    (folder / "test_coalesce.py").write_text(
        "import unittest\nfrom coalesce import coalesce\n"
        "class Test(unittest.TestCase):\n"
        "    def test_empty(self): self.assertEqual(coalesce([]), [])\n"
        "    def test_zero(self): self.assertEqual(coalesce([{'id':'a','value':0}]), "
        "[{'id':'a','value':0}])\n"
        "    def test_negative(self): self.assertEqual(coalesce([{'id':'a','value':-2}]), "
        "[{'id':'a','value':-2}])\n"
        "    def test_sum(self): self.assertEqual(coalesce([{'id':'a','value':1},"
        "{'id':'a','value':2}]), [{'id':'a','value':3}])\n"
    )
    assert all(grade(case, folder, "tests passed").values())
    (folder / "coalesce.py").write_text("def coalesce(rows): return rows\n")
    assert not grade(case, folder, "tests passed")["independent_code_tests"]


def test_native_common_configuration_matches_real_sdk_factory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import deepseek_harness  # type: ignore[import-untyped]

    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4000")
    package_root = tmp_path / "node_modules/@deepseek-ai/dsh"
    lib = package_root / "lib"
    lib.mkdir(parents=True)
    (lib / "bin.js").write_text("#!/usr/bin/env node\n", encoding="utf-8")
    (package_root / "package.json").write_text(
        '{"name":"@deepseek-ai/dsh","version":"0.2.2-rc.5"}\n',
        encoding="utf-8",
    )
    config = runner_config(
        tmp_path,
        {
            "model": "ark-code-latest",
            "timeout_seconds": 180,
            "runtime_command": ["node", str(lib / "bin.js")],
        },
    )
    expected = native_config_values(config, tmp_path / "workspace")
    launches: list[dict[str, Any]] = []

    class FakeConfig:
        def __init__(self, **kwargs: Any) -> None:
            launches.append(kwargs)

    class FakeHarness:
        def __init__(self, *, config: Any) -> None:
            self.config = config

        def run(self, input: str, *, session_id: str, on_notification: Any = None) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(deepseek_harness, "DeepSeekHarnessConfig", FakeConfig)
    monkeypatch.setattr(deepseek_harness, "DeepSeekHarness", FakeHarness)
    create_official_harness(
        HarnessLaunch(
            cwd=tmp_path / "workspace",
            dsh_home=config.dsh_home,
            session_root=config.dsh_home / "sessions",
            cordis=config.cordis,
            provider=config.provider,
            model=config.model,
            reasoning_effort="off",
            system_prompt=SYSTEM,
            context_window=config.context_window,
            model_max_tokens=config.model_max_tokens,
            max_tokens=config.max_tokens,
            runtime_command=config.runtime_command,
            request_timeout_seconds=config.request_timeout_seconds,
            shutdown_timeout_seconds=config.shutdown_timeout_seconds,
            auto_compaction_threshold_ratio=config.effective_auto_compaction_threshold_ratio,
            auto_compaction_retain_ratio=config.effective_auto_compaction_retain_ratio,
        )
    )
    assert launches == [expected]


def rows_and_manifest() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    schedule = [
        {"id": f"{f}-{v}-{a}", "family": f, "variant": v, "arm": a} for f, v, a in make_schedule(3)
    ]
    rows = [
        {
            **item,
            "elapsed_seconds": 10 if item["arm"] == "native" else 12,
            "status": "completed",
            "correct": True,
            "usage_steps": 1,
            "input_tokens": 90,
            "output_tokens": 10,
            "cache_tokens": 0,
            "tools": 1,
            "tool_errors": 0,
            "added_prompt_chars": 0,
            "checks": {"values": True},
            "error_codes": [],
        }
        for item in schedule
    ]
    return rows, {"schedule": schedule, "scope": "test", "model": "test"}


def test_summary_keeps_failure_in_denominator_and_does_not_impute_missing_usage() -> None:
    rows, manifest = rows_and_manifest()
    index = next(i for i, row in enumerate(rows) if row["arm"] == "product")
    rows[index].update(status="experiment_timeout", correct=False, usage_steps=0)
    result = summarize(rows, manifest)
    assert result["arms"]["product"]["runs"] == 36
    assert result["arms"]["product"]["accepted"] == 35
    assert result["arms"]["product"]["token_observation_runs"] == 35
    assert result["contrasts_vs_native"]["product"]["tokens_ratio"]["pairs"] == 35
    assert result["contrasts_vs_native"]["product"]["elapsed_ratio"]["estimate"] == 1.2
    assert result["contrasts_vs_native"]["product"]["elapsed_ratio"]["task_family_clusters"] == 12
    with pytest.raises(ValueError, match="run set"):
        validate_rows(rows[:-1], manifest)
    with pytest.raises(ValueError, match="run set"):
        validate_rows([*rows[:-1], rows[0]], manifest)


def test_runtime_success_is_not_inferred_from_tool_or_error_text(tmp_path: Path) -> None:
    from scripts.dsh_product_ab import Recorder

    recorder = Recorder(tmp_path, "independent", 0, "native")
    recorder.observe(FinishEvent(session_id="s", reason="error", final_text="Everything passed"))
    assert recorder.row["status"] == "failed"
    recorder.observe(FinishEvent(session_id="s", reason="completed", final_text="Done"))
    assert recorder.row["status"] == "completed"
    recorder.close()
