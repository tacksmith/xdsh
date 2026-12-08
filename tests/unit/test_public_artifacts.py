from __future__ import annotations

import io
import tarfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.verify_public_artifacts import (
    _MAX_ARCHIVE_FILES,
    _MAX_ARCHIVE_TOTAL_BYTES,
    _MAX_TEXT_ENTRY_BYTES,
    _check_archive_bounds,
    _check_sdist,
    _check_wheel,
)


def _wheel_required_names() -> list[str]:
    names = [
        "xdsh/__main__.py",
        "xdsh/release_profile.json",
        "xdsh/ops/release.py",
        "xdsh/ops/dsh_runtime_package.json",
        "xdsh/runners/anthropic_litellm.cordis.yml",
        "xdsh/skills/manifest.json",
    ]
    names.extend(f"xdsh/skills/skill-{index}/SKILL.md" for index in range(16))
    return names


def _sdist_required_names() -> list[str]:
    names = [
        "docs/public/README.md",
        "docs/public/RC2-BASELINE.md",
        "docs/public/RELEASE-NOTES-0.2.2-rc.5.md",
        "docs/public/rc2-baseline.json",
        "docs/SECURITY.md",
        "docs/CONTAINER.md",
        "src/xdsh/__main__.py",
        "src/xdsh/release_profile.json",
        "src/xdsh/ops/release.py",
        "src/xdsh/ops/dsh_runtime_package.json",
        "src/xdsh/runners/anthropic_litellm.cordis.yml",
        "src/xdsh/skills/manifest.json",
    ]
    names.extend(f"src/xdsh/skills/skill-{index}/SKILL.md" for index in range(16))
    return names


def test_wheel_verifier_scans_built_text_for_credentials(tmp_path: Path) -> None:
    path = tmp_path / "xdsh.whl"
    with zipfile.ZipFile(path, "w") as archive:
        for name in _wheel_required_names():
            content = "API_KEY=key-1234567890123456" if name.endswith("release.py") else "ok\n"
            archive.writestr(name, content)

    result = _check_wheel(path)

    assert not result.passed
    assert any("credential-like value" in error for error in result.errors)


def test_sdist_verifier_scans_built_text_for_machine_paths(tmp_path: Path) -> None:
    path = tmp_path / "xdsh.tar.gz"
    root = "xdsh-0.1.0a0"
    with tarfile.open(path, "w:gz") as archive:
        for relative in _sdist_required_names():
            content = (
                "/Users/private-user/workspace" if relative == "docs/public/README.md" else "ok\n"
            )
            payload = content.encode("utf-8")
            info = tarfile.TarInfo(f"{root}/{relative}")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))

    result = _check_sdist(path)

    assert not result.passed
    assert any("machine-specific absolute home path" in error for error in result.errors)


def test_sdist_verifier_rejects_build_caches(tmp_path: Path) -> None:
    path = tmp_path / "xdsh-cache-leak.tar.gz"
    root = "xdsh-0.1.0a0"
    with tarfile.open(path, "w:gz") as archive:
        for relative in _sdist_required_names():
            payload = b"ok\n"
            info = tarfile.TarInfo(f"{root}/{relative}")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
        payload = b"private build cache\n"
        info = tarfile.TarInfo(f"{root}/.uv-cache/metadata.txt")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
        bytecode = b"compiled"
        info = tarfile.TarInfo(f"{root}/src/xdsh/__pycache__/module.pyc")
        info.size = len(bytecode)
        archive.addfile(info, io.BytesIO(bytecode))

    result = _check_sdist(path)

    assert not result.passed
    assert any("forbidden path: .uv-cache/metadata.txt" in error for error in result.errors)
    assert any(
        "forbidden path: src/xdsh/__pycache__/module.pyc" in error for error in result.errors
    )


def test_archive_bounds_reject_entry_and_uncompressed_size_limits() -> None:
    errors: list[str] = []
    valid = _check_archive_bounds(
        [f"file-{index}" for index in range(_MAX_ARCHIVE_FILES + 1)],
        [SimpleNamespace(size=_MAX_ARCHIVE_TOTAL_BYTES + 1)],
        errors,
        kind="sdist",
    )

    assert not valid
    assert any("more than" in error for error in errors)
    assert any("uncompressed size" in error for error in errors)


def test_wheel_verifier_does_not_read_oversized_text_member(tmp_path: Path) -> None:
    path = tmp_path / "xdsh-large.whl"
    with zipfile.ZipFile(path, "w") as archive:
        for name in _wheel_required_names():
            archive.writestr(name, "ok\n")
        archive.writestr("xdsh/large.txt", b"x" * (_MAX_TEXT_ENTRY_BYTES + 1))

    result = _check_wheel(path)

    assert not result.passed
    assert any("text entry exceeds scan bound" in error for error in result.errors)


@pytest.mark.parametrize("name", ["telegram.env.example", "NOTICE", "unknown.config"])
@pytest.mark.parametrize("kind", ["wheel", "sdist"])
def test_archive_scanner_cannot_be_bypassed_by_a_file_suffix(
    tmp_path: Path,
    name: str,
    kind: str,
) -> None:
    payload = ("API_KEY=" + "sk-" + "SYNTHETICCANARY" * 3).encode()
    if kind == "wheel":
        path = tmp_path / "canary.whl"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(f"xdsh/{name}", payload)
        report = _check_wheel(path)
    else:
        path = tmp_path / "canary.tar.gz"
        with tarfile.open(path, "w:gz") as archive:
            info = tarfile.TarInfo(f"xdsh-0.2.2rc5/examples/{name}")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
        report = _check_sdist(path)
    assert any("credential-like value" in error for error in report.errors)
