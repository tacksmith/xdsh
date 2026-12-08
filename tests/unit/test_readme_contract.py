"""Keep the source and exported onboarding guides usable without private state."""

import re
import subprocess
from pathlib import Path

import pytest

from xdsh.ops.release import export_public_release

ROOT = Path(__file__).resolve().parents[2]


def _check_guide(path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    assert "0.2.2-rc.5" in content
    assert "0.2.2rc5" in content
    assert "loopback" in content
    assert "PROVIDERS" in content
    assert "SECURITY" in content
    assert "/start" in content
    assert "```text\n" in content
    assert "latest" in content
    for target in re.findall(r"\]\(([^)]+)\)", content):
        if "://" not in target and not target.startswith("#"):
            assert (path.parent / target.split("#", 1)[0]).is_file(), target
    for snippet in re.findall(r"```bash\n(.*?)```", content, re.DOTALL):
        result = subprocess.run(
            ["bash", "-n"], input=snippet, text=True, capture_output=True, check=False
        )
        assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "name",
    [
        "README.md",
        "docs/public/README.md",
        "docs/public/README.zh-CN.md",
        "docs/public/README.zh-TW.md",
    ],
)
def test_source_readme_onboarding_contract(name: str) -> None:
    _check_guide(ROOT / name)


def test_exported_readme_onboarding_contract(tmp_path: Path) -> None:
    destination = tmp_path / "public"
    result = export_public_release(ROOT, destination)
    assert result.passed, result.errors
    for parent in (destination, destination / "docs/public"):
        for name in ("README.md", "README.zh-CN.md", "README.zh-TW.md"):
            _check_guide(parent / name)
