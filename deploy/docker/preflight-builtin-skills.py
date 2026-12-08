"""Credential-free acceptance for the packaged XDSH foundational Skill bundle."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from xdsh.core.skills import (
    BUILTIN_SKILLS,
    builtin_skill_catalog,
    ensure_builtin_skills,
)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--expect", type=int, default=len(BUILTIN_SKILLS))
    args = parser.parse_args(argv)
    if args.expect <= 0:
        parser.error("--expect must be positive")

    root = args.root.expanduser().resolve()
    catalog = builtin_skill_catalog()
    first = ensure_builtin_skills(root)
    second = ensure_builtin_skills(root)
    skill_files = tuple(
        root / "skills" / entry.name / "SKILL.md"
        for entry in catalog
    )
    private_files = all(path.stat().st_mode & 0o777 == 0o600 for path in skill_files)
    private_directories = (
        root.stat().st_mode & 0o777 == 0o700
        and (root / "skills").stat().st_mode & 0o777 == 0o700
        and all(path.parent.stat().st_mode & 0o777 == 0o700 for path in skill_files)
    )
    passed = (
        len(catalog) == args.expect
        and tuple(entry.name for entry in catalog) == tuple(sorted(BUILTIN_SKILLS))
        and len(first.installed) == args.expect
        and not first.updated
        and first.ready
        and len(second.verified) == args.expect
        and not second.installed
        and not second.updated
        and second.ready
        and private_files
        and private_directories
    )
    print(
        json.dumps(
            {
                "passed": passed,
                "catalog": len(catalog),
                "installed": len(first.installed),
                "verified": len(second.verified),
                "private_files": private_files,
                "private_directories": private_directories,
                "bundle_version": first.bundle_version,
            },
            sort_keys=True,
        )
    )
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
