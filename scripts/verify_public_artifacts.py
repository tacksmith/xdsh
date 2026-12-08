"""Verify that built public XDSH archives contain only release-safe files."""

from __future__ import annotations

import argparse
import json
import re
import tarfile
import zipfile
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import NamedTuple

_FORBIDDEN_PARTS = frozenset(
    {
        ".git",
        ".venv",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".uv-cache",
        "__pycache__",
        "artifacts",
        "benchmarks",
        "build",
        "dist",
        "deploy",
        "tests",
        "HANDOFF.md",
        "CONTEXT.md",
        "AGENTS.md",
    }
)
_REQUIRED_WHEEL = frozenset(
    {
        "xdsh/__main__.py",
        "xdsh/release_profile.json",
        "xdsh/ops/release.py",
        "xdsh/ops/dsh_runtime_package.json",
        "xdsh/runners/anthropic_litellm.cordis.yml",
        "xdsh/skills/manifest.json",
    }
)
_REQUIRED_SDIST = frozenset(
    {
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
    }
)
_EXPECTED_SKILLS = 16
_MAX_ARCHIVE_FILES = 2_000
_MAX_ARCHIVE_TOTAL_BYTES = 50 * 1024 * 1024
_MAX_TEXT_ENTRY_BYTES = 2 * 1024 * 1024
_TEXT_SUFFIXES = frozenset({".md", ".py", ".toml", ".json", ".yml", ".yaml", ".sh", ".txt"})
_SECRET_PATTERNS = (
    re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"(?i)(?:^|[=:\s])(?:sk|key|token)-[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(
        r"(?i)(?:api[_-]?key|access[_-]?token|password)\s*[:=]\s*['\"]?"
        r"(?:sk-|key-|token-|bearer\s+|eyJ|AKIA)[A-Za-z0-9._~+/=-]{12,}"
    ),
)
_ABSOLUTE_HOME_PATTERN = re.compile(r"/(?:Users|home)/[A-Za-z0-9._-]+")


class ArchiveCheck(NamedTuple):
    kind: str
    name: str
    files: int
    errors: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "name": self.name,
            "files": self.files,
            "passed": self.passed,
            "errors": list(self.errors),
        }


def check_distribution(directory: Path) -> tuple[ArchiveCheck, ...]:
    """Check exactly one wheel and sdist in a build directory."""

    root = directory.expanduser().resolve()
    wheels = sorted(root.glob("*.whl")) if root.is_dir() else []
    sdists = sorted(root.glob("*.tar.gz")) if root.is_dir() else []
    checks: list[ArchiveCheck] = []
    if len(wheels) != 1:
        checks.append(
            ArchiveCheck("wheel", "", 0, (f"expected exactly one wheel, found {len(wheels)}",))
        )
    else:
        checks.append(_check_wheel(wheels[0]))
    if len(sdists) != 1:
        checks.append(
            ArchiveCheck("sdist", "", 0, (f"expected exactly one sdist, found {len(sdists)}",))
        )
    else:
        checks.append(_check_sdist(sdists[0]))
    return tuple(checks)


def _check_wheel(path: Path) -> ArchiveCheck:
    errors: list[str] = []
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            bounds_ok = _check_archive_bounds(names, archive.infolist(), errors, kind="wheel")
            if len(names) != len(set(names)):
                errors.append("wheel contains duplicate archive entries")
            normalized = [_safe_name(name, errors) for name in names]
            files = {name for name in normalized if name is not None}
            _check_common(files, errors, kind="wheel", required=_REQUIRED_WHEEL)
            skill_count = _skill_count(files, prefix="xdsh/skills/")
            if skill_count != _EXPECTED_SKILLS:
                errors.append(f"wheel contains {skill_count} Skills; expected {_EXPECTED_SKILLS}")
            if not skill_count:
                errors.append("wheel contains no packaged Skill resources")
            for info in archive.infolist():
                if info.is_dir():
                    continue
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    errors.append(f"wheel contains a symlink entry: {info.filename}")
                if bounds_ok:
                    _scan_zip_text_entry(archive, info, errors)
    except (OSError, zipfile.BadZipFile) as error:
        errors.append(f"cannot read wheel: {type(error).__name__}")
        names = []
    return ArchiveCheck("wheel", path.name, len(names), tuple(sorted(set(errors))))


def _check_sdist(path: Path) -> ArchiveCheck:
    errors: list[str] = []
    try:
        with tarfile.open(path, mode="r:gz") as archive:
            members = archive.getmembers()
            raw_names = [member.name for member in members]
            bounds_ok = _check_archive_bounds(raw_names, members, errors, kind="sdist")
            if len(raw_names) != len(set(raw_names)):
                errors.append("sdist contains duplicate archive entries")
            normalized = [_strip_sdist_root(_safe_name(name, errors)) for name in raw_names]
            files = {name for name in normalized if name is not None}
            _check_common(files, errors, kind="sdist", required=_REQUIRED_SDIST)
            skill_count = _skill_count(files, prefix="src/xdsh/skills/")
            if skill_count != _EXPECTED_SKILLS:
                errors.append(f"sdist contains {skill_count} Skills; expected {_EXPECTED_SKILLS}")
            if not skill_count:
                errors.append("sdist contains no packaged Skill resources")
            for member in members:
                if member.issym() or member.islnk():
                    errors.append(f"sdist contains a symlink entry: {member.name}")
                if bounds_ok:
                    _scan_tar_text_entry(archive, member, errors)
    except (OSError, tarfile.TarError) as error:
        errors.append(f"cannot read sdist: {type(error).__name__}")
        raw_names = []
    return ArchiveCheck("sdist", path.name, len(raw_names), tuple(sorted(set(errors))))


