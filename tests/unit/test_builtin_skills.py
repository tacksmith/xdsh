from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from xdsh.core.errors import RunnerConfigurationError
from xdsh.core.skills import (
    BUILTIN_SKILLS,
    builtin_skill_bundle_version,
    builtin_skill_catalog,
    ensure_builtin_skills,
    read_builtin_skill,
)


def test_builtin_catalog_is_finite_verified_and_readable() -> None:
    catalog = builtin_skill_catalog()

    assert tuple(item.name for item in catalog) == tuple(sorted(BUILTIN_SKILLS))
    assert builtin_skill_bundle_version() == "2026.09.27.2"
    for item in catalog:
        content = read_builtin_skill(item.name)
        assert content.startswith("---\n")
        assert f"name: {item.name}" in content
        assert item.description in content


@pytest.mark.parametrize("name", [
    "xdsh-artifact-quality", "xdsh-evidence-reporting",
])
def test_numeric_reporting_skills_use_computed_checks_not_just_prose(name: str) -> None:
    content = read_builtin_skill(name)
    assert "max_abs_differences" in content and "--details" in content
    assert "receipt" in content


@pytest.mark.parametrize("name", [
    "xdsh-deep-research", "evidence-verification-unified", "xdsh-direct-execution",
])
def test_retrieval_skills_keep_official_first_stages(name: str) -> None:
    content = read_builtin_skill(name)
    assert "Official sources first, then other sources." in content
    assert "within each source stage" in content


def test_builtin_projection_is_idempotent_and_private(tmp_path: Path) -> None:
    home = tmp_path / "dsh-home"

    first = ensure_builtin_skills(home)
    second = ensure_builtin_skills(home)

    assert len(first.installed) == len(BUILTIN_SKILLS)
    assert not first.conflicts
    assert len(second.verified) == len(BUILTIN_SKILLS)
    assert second.ready
    assert (home / ".xdsh-builtin-state.json").stat().st_mode & 0o777 == 0o600
    assert home.stat().st_mode & 0o777 == 0o700
    for item in builtin_skill_catalog():
        path = home / "skills" / item.name / "SKILL.md"
        assert path.is_file()
        assert path.stat().st_mode & 0o777 == 0o600


def test_user_owned_builtin_copy_is_preserved_and_reported(tmp_path: Path) -> None:
    home = tmp_path / "dsh-home"
    target = home / "skills" / "xdsh-direct-execution" / "SKILL.md"
    target.parent.mkdir(parents=True)
    target.write_text("user-owned content\n", encoding="utf-8")

    report = ensure_builtin_skills(home)

    assert target.read_text(encoding="utf-8") == "user-owned content\n"
    assert "xdsh-direct-execution" in report.conflicts
    assert "xdsh-direct-execution/SKILL.md" in report.preserved_user_files
    assert report.ready is False


def test_previous_xdsh_owned_bytes_are_refreshed_without_clobbering_users(
    tmp_path: Path,
) -> None:
    home = tmp_path / "dsh-home"
    target = home / "skills" / "xdsh-direct-execution" / "SKILL.md"
    target.parent.mkdir(parents=True)
    old_content = b"previous XDSH release\n"
    old_digest = hashlib.sha256(old_content).hexdigest()
    target.write_bytes(old_content)
    (home / ".xdsh-builtin-state.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "files": {
                    "xdsh-direct-execution/SKILL.md": old_digest,
                },
            }
        ),
        encoding="ascii",
    )

    report = ensure_builtin_skills(home)

    assert target.read_text(encoding="utf-8") == read_builtin_skill(
        "xdsh-direct-execution"
    )
    assert report.updated == ("xdsh-direct-execution/SKILL.md",)
    assert report.ready


def test_state_file_is_validated_before_projection(tmp_path: Path) -> None:
    home = tmp_path / "dsh-home"
    home.mkdir()
    state = home / ".xdsh-builtin-state.json"
    state.write_text(
        json.dumps(
            {
                "schema": 1,
                "files": {"not-allowlisted/SKILL.md": "0" * 64},
            }
        ),
        encoding="ascii",
    )

    with pytest.raises(RunnerConfigurationError):
        ensure_builtin_skills(home)


def test_projection_rejects_symlink_and_reserved_home(tmp_path: Path) -> None:
    target = tmp_path / "real-home"
    target.mkdir()
    linked = tmp_path / "linked-home"
    linked.symlink_to(target, target_is_directory=True)

    with pytest.raises(RunnerConfigurationError):
        ensure_builtin_skills(linked)

    reserved = tmp_path / ".xclaude" / "dsh-home"
    with pytest.raises(RunnerConfigurationError):
        ensure_builtin_skills(reserved)


def test_projection_does_not_follow_skill_directory_symlink(tmp_path: Path) -> None:
    home = tmp_path / "dsh-home"
    skills = home / "skills"
    skills.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (skills / "xdsh-direct-execution").symlink_to(outside, target_is_directory=True)

    with pytest.raises(RunnerConfigurationError):
        ensure_builtin_skills(home)
