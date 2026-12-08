from __future__ import annotations

import json
from pathlib import Path

from xdsh.ops.release import export_public_release

ROOT = Path(__file__).resolve().parents[2]
_BASELINE_DOCS = (
    "docs/public/README.md",
    "docs/public/README.zh-CN.md",
    "docs/public/README.zh-TW.md",
    "docs/public/COMPATIBILITY.md",
    "docs/public/COMPATIBILITY.zh-CN.md",
    "docs/public/COMPATIBILITY.zh-TW.md",
    "docs/public/CONTAINER.md",
    "docs/public/RC2-BASELINE.md",
    "docs/public/RELEASE-MATRIX.md",
    "docs/public/RELEASE-NOTES-0.2.2-rc.5.md",
    "docs/public/UPGRADE.md",
    "docs/public/WSL.md",
    "scripts/wsl_install.sh",
)


def test_release_baseline_is_machine_checkable_and_aligned() -> None:
    baseline_path = ROOT / "docs/public/rc2-baseline.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    manifest = json.loads(
        (ROOT / "src/xdsh/ops/dsh_runtime_package.json").read_text(encoding="utf-8")
    )

    assert baseline["release_state"] == "aligned-public-baseline"
    assert baseline["release"] == "xdsh-0.2.2-rc.5"
    assert baseline["release_channel"] == "stable"
    assert baseline["publication_order"] == 2
    assert baseline["xdsh_version"] == "0.2.2rc5"
    assert baseline["xdsh_version_display"] == "0.2.2-rc.5"
    assert baseline["dsh_runtime_version"] == "0.2.2-rc.5"
    assert baseline["supported_dsh_runtime_versions"] == [
        "0.2.2-rc.5",
        "0.2.2-rc.2",
    ]
    assert baseline["python_sdk_version"] == "0.2.2rc2"
    assert baseline["version_alignment"] == (
        "XDSH and DSH use the same 0.2.2-rc.5 release line"
    )
    assert baseline["runtime_manifest"] == "src/xdsh/ops/dsh_runtime_package.json"
    assert baseline["runtime_entrypoint"] == "@deepseek-ai/dsh/lib/bin.js --profile sdk"
    assert baseline["openai_compatible_direct"] is False

    assert manifest["name"] == "xdsh-dsh-runtime"
    assert manifest["version"] == "0.2.2-rc.5"
    assert manifest["dependencies"] == {"@deepseek-ai/dsh": "0.2.2-rc.5"}

    raw = baseline_path.read_text(encoding="utf-8").casefold()
    assert "secret" not in raw
    assert "token" not in raw


def test_stable_surface_names_the_aligned_pair_and_keeps_history() -> None:
    for relative in _BASELINE_DOCS:
        content = (ROOT / relative).read_text(encoding="utf-8")
        assert "0.2.2-rc.5" in content, relative

    compatibility = (ROOT / "docs/public/COMPATIBILITY.md").read_text(encoding="utf-8")
    assert "0.1.1-rc.2" in compatibility
    assert "0.2.2rc2" in compatibility


def test_exported_release_profile_fails_closed_outside_the_pair(
    tmp_path: Path,
) -> None:
    destination = tmp_path / "public"
    result = export_public_release(ROOT, destination)
    assert result.passed, result.errors

    profile = json.loads(
        (destination / "src/xdsh/release_profile.json").read_text(encoding="utf-8")
    )
    assert profile["release_channel"] == "stable"
    assert profile["xdsh_version"] == "0.2.2rc5"
    assert profile["dsh_runtime_version"] == "0.2.2-rc.5"
    assert profile["supported_dsh_runtime_versions"] == [
        "0.2.2-rc.5",
        "0.2.2-rc.2",
    ]
