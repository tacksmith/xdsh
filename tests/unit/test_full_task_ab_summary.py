from typing import Any

import pytest

from scripts.summarize_full_task_ab import percentile, summarize


def record(arm: str, correct: bool = True) -> dict[str, Any]:
    return {"case": "a", "repeat": 0, "arm": arm, "correct": correct,
            "status": "completed" if correct else "timeout", "elapsed_seconds": 20,
            "input_tokens": 100, "output_tokens": 20, "cache_tokens": 30,
            "tools": 2, "tool_errors": 0}


def test_missing_and_failed_runs_stay_in_denominator() -> None:
    manifest = {"schedule": [("a", 0, "rules"), ("a", 0, "integrated")]}
    report = summarize(manifest, [record("rules", False)])
    assert not report["complete"]
    assert report["arms"]["integrated"]["correct_rate"] == 0
    assert report["arms"]["rules"]["mean_tokens"] == 150
    assert report["arms"]["rules"]["mean_seconds"] == 20


def test_duplicates_rejected() -> None:
    with pytest.raises(ValueError):
        summarize({"schedule": [("a", 0, "rules")]}, [record("rules"), record("rules")])


def test_no_difference_is_not_proof_of_superiority() -> None:
    result = summarize({"schedule": [("a", 0, "rules"), ("a", 0, "integrated")]},
                       [record("rules"), record("integrated")])
    assert result["paired_correctness_exact_p"] == 1.0
    assert result["paired"]["both_correct"] == 1
    assert percentile(list(range(1, 21)), .95) == 19
