"""Credential-free installed-wheel and retrieval-policy acceptance probe."""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

import xdsh
from xdsh.core.decision_router import DecisionMode, DecisionRouter
from xdsh.core.events import TodoEvent, TodoItem
from xdsh.core.execution_policy import DIRECT_EXECUTION_POLICY, OFFICIAL_SOURCE_ORDER
from xdsh.core.retrieval import retrieval_plan_context
from xdsh.core.skills import builtin_skill_bundle_version, read_builtin_skill
from xdsh.telegram.render import ProgressRenderer


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    args = parser.parse_args()
    installed = Path(xdsh.__file__).resolve().parent.parent
    checked = 0
    with zipfile.ZipFile(args.wheel) as archive:
        for item in archive.infolist():
            if item.is_dir():
                continue
            path = installed / item.filename
            if not path.is_file() or path.read_bytes() != archive.read(item):
                raise SystemExit("Installed wheel mismatch: " + item.filename)
            checked += 1

    if OFFICIAL_SOURCE_ORDER not in DIRECT_EXECUTION_POLICY:
        raise SystemExit("Missing runner-wide source order")
    if len(DIRECT_EXECUTION_POLICY) > 4_500:
        raise SystemExit("Execution policy exceeds its prompt budget")
    modes: tuple[DecisionMode, ...] = ("rules", "shadow", "active", "integrated")
    tasks = (
        "search multiple independent sources and compare them",
        "search the registry then fetch the linked notice",
        "search the index, then compare multiple linked sources",
    )
    plans = 0
    for mode in modes:
        for task in tasks:
            # No adapter: this is an installed prompt-contract probe, not a
            # model evaluation and not an authenticated network request.
            plan = retrieval_plan_context(task, router=DecisionRouter(mode=mode)) or ""
            if OFFICIAL_SOURCE_ORDER not in plan or "within each source stage" not in plan:
                raise SystemExit("Missing source stage in " + mode)
            plans += 1
    for name in (
        "xdsh-deep-research", "evidence-verification-unified", "xdsh-direct-execution",
    ):
        if OFFICIAL_SOURCE_ORDER not in read_builtin_skill(name):
            raise SystemExit("Missing source order in packaged Skill: " + name)
    progress = ProgressRenderer(language="en")
    for done in range(4):
        snapshot = TodoEvent(session_id="isolated-contract", items=tuple(
            TodoItem(content=f"Synthetic step {index + 1}", status=(
                "completed" if index < done
                else "in_progress" if index == done else "pending"
            )) for index in range(10)
        ))
        progress.accept(snapshot, elapsed_seconds=done)
        if f"{done * 10}%" not in (progress.render(final=False, elapsed_seconds=done) or ""):
            raise SystemExit("Structured milestone did not refresh the plan")
    stale = progress.render(final=False, elapsed_seconds=63) or ""
    if "Plan sync pending" not in stale or "30%" in stale or "Current:" in stale:
        raise SystemExit("Stale plan still presented as current progress")
    progress.accept(snapshot, elapsed_seconds=64)
    fresh = progress.render(final=False, elapsed_seconds=65) or ""
    if "Plan sync pending" in fresh or "30%" not in fresh:
        raise SystemExit("Fresh confirmation did not clear stale plan state")
    print(json.dumps({
        "passed": True,
        "wheel_files_verified": checked,
        "wheel_sha256": hashlib.sha256(args.wheel.read_bytes()).hexdigest(),
        "planning_contracts_verified": plans,
        "skill_bundle": builtin_skill_bundle_version(),
        "execution_policy_characters": len(DIRECT_EXECUTION_POLICY),
        "progress_milestones_and_staleness": True,
        "import_root": str(installed),
        "model_requests": 0,
    }))


if __name__ == "__main__":
    main()
