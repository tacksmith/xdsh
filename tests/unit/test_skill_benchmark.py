from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from xdsh.core.events import ErrorEvent, ToolResultEvent, ToolStartEvent, UsageEvent
from xdsh.core.skills import BUILTIN_SKILLS
from xdsh.ops.skill_benchmark import (
    _benchmark_system_prompt,
    _EventAggregate,
    _prepare_home,
    _resolve_non_symlink,
    _selected_builtin_skill,
    _validate_paths,
)


def test_only_on_condition_receives_optional_skill_routing_policy() -> None:
    off = _benchmark_system_prompt("off")
    on = _benchmark_system_prompt("on")

    assert "Execution policy:" in off
    assert "Optional Skill routing policy:" not in off
    assert "Optional Skill routing policy:" in on
    assert "at most one primary procedural" in on
    with pytest.raises(ValueError, match="condition must be off or on"):
        _benchmark_system_prompt("unknown")


def test_skill_argument_projection_accepts_only_packaged_names() -> None:
    assert (
        _selected_builtin_skill({"name": "xdsh-bounded-investigation"})
        == "xdsh-bounded-investigation"
    )
    assert (
        _selected_builtin_skill({"skillName": "xdsh-testing-verification"})
        == "xdsh-testing-verification"
    )
    assert _selected_builtin_skill({"name": "project-owned"}) is None
    assert _selected_builtin_skill("API_KEY=must-not-appear") is None


def test_event_aggregate_never_retains_tool_arguments_or_results() -> None:
    aggregate = _EventAggregate()
    secret = "API_KEY=must-not-appear"

    aggregate.feed(
        ToolStartEvent(
            session_id="s",
            call_id="c1",
            name="skill",
            arguments={"name": "xdsh-evidence-reporting", "secret": secret},
        )
    )
    aggregate.feed(
        ToolStartEvent(
            session_id="s",
            call_id="c2",
            name="bad tool name",
            arguments={"command": secret},
        )
    )
    aggregate.feed(
        ToolResultEvent(
            session_id="s",
            call_id="c2",
            name="bad tool name",
            content=secret,
            is_error=True,
        )
    )
    aggregate.feed(
        UsageEvent(
            session_id="s",
            input_tokens=11,
            output_tokens=7,
            cache_read_tokens=3,
            cache_write_tokens=2,
            reasoning_tokens=5,
        )
    )

    result = aggregate.as_dict()
    assert result["selected_builtin_skills"] == ["xdsh-evidence-reporting"]
    assert result["skill_tool_calls"] == 1
    assert result["tool_names"] == {"<invalid>": 1, "skill": 1}
    assert result["tool_errors"] == 1
    assert result["input_tokens"] == 11
    assert result["output_tokens"] == 7
    assert secret not in repr(result)


def test_event_aggregate_redacts_error_code_metadata() -> None:
    aggregate = _EventAggregate()
    aggregate.feed(
        ErrorEvent(
            session_id="s",
            code="provider/path\nTOKEN=secret-value",
            message="private detail",
        )
    )

    result = aggregate.as_dict()

    assert result["errors"] == ["provider_path_TOKEN_REDACTED"]
    assert "secret-value" not in repr(result)


def test_event_aggregate_observes_only_allowlisted_native_catalog_names() -> None:
    aggregate = _EventAggregate()
    secret = "API_KEY=must-not-appear"
    aggregate.feed_notification(
        SimpleNamespace(
            method="session.event",
            payload={
                "sessionId": "s",
                "event": {
                    "type": "user/message",
                    "data": {
                        "source": {
                            "kind": "skill-catalog",
                            "entries": [
                                {
                                    "name": "xdsh-bounded-investigation",
                                    "description": secret,
                                },
                                {"name": "project-owned", "description": secret},
                            ],
                        }
                    },
                },
            },
        ),
        session_id="s",
    )

    result = aggregate.as_dict()
    assert result["catalog_events"] == 1
    assert result["catalog_entry_count"] == 2
    assert result["catalog_builtin_skills"] == ["xdsh-bounded-investigation"]
    assert result["catalog_unknown_entries"] == 1
    assert result["catalog_truncated"] is False
    assert secret not in repr(result)


def test_on_home_projects_every_skill_and_off_home_stays_empty(tmp_path: Path) -> None:
    on_home = tmp_path / "on" / "dsh-home"
    off_home = tmp_path / "off" / "dsh-home"

    on = _prepare_home(on_home, "on")
    off = _prepare_home(off_home, "off")

    assert on.projected_skills == len(BUILTIN_SKILLS)
    assert len(tuple((on_home / "skills").glob("*/SKILL.md"))) == len(BUILTIN_SKILLS)
    assert off.projected_skills == 0
    assert not (off_home / "skills").exists()
    assert on.session_root.stat().st_mode & 0o777 == 0o700
    assert off.session_root.stat().st_mode & 0o777 == 0o700


def test_home_must_be_fresh_for_each_condition(tmp_path: Path) -> None:
    home = tmp_path / "dsh-home"
    home.mkdir()
    (home / "existing").write_text("state", encoding="utf-8")

    with pytest.raises(ValueError, match="fresh and empty"):
        _prepare_home(home, "off")


def test_benchmark_artifacts_and_prompt_stay_outside_workspace(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    home = tmp_path / "state" / "dsh-home"
    prompt = tmp_path / "staging" / "prompt.md"
    prompt.parent.mkdir()
    prompt.write_text("Task only", encoding="utf-8")
    output = tmp_path / "results" / "result.json"

    _validate_paths(
        prompt_file=prompt.resolve(),
        workspace=workspace.resolve(),
        dsh_home=home.resolve(),
        output=output.resolve(),
    )

    with pytest.raises(ValueError, match="result artifact"):
        _validate_paths(
            prompt_file=prompt.resolve(),
            workspace=workspace.resolve(),
            dsh_home=home.resolve(),
            output=(workspace / "result.json").resolve(),
        )
    with pytest.raises(ValueError, match="prompt staging"):
        inside_prompt = workspace / "prompt.md"
        inside_prompt.write_text("Visible answer", encoding="utf-8")
        _validate_paths(
            prompt_file=inside_prompt.resolve(),
            workspace=workspace.resolve(),
            dsh_home=home.resolve(),
            output=output.resolve(),
        )


def test_cli_path_resolution_rejects_a_symlink(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(target, target_is_directory=True)

    with pytest.raises(ValueError, match="must not be a symlink"):
        _resolve_non_symlink(linked, label="workspace")
