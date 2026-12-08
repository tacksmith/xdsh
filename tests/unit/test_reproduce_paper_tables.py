import copy
import json
import socket
from pathlib import Path
from typing import Any

import pytest

from scripts.reproduce_paper_tables import (
    PRODUCT,
    RECOVERY,
    check_equal,
    reproduce,
    validate_measurements,
    validate_schedule,
    verify_bundle_manifest,
)

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def evidence_root(tmp_path: Path) -> Path:
    target = tmp_path / "docs/research"
    target.mkdir(parents=True)
    for stem, suffixes in (
        ("full-task-ab-20260919", ("results", "manifest")),
        (PRODUCT, ("results", "manifest", "summary")),
        (RECOVERY, ("results", "manifest", "summary")),
    ):
        for suffix in suffixes:
            name = f"{stem}-{suffix}.json"
            (target / name).write_bytes((REPO / "docs/research" / name).read_bytes())
    return tmp_path


def test_offline_tables_match_all_three_studies_without_network(
    evidence_root: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("network is forbidden")

    monkeypatch.setattr(socket, "socket", forbidden)
    report = reproduce(evidence_root)
    assert report["historical"]["arms"]["rules"]["accepted"] == 20
    assert report["historical"]["arms"]["integrated"]["accepted"] == 19
    assert report["historical"]["adjudication_applied_to_raw_tables"] is False
    assert all(group["accepted"] == 32 for group in report["product"]["arms"].values())
    assert report["product"]["arms"]["product"]["maximum_seconds"] == 185.008
    recovery = report["recovery"]
    assert recovery["stage_calls"] == 85
    assert recovery["failures"] == ["evidence-v1-warm-product"]
    assert recovery["paired"]["warm"]["both_completed_pairs"] == 5
    assert recovery["paired"]["warm"]["pairs"] == 6
    ratio = recovery["paired"]["restart"]["median_paired_resume_seconds_ratio"]
    assert ratio == pytest.approx(.567148)
    assert report["independent_research_replication"] is False


@pytest.mark.parametrize("change", ["omit", "duplicate", "reorder"])
def test_schedule_corruption_is_not_silently_excluded(evidence_root: Path, change: str) -> None:
    path = evidence_root / "docs/research" / f"{PRODUCT}-results.json"
    rows = json.loads(path.read_text())
    if change == "omit":
        rows.pop()
    elif change == "duplicate":
        rows[-1] = copy.deepcopy(rows[0])
    else:
        rows[0], rows[1] = rows[1], rows[0]
    path.write_text(json.dumps(rows))
    with pytest.raises(ValueError):
        reproduce(evidence_root)


def test_summary_ratio_tampering_fails(evidence_root: Path) -> None:
    path = evidence_root / "docs/research" / f"{PRODUCT}-summary.json"
    summary = json.loads(path.read_text())
    summary["contrasts_vs_native"]["product"]["elapsed_ratio"]["estimate"] = .25
    path.write_text(json.dumps(summary))
    with pytest.raises(ValueError, match="elapsed_ratio"):
        reproduce(evidence_root)


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), True])
def test_invalid_elapsed_is_rejected(value: Any) -> None:
    row = dict(input_tokens=1, output_tokens=1, cache_tokens=0, tools=0, tool_errors=0,
               elapsed_seconds=value)
    with pytest.raises(ValueError, match="elapsed"):
        validate_measurements(row)


def test_numeric_booleans_and_duplicate_schedule_are_rejected() -> None:
    with pytest.raises(ValueError):
        check_equal(1, True, "count")
    with pytest.raises(ValueError, match="duplicate schedule"):
        validate_schedule([{"id": "a"}, {"id": "b"}], [{"id": "a"}, {"id": "a"}])


def test_manifest_rejects_traversal_symlink_and_changed_file(tmp_path: Path) -> None:
    manifest = tmp_path / "MANIFEST.json"
    manifest.write_text(json.dumps({"files_sha256": {"../escape": "abc"}}))
    with pytest.raises(ValueError, match="unsafe"):
        verify_bundle_manifest(tmp_path)
    (tmp_path / "file.txt").symlink_to("target.txt")
    manifest.write_text(json.dumps({"files_sha256": {"file.txt": "abc"}}))
    with pytest.raises(ValueError, match="symlink"):
        verify_bundle_manifest(tmp_path)
    manifest.write_text(json.dumps({"files_sha256": {"target.txt": "abc"}}))
    (tmp_path / "target.txt").write_text("changed")
    with pytest.raises(ValueError, match="checksum"):
        verify_bundle_manifest(tmp_path)
