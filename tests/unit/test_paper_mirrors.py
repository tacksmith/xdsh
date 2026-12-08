import shutil
from pathlib import Path

import pytest

from scripts.verify_paper_mirrors import verify


def _errors(report: dict[str, object]) -> list[str]:
    errors = report["errors"]
    assert isinstance(errors, list)
    assert all(isinstance(item, str) for item in errors)
    return errors


@pytest.fixture
def paper_root(tmp_path: Path) -> Path:
    root = Path(__file__).resolve().parents[2]
    files = (
        "docs/launch/paper/draft.md",
        "docs/launch/paper/draft.zh-CN.md",
        "docs/launch/paper/draft.tex",
        "docs/research/full-task-ab-20260919-results.json",
        "docs/research/full-task-ab-20260919-manifest.json",
        "scripts/full_task_ab.py",
        "docs/research/dsh-product-control-20261007-results.json",
        "docs/research/dsh-product-control-20261007-summary.json",
        "docs/research/dsh-recovery-control-20261007-results.json",
        "docs/research/dsh-recovery-control-20261007-summary.json",
    )
    for name in files:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, target)
    return tmp_path


def test_english_and_chinese_paper_mirrors_are_synchronized() -> None:
    report = verify(Path(__file__).resolve().parents[2])

    assert report["passed"] is True, report["errors"]
    assert report["english_references"] == 30
    assert report["chinese_references"] == 30
    assert report["english_citations"] == list(range(1, 31))
    assert report["chinese_citations"] == list(range(1, 31))
    assert report["latex_source_sha256"]
    assert report["revision"] == "2026-10-07"
    assert isinstance(report["artifact_sha256"], dict)
    assert len(report["artifact_sha256"]) == 3


def test_reference_list_does_not_count_as_chinese_body_citations(paper_root: Path) -> None:
    path = paper_root / "docs/launch/paper/draft.zh-CN.md"
    body, references = path.read_text().split("## 参考文献", 1)
    assert "[30]" in body
    path.write_text(body.replace("[30]", "") + "## 参考文献" + references)

    report = verify(paper_root)

    assert report["passed"] is False
    assert report["chinese_references"] == 30
    assert "Chinese body must cite references 1 through 30 and no others" in _errors(report)


@pytest.mark.parametrize("suffix", ["md", "zh-CN.md"])
def test_body_date_cannot_mask_stale_revision_header(paper_root: Path, suffix: str) -> None:
    path = paper_root / f"docs/launch/paper/draft.{suffix}"
    source = path.read_text().replace("2026-10-07", "2026-09-22", 1)
    path.write_text(source + "\n2026-10-07\n")

    report = verify(paper_root)

    assert report["passed"] is False
    assert any("revision header must specify" in item for item in _errors(report))


def test_frozen_file_bytes_are_checked_not_only_printed_hashes(paper_root: Path) -> None:
    path = paper_root / "docs/research/full-task-ab-20260919-results.json"
    path.write_text(path.read_text() + "\n")

    report = verify(paper_root)

    assert report["passed"] is False
    assert any("frozen artifact hash mismatch" in item for item in _errors(report))


def test_missing_frozen_artifact_fails(paper_root: Path) -> None:
    (paper_root / "scripts/full_task_ab.py").unlink()

    report = verify(paper_root)

    assert report["passed"] is False
    assert "missing frozen artifact: scripts/full_task_ab.py" in _errors(report)


def test_stale_latex_fails(paper_root: Path) -> None:
    path = paper_root / "docs/launch/paper/draft.tex"
    path.write_text(path.read_text().replace("XDSH-TEX-SOURCE-SHA256", "OLD-SOURCE-SHA256"))

    report = verify(paper_root)

    assert report["passed"] is False
    assert "draft.tex is stale or lacks the current Markdown source digest" in _errors(report)


def test_duplicate_reference_number_fails_even_with_30_entries(paper_root: Path) -> None:
    path = paper_root / "docs/launch/paper/draft.zh-CN.md"
    body, references = path.read_text().split("## 参考文献", 1)
    path.write_text(body + "## 参考文献" + references.replace("[30]", "[29]"))

    report = verify(paper_root)

    assert report["passed"] is False
    assert report["chinese_references"] == 30
    assert "Chinese reference list must be numbered 1 through 30 in order" in _errors(report)


@pytest.mark.parametrize("study", ["product", "recovery"])
def test_new_control_data_change_is_not_hidden_by_old_study_hashes(
    paper_root: Path, study: str
) -> None:
    path = paper_root / f"docs/research/dsh-{study}-control-20261007-results.json"
    path.write_text(path.read_text() + "\n")
    report = verify(paper_root)
    assert report["passed"] is False
    assert any("additional evidence hash mismatch" in item for item in _errors(report))


def test_chinese_cannot_silently_omit_native_control_ratio(paper_root: Path) -> None:
    path = paper_root / "docs/launch/paper/draft.zh-CN.md"
    path.write_text(path.read_text().replace("1.317", "1.999"))
    report = verify(paper_root)
    assert report["passed"] is False
    assert "Chinese draft is missing marker: 1.317" in _errors(report)
