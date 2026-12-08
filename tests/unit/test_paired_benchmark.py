"""No-network checks for the independent comparison coordinator."""

import importlib.util
from pathlib import Path
from typing import Any

import pytest

spec = importlib.util.spec_from_file_location(
    "paired_benchmark", Path(__file__).parents[2] / "scripts/paired_benchmark.py"
)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def schedule() -> Any:
    return module.plan([{"id": "case1", "prompt": "Test"}], 3, 8274)


def test_reproducible_balanced_adjacent_pairs() -> None:
    result = schedule()
    assert result == schedule()
    assert len(result["runs"]) == 6
    for a, b in zip(result["runs"][::2], result["runs"][1::2], strict=True):
        assert a["repeat"] == b["repeat"]
        assert {a["arm"], b["arm"]} == {"xdsh", "hermes"}


def test_missing_not_silently_dropped() -> None:
    result = module.score(schedule(), [])
    assert result["arms"]["xdsh"]["statuses"] == {"not_run": 3}
    assert result["median_paired_hermes_over_xdsh_time"] is None
    assert not result["complete"]


def test_only_independently_correct_pairs_count() -> None:
    s = schedule()
    records = [{"id": run["id"], "status": "completed", "correct": True,
                "elapsed_seconds": 10 if run["arm"] == "xdsh" else 20}
               for run in s["runs"]]
    assert module.score(s, records)["median_paired_hermes_over_xdsh_time"] == 2
    records[0]["status"] = "timeout"
    assert module.score(s, records)["both_correct_pairs"] == 2
    records[2]["correct"] = None
    assert module.score(s, records)["both_correct_pairs"] == 1


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, True, "1"])
def test_invalid_measurements_rejected(value: object) -> None:
    with pytest.raises(ValueError):
        module.score(schedule(), [{"id": schedule()["runs"][0]["id"],
                                  "status": "completed", "elapsed_seconds": value}])


def test_duplicate_and_unknown_results_rejected() -> None:
    record = {"id": schedule()["runs"][0]["id"], "status": "failed", "elapsed_seconds": 1}
    with pytest.raises(ValueError):
        module.score(schedule(), [record, record])
    record["id"] = "unknown"
    with pytest.raises(ValueError):
        module.score(schedule(), [record])


def test_progress_does_not_become_answer_or_score() -> None:
    record = {"id": schedule()["runs"][0]["id"], "status": "completed",
              "elapsed_seconds": 10, "progress": "task completed", "answer": "{}"}
    result = module.score(schedule(), [record])
    assert result["both_correct_pairs"] == 0
    assert all(arm["correct"] == 0 for arm in result["arms"].values())