def _check_archive_bounds(
    names: list[str],
    members: Sequence[object],
    errors: list[str],
    *,
    kind: str,
) -> bool:
    """Reject oversized archives before reading potentially hostile payloads."""

    valid = True
    if len(names) > _MAX_ARCHIVE_FILES:
        errors.append(f"{kind} contains more than {_MAX_ARCHIVE_FILES} entries")
        valid = False
    total_bytes = 0
    for member in members:
        raw_size = getattr(member, "file_size", getattr(member, "size", 0))
        if isinstance(raw_size, bool) or not isinstance(raw_size, int) or raw_size < 0:
            errors.append(f"{kind} contains an invalid entry size")
            valid = False
            continue
        total_bytes += raw_size
        if total_bytes > _MAX_ARCHIVE_TOTAL_BYTES:
            errors.append(f"{kind} uncompressed size exceeds {_MAX_ARCHIVE_TOTAL_BYTES} bytes")
            valid = False
            break
    return valid


def _scan_zip_text_entry(
    archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    errors: list[str],
) -> None:
    """Scan one bounded text member from a wheel without extracting it."""

    if info.is_dir():
        return
    if info.file_size > _MAX_TEXT_ENTRY_BYTES:
        errors.append(f"wheel text entry exceeds scan bound: {info.filename}")
        return
    try:
        content = archive.read(info).decode(
            "utf-8",
            errors="strict"
            if PurePosixPath(info.filename).suffix.lower() in _TEXT_SUFFIXES
            else "replace",
        )
    except (KeyError, OSError, RuntimeError, UnicodeDecodeError, zipfile.BadZipFile) as error:
        errors.append(f"cannot scan wheel text entry {info.filename}: {type(error).__name__}")
        return
    _scan_text_content(info.filename, content, errors, kind="wheel")


def _scan_tar_text_entry(
    archive: tarfile.TarFile,
    member: tarfile.TarInfo,
    errors: list[str],
) -> None:
    """Scan one bounded regular text member from an sdist."""

    if not member.isfile():
        return
    if member.size > _MAX_TEXT_ENTRY_BYTES:
        errors.append(f"sdist text entry exceeds scan bound: {member.name}")
        return
    try:
        extracted = archive.extractfile(member)
        if extracted is None:
            content = ""
        else:
            content = extracted.read().decode(
                "utf-8",
                errors="strict"
                if PurePosixPath(member.name).suffix.lower() in _TEXT_SUFFIXES
                else "replace",
            )
    except (KeyError, OSError, UnicodeDecodeError, tarfile.TarError) as error:
        errors.append(f"cannot scan sdist text entry {member.name}: {type(error).__name__}")
        return
    _scan_text_content(member.name, content, errors, kind="sdist")


def _scan_text_content(name: str, content: str, errors: list[str], *, kind: str) -> None:
    """Apply the same credential/path checks as the source-tree exporter."""

    for pattern in _SECRET_PATTERNS:
        if pattern.search(content):
            errors.append(f"{kind} contains credential-like value: {name}")
            break
    if _ABSOLUTE_HOME_PATTERN.search(content):
        errors.append(f"{kind} contains machine-specific absolute home path: {name}")


def _check_common(
    files: set[str],
    errors: list[str],
    *,
    kind: str,
    required: frozenset[str],
) -> None:
    missing = sorted(required - files)
    errors.extend(f"{kind} is missing {name}" for name in missing)
    for relative in sorted(files):
        parts = PurePosixPath(relative).parts
        if any(part in _FORBIDDEN_PARTS for part in parts):
            errors.append(f"{kind} contains forbidden path: {relative}")
        if relative.endswith(".env") and not relative.endswith(".env.example"):
            errors.append(f"{kind} contains a real environment file: {relative}")


def _skill_count(files: set[str], *, prefix: str) -> int:
    return sum(name.startswith(prefix) and name.endswith("/SKILL.md") for name in files)


def _safe_name(name: str, errors: list[str]) -> str | None:
    if not name or "\x00" in name or "\\" in name:
        errors.append(f"archive contains an unsafe path: {name!r}")
        return None
    candidate = PurePosixPath(name)
    if candidate.is_absolute() or ".." in candidate.parts or "." in candidate.parts:
        errors.append(f"archive contains a traversal path: {name!r}")
        return None
    normalized = candidate.as_posix()
    if normalized != name:
        errors.append(f"archive contains a non-canonical path: {name!r}")
        return None
    return normalized


def _strip_sdist_root(name: str | None) -> str | None:
    if name is None:
        return None
    parts = PurePosixPath(name).parts
    if len(parts) <= 1:
        return name
    return PurePosixPath(*parts[1:]).as_posix()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--json", action="store_true")
    return parser


def main() -> None:
    args = _parser().parse_args()
    checks = check_distribution(args.directory)
    payload = {
        "schema_version": 1,
        "passed": all(check.passed for check in checks),
        "checks": [check.as_dict() for check in checks],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    else:
        for check in checks:
            status = "passed" if check.passed else "failed"
            print(f"{check.kind} {status}: {check.name} ({check.files} entries)")
            for error in check.errors:
                print(f"- {error}")
    if not payload["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
