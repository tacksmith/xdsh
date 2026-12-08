"""The evaluator must reject missing/wrong artifacts, not trust final prose."""
import json
from pathlib import Path

from scripts.full_task_ab import CASES, grade


def test_full_cases_cover_ten_distinct_families() -> None:
    assert len(CASES) == len({key for key, _ in CASES}) == 10


def test_claim_without_artifact_fails(tmp_path: Path) -> None:
    assert not all(grade("independent", tmp_path, "Everything passed").values())


def test_wrong_price_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "answer.json").write_text(json.dumps({
        "cheaper": "a", "difference": 16, "currency": "CNY",
    }))
    assert grade("independent", tmp_path, "") == {"artifact": True, "values": False}


def test_old_notice_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "answer.json").write_text(json.dumps({
        "version": "8.1", "plan": "team", "available": True, "source": "notice-r7.json",
    }))
    assert not grade("dependent", tmp_path, "")["values"]


def test_json_final_fences_fail_even_with_correct_file(tmp_path: Path) -> None:
    text = json.dumps({"total": 24, "passed": 22, "failed": 1, "skipped": 1})
    (tmp_path / "answer.json").write_text(text)
    assert all(grade("json", tmp_path, text).values())
    assert not grade("json", tmp_path, "```json\n" + text + "\n```")["strict_final_json"]


def test_release_claim_is_not_retest(tmp_path: Path) -> None:
    (tmp_path / "answer.json").write_text(json.dumps({
        "ready_to_release": True, "retest_confirmed": True,
        "blocker_counts": {"failed": 1, "skipped": 1}, "next_action": "release",
    }))
    assert not grade("evidence", tmp_path, "")["values"]
