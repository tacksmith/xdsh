"""Offline, credential-free preflight for the complete command image."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from xdsh.core.fallback import FallbackRunner
from xdsh.core.i18n import SUPPORTED_LANGUAGES
from xdsh.core.product_control import (
    ProductSessionControl,
    Rc2UnavailableHostCommands,
    TurnUsage,
)
from xdsh.ops.litellm_review import LiteLlmWorkspaceReviewer
from xdsh.runners.dsh import DSH_NPM_VERSION, DshRunner, DshRunnerConfig
from xdsh.telegram.commands import DEFAULT_COMMAND_CATALOG, CommandAction
from xdsh.telegram.sessions import TelegramSessionRegistry


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-root", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    state_root = args.state_root.expanduser().resolve()
    workspace = args.workspace.expanduser().resolve()
    if not state_root.is_dir() or not workspace.is_dir():
        raise SystemExit("preflight roots must already exist")

    commands = DEFAULT_COMMAND_CATALOG.commands
    compatibility = tuple(command.name for command in commands if command.compatibility)
    assert len(commands) == 37
    assert {command.action for command in commands} == set(CommandAction)
    assert compatibility == ("compact", "feedback", "goal", "plan", "permission", "export")
    for language in SUPPORTED_LANGUAGES:
        localized = DEFAULT_COMMAND_CATALOG.telegram_commands(language.code)
        assert len(localized) == len(commands)

    registry = TelegramSessionRegistry(state_root / "telegram", default_model="primary-model")
    main_session = registry.current(987_654_321)
    registry.select_fallback(987_654_321, "fallback-model")
    profile = registry.create(987_654_321, "Preflight Profile")
    assert profile.runner_session_id != main_session.runner_session_id

    skill_root = workspace / ".xdsh" / "skills" / "research"
    skill_root.mkdir(parents=True)
    (skill_root / "SKILL.md").write_text(
        "# Research\nUse primary sources for research tasks.\n",
        encoding="utf-8",
    )
    controls = ProductSessionControl(state_root / "telegram")
    controls.set_fallback(profile.runner_session_id, "fallback-model")
    controls.set_goal(profile.runner_session_id, "ship verified command completion")
    controls.set_plan_mode(profile.runner_session_id, True)
    controls.add_feedback(profile.runner_session_id, "preflight feedback")
    controls.record_turn(
        profile.runner_session_id,
        user_text="research task TOKEN=fake-secret-value",
        assistant_text="verified answer",
        model="primary-model",
        usage=TurnUsage(input_tokens=12, output_tokens=4, latest_input_tokens=12),
        succeeded=True,
    )
    prepared = controls.prepare_task(
        profile.runner_session_id,
        "research primary sources",
        workspace=workspace,
    )
    assert prepared.selected_skills == ("research",)
    assert prepared.resume_context is not None
    assert "fake-secret-value" not in prepared.resume_context
    compacted = controls.compact(profile.runner_session_id)
    exported = controls.export(profile.runner_session_id)
    preview = controls.preview_init(profile.runner_session_id, workspace=workspace)
    initialized = controls.apply_init(
        profile.runner_session_id,
        workspace=workspace,
        preview_id=preview.id,
    )

    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=state_root / "dsh-home",
            model="primary-model",
            runtime_command=(
                "/usr/local/bin/node",
                "/opt/xdsh/runtime/node_modules/@deepseek-ai/"
                "dsh/lib/bin.js",
            ),
        )
    )
    fallback_runner = FallbackRunner(runner)
    reviewer = LiteLlmWorkspaceReviewer(
        base_url="http://127.0.0.1:4000",
        model="review-model",
    )
    assert reviewer.base_url == "http://127.0.0.1:4000"
    assert Rc2UnavailableHostCommands().capabilities == frozenset()

    print(
        json.dumps(
            {
                "commands": len(commands),
                "compatibility_commands": len(compatibility),
                "dsh": DSH_NPM_VERSION,
                "host_native": 0,
                "runner_native": sorted(fallback_runner.capabilities.native),
                "profiles": len(registry.list_sessions(987_654_321)),
                "resume_context": True,
                "compacted_items": compacted.compacted_items,
                "export_bytes": len(exported.content),
                "initialized": initialized.name,
                "reviewer": "loopback-no-tools",
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
