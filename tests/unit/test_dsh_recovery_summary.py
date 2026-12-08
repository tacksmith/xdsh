import json
from pathlib import Path
from typing import Any

import pytest

from scripts.summarize_dsh_recovery_control import paired_metrics, verify_row, verify_stage


def stage_fixture(folder: Path) -> dict[str, Any]:
    row = {
        "observed_text_chars": 4,
        "input_tokens": 10,
        "output_tokens": 2,
        "cache_tokens": 3,
        "total_tokens": 15,
        "tools": 1,
        "tool_errors": 1,
    }
    (folder / "result.json").write_text(json.dumps(row))
    (folder / "answer.txt").write_text("done")
    events = [
        {
            "kind": "usage",
            "input_tokens": 10,
            "output_tokens": 2,
            "cache_read_tokens": 2,
            "cache_write_tokens": 1,
        },
        {"kind": "tool_start"},
        {"kind": "tool_result", "is_error": True},
    ]
    (folder / "normalized-events.jsonl").write_text("\n".join(map(json.dumps, events)))
    return row


def test_stage_metrics_recount_actual_events(tmp_path: Path) -> None:
    row = stage_fixture(tmp_path)
    verify_stage(tmp_path, row)
    row["total_tokens"] = 16
    (tmp_path / "result.json").write_text(json.dumps(row))
    with pytest.raises(ValueError, match="token total"):
        verify_stage(tmp_path, row)


@pytest.mark.parametrize("metric", ["input_tokens", "tool_errors", "tools"])
def test_stage_rejects_retained_counter_changes(tmp_path: Path, metric: str) -> None:
    row = stage_fixture(tmp_path)
    row[metric] += 1
    (tmp_path / "result.json").write_text(json.dumps(row))
    with pytest.raises(ValueError, match="event recount"):
        verify_stage(tmp_path, row)


def test_worker_failure_kept_but_cannot_be_marked_success(tmp_path: Path) -> None:
    row = {"id": "failed", "worker_failure": 1, "final_success": False}
    target = tmp_path / "failed"
    target.mkdir()
    (target / "result.json").write_text(json.dumps(row))
    assert verify_row(tmp_path, row) == {"worker_failure": True}
    row["final_success"] = True
    (target / "result.json").write_text(json.dumps(row))
    with pytest.raises(ValueError, match="cannot pass"):
        verify_row(tmp_path, row)


def test_ratios_do_not_hide_failures_in_pair_denominator() -> None:
    rows = [
        {
            "mode": "warm",
            "family": "sum",
            "variant": variant,
            "arm": arm,
            "final_success": not (variant == 1 and arm == "product"),
            "resume_seconds": 10 if arm == "native" else 15,
            "resume_tokens": 100 if arm == "native" else 120,
        }
        for variant in (0, 1)
        for arm in ("native", "product")
    ]
    result = paired_metrics(rows)["warm"]
    assert result["pairs"] == 2
    assert result["both_completed_pairs"] == 1
    assert result["median_paired_resume_seconds_ratio"] == 1.5
    assert result["median_paired_resume_tokens_ratio"] == 1.2
