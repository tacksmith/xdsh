from pathlib import Path

import pytest

from scripts.dsh_product_mechanisms import exercise


def test_real_product_interfaces_keep_provenance_and_reusable_skills(tmp_path: Path) -> None:
    report = exercise(tmp_path / "isolated")
    assert report["passed"]
    assert len(report["checks"]) == 13
    assert all(report["checks"].values())
    assert report["evidence_hashes"]
    assert report["native_ui_baseline"].startswith("not evaluated")
    with pytest.raises(FileExistsError):
        exercise(tmp_path / "isolated")
