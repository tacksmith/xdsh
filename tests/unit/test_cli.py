from __future__ import annotations

import asyncio
import io
import json
import sqlite3
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from xdsh.core.events import (
    CompactionAction,
    CompactionEvent,
    ErrorEvent,
    FinishEvent,
    RunnerEventT,
    TextEvent,
    TodoEvent,
    TodoItem,
    ToolResultEvent,
    ToolStartEvent,
    UsageEvent,
)
from xdsh.core.models import (
    FixedModelCatalog,
    ModelAvailability,
    ModelDirectory,
    ModelProvider,
    ModelRouteHealth,
)
from xdsh.core.plugins import DshPluginManager, PluginControl
from xdsh.core.presentation import ConsoleProgressRenderer
from xdsh.core.runner import ReasoningEffort, RunnerCapabilities
from xdsh.core.sessions import SessionRegistry, SessionRegistryError
from xdsh.core.skill_curator import SkillArchiveStore
from xdsh.core.skill_evolution import SkillEvolutionStore
from xdsh.ops.cli import CliConfig, CliConfigurationError, InteractiveCli


class FakeRunner:
    def __init__(self, *, cancelable: bool = False) -> None:
        self.calls: list[dict[str, object]] = []
        self.cancelled: list[str] = []
        self.reset_sessions: list[str] = []
        self.closed = False
        self.cancelable = cancelable
        self.release = asyncio.Event()

    @property
    def capabilities(self) -> RunnerCapabilities:
        return RunnerCapabilities(
            protocol="fake",
            runtime_package="fake",
            runtime_identity="fake",
            native=frozenset({"prompt"}),
            unsupported_native=frozenset(),
        )

    async def run(
        self,
        task: str,
        *,
        session_id: str,
        cwd: Path,
        model: str | None = None,
        reasoning_effort: ReasoningEffort = "off",
        fallback: str | None = None,
        system_prompt: str | None = None,
        resume_context: str | None = None,
    ) -> AsyncIterator[RunnerEventT]:
        self.calls.append(
            {
                "task": task,
                "session_id": session_id,
                "cwd": cwd,
                "model": model,
                "reasoning_effort": reasoning_effort,
                "fallback": fallback,
                "system_prompt": system_prompt,
                "resume_context": resume_context,
            }
        )
        yield TextEvent(session_id=session_id, text="answer")
        if self.cancelable:
            await self.release.wait()
        else:
            yield UsageEvent(session_id=session_id, input_tokens=4, output_tokens=2)
            yield FinishEvent(session_id=session_id, reason="completed")

    async def cancel(self, session_id: str) -> bool:
        self.cancelled.append(session_id)
        self.release.set()
        return True

    async def reset(self, session_id: str) -> None:
        self.reset_sessions.append(session_id)

    async def close(self) -> None:
        self.closed = True


def _config(tmp_path: Path, **overrides: object) -> CliConfig:
    values: dict[str, object] = {
        "state_root": tmp_path / "state",
        "workspace_root": tmp_path / "workspaces",
        "dsh_home": tmp_path / "dsh-home",
        "litellm_base_url": "http://127.0.0.1:4000",
        "model": "ark-code-latest",
        "runtime_command": ("node", "runtime.js"),
        "progress_mode": "always",
    }
    values.update(overrides)
    return CliConfig(**values)  # type: ignore[arg-type]


def test_cli_config_requires_loopback_and_explicit_runtime(tmp_path: Path) -> None:
    with pytest.raises(CliConfigurationError):
        _config(tmp_path, litellm_base_url="https://example.com")
    with pytest.raises(CliConfigurationError):
        _config(tmp_path, runtime_command=())
    with pytest.raises(CliConfigurationError):
        _config(tmp_path, state_root=Path.home())


def test_cli_parser_exposes_aligned_version_without_configuration(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from xdsh.ops.cli import _parser

    with pytest.raises(SystemExit) as exited:
        _parser().parse_args(["--version"])
    assert exited.value.code == 0
    rendered = capsys.readouterr().out
    assert "XDSH 0.2.2-rc.5" in rendered
    assert "DSH 0.2.2-rc.5" in rendered


def test_cli_config_from_env_keeps_credentials_as_references(tmp_path: Path) -> None:
    environment = {
        "XDSH_LITELLM_BASE_URL": "http://localhost:4000",
        "XDSH_LITELLM_API_KEY": "test-secret-that-must-not-print",
        "XDSH_DSH_RUNTIME_COMMAND": "node runtime.js",
        "XDSH_DSH_PLUGIN_COMMAND": "dsh",
        "XDSH_LITELLM_MODEL": "ark-code-latest",
        "XDSH_CLI_ROOT": str(tmp_path / "cli"),
        "XDSH_SETTINGS_PATH": str(tmp_path / "config" / "settings.json"),
        "XDSH_MAX_PARALLEL_TOOL_CALLS": "3",
    }
    config = CliConfig.from_env(environment)
    assert config.api_key_env == "XDSH_LITELLM_API_KEY"
    assert "test-secret" not in repr(config)
    assert config.runtime_command == ("node", "runtime.js")
    assert config.plugin_command == ("dsh",)
    assert config.settings_path == tmp_path / "config" / "settings.json"
    assert config.max_parallel_tool_calls == 3


def test_cli_config_rejects_unsafe_parallel_tool_limit(tmp_path: Path) -> None:
    with pytest.raises(CliConfigurationError, match="max_parallel_tool_calls"):
        _config(tmp_path, max_parallel_tool_calls=9)


def test_named_cli_sessions_are_isolated_and_persisted(tmp_path: Path) -> None:
    registry = SessionRegistry(tmp_path / "state", default_model="ark-code-latest")
    main = registry.current()
    second = registry.create("Research")
    assert second.runner_session_id != main.runner_session_id
    assert registry.current().name == "Research"
    registry.select_reasoning("high")
    registry.select_fallback("qwen-local")
    registry.set_show_thinking(True)
    registry.switch("main")
    assert registry.current().name == "Main"
    assert registry.resolve("Research").reasoning_effort == "high"
    reloaded = SessionRegistry(tmp_path / "state", default_model="other-model")
    assert reloaded.resolve("Research").fallback_model == "qwen-local"
    reloaded.switch("Research")
    branch = reloaded.branch("Research branch")
    assert branch.branch_source_session_id == second.runner_session_id


def test_named_session_rejects_corrupt_symlink_state(tmp_path: Path) -> None:
    registry = SessionRegistry(tmp_path / "state", default_model="ark-code-latest")
    registry.current()
    path = tmp_path / "state" / "sessions" / "cli.json"
    target = tmp_path / "outside.json"
    target.write_text("{}", encoding="utf-8")
    path.unlink()
    path.symlink_to(target)
    with pytest.raises(SessionRegistryError):
        registry.current()


@pytest.mark.asyncio
async def test_cli_turn_streams_structured_progress_and_keeps_markdown_answer(
    tmp_path: Path,
) -> None:
    output = io.StringIO()
    progress = io.StringIO()
    runner = FakeRunner()
    app = InteractiveCli(
        _config(tmp_path),
        runner=runner,
        output=output,
        progress_output=progress,
    )
    result = await app.run_and_display("hello")
    assert result.succeeded
    assert result.answer == "answer"
    assert "answer\n" in output.getvalue()
    assert "進度" in progress.getvalue() or "完成" in progress.getvalue()
    assert runner.calls[0]["model"] == "ark-code-latest"
    assert runner.calls[0]["session_id"] == "cli-session"
    snapshot = app._controls.snapshot("cli-session")
    assert snapshot.usage.input_tokens == 4
    await app.close()
    assert runner.closed


@pytest.mark.asyncio
async def test_cli_default_stack_persists_and_shares_research_baseline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    import shlex

    from xdsh.core.acceptance_store import load_host_baseline
    from xdsh.core.research_feasibility import unknown_feasibility
    from xdsh.ops.verify import main as verify

    config = _config(tmp_path)

    class CheckingRunner(FakeRunner):
        async def run(self, task: str, *, session_id: str, cwd: Path,
                      **options: object) -> AsyncIterator[RunnerEventT]:
            line = next(line for line in task.splitlines()
                        if line.startswith("Host verification command: "))
            args = shlex.split(line.removeprefix("Host verification command: "))[1:]
            contract = args[args.index("--contract") + 1]
            baseline = Path(args[args.index("--baseline") + 1])
            assert baseline.parent == config.state_root / "acceptance"
            assert cwd not in baseline.parents
            (cwd / "method.json").write_text('{"parameters":{"scale":2}}')
            (cwd / contract).write_text(json.dumps({"research_revision": 2,
                "feasibility": unknown_feasibility(), "unchanged": ["method.json"], "json": [{
                "path": "result.json", "source_json": {"/parameters": {
                    "path": "method.json", "pointer": "/parameters"}}, "numbers": {"/value": {}},
            }]}))
            yield ToolResultEvent(session_id=session_id, call_id="declare", name="write")
            frozen = load_host_baseline(baseline, workspace=cwd, contract=contract)
            assert frozen.session_id == session_id and frozen.snapshot is not None
            (cwd / "result.json").write_text('{"parameters":{"scale":2},"value":4}')
            assert verify([*args, "--details"]) == 0
            report = json.loads(capsys.readouterr().out)
            assert report["baseline_id"] == frozen.baseline_id
            yield FinishEvent(session_id=session_id, reason="completed",
                              final_text="Research baseline verified.")

    # Replace only the external SDK boundary, not the product/guard construction.
    native = CheckingRunner()
    monkeypatch.setattr("xdsh.ops.cli.DshRunner", lambda config: native)
    app = InteractiveCli(config, output=io.StringIO(), progress_output=io.StringIO())
    try:
        result = await app.run_and_display("Please reproduce the paper analysis.")
    finally:
        await app.close()
    assert result.succeeded and result.answer == "Research baseline verified."
    assert len(list((config.state_root / "acceptance").glob("*.json"))) == 1


@pytest.mark.asyncio
async def test_cli_auto_compacts_high_context_before_next_generation(tmp_path: Path) -> None:
    class HighContextRunner(FakeRunner):
        async def run(
            self,
            task: str,
            *,
            session_id: str,
            cwd: Path,
            model: str | None = None,
            reasoning_effort: ReasoningEffort = "off",
            fallback: str | None = None,
            system_prompt: str | None = None,
            resume_context: str | None = None,
        ) -> AsyncIterator[RunnerEventT]:
            self.calls.append(
                {
                    "task": task,
                    "session_id": session_id,
                    "cwd": cwd,
                    "model": model,
                    "reasoning_effort": reasoning_effort,
                    "fallback": fallback,
                    "system_prompt": system_prompt,
                    "resume_context": resume_context,
                }
            )
            yield TextEvent(session_id=session_id, text="answer")
            yield UsageEvent(session_id=session_id, input_tokens=7_000, output_tokens=2)
            yield FinishEvent(session_id=session_id, reason="completed")

    output = io.StringIO()
    runner = HighContextRunner()
    app = InteractiveCli(
        _config(
            tmp_path,
            context_window_tokens=8_192,
            auto_compact_threshold_ratio=0.70,
        ),
        runner=runner,
        output=output,
        progress_output=io.StringIO(),
    )

    first = await app.run_and_display("first")
    second = await app.run_and_display("second")

    assert first.succeeded and second.succeeded
    assert runner.reset_sessions == ["cli-session", "cli-session"]
    assert app._controls.snapshot("cli-session").compaction_count == 2
    assert output.getvalue().count("自動壓縮") == 2
    await app.close()


@pytest.mark.asyncio
async def test_cli_leaves_native_compaction_to_dsh_without_reset(tmp_path: Path) -> None:
    class NativeHighContextRunner(FakeRunner):
        @property
        def capabilities(self) -> RunnerCapabilities:
            return RunnerCapabilities(
                protocol="fake-jsonrpc",
                runtime_package="0.2.2-rc.5",
                runtime_identity="fake-native-compaction",
                native=frozenset({"prompt", "automatic_compaction"}),
                unsupported_native=frozenset(),
            )

        async def run(
            self,
            task: str,
            *,
            session_id: str,
            cwd: Path,
            model: str | None = None,
            reasoning_effort: ReasoningEffort = "off",
            fallback: str | None = None,
            system_prompt: str | None = None,
            resume_context: str | None = None,
        ) -> AsyncIterator[RunnerEventT]:
            del task, cwd, model, reasoning_effort, fallback, system_prompt, resume_context
            yield UsageEvent(session_id=session_id, input_tokens=7_000, output_tokens=2)
            yield FinishEvent(session_id=session_id, reason="completed", final_text="ok")

    runner = NativeHighContextRunner()
    app = InteractiveCli(
        _config(
            tmp_path,
            context_window_tokens=8_192,
            auto_compact_threshold_ratio=0.70,
        ),
        runner=runner,
        output=io.StringIO(),
        progress_output=io.StringIO(),
    )

    result = await app.run_and_display("native task")

    assert result.succeeded is True
    assert runner.reset_sessions == []
    assert app._controls.snapshot("cli-session").compaction_count == 0
    await app.close()


@pytest.mark.asyncio
async def test_cli_session_commands_change_runner_inputs(tmp_path: Path) -> None:
    output = io.StringIO()
    app = InteractiveCli(
        _config(tmp_path),
        runner=FakeRunner(),
        output=output,
        progress_output=io.StringIO(),
    )
    assert await app.handle_command("/model new-model")
    assert await app.handle_command("/reasoning high")
    assert await app.handle_command("/thinking on")
    assert await app.handle_command("/session new Work")
    assert app.sessions.current().name == "Work"
    assert await app.handle_command("/session switch Main")
    assert app.sessions.current().name == "Main"
    assert "new-model" in output.getvalue()
    await app.close()


@pytest.mark.asyncio
async def test_cli_model_selection_uses_catalog_health_when_available(tmp_path: Path) -> None:
    output = io.StringIO()
    directory = ModelDirectory(
        (ModelProvider("routes", ("healthy-model", "broken-model")),),
        health=(
            ModelRouteHealth("healthy-model", ModelAvailability.AVAILABLE, "ok"),
            ModelRouteHealth("broken-model", ModelAvailability.UNAVAILABLE, "http_503"),
        ),
    )
    app = InteractiveCli(
        _config(tmp_path),
        runner=FakeRunner(),
        models=FixedModelCatalog(directory),
        output=output,
        progress_output=io.StringIO(),
    )

    assert await app.handle_command("/model broken-model")
    assert app.sessions.current().model == "ark-code-latest"
    assert "未切換" in output.getvalue()
    output.seek(0)
    output.truncate(0)
    assert await app.handle_command("/model healthy-model")
    assert app.sessions.current().model == "healthy-model"
    assert "healthy-model" in output.getvalue()
    await app.close()


@pytest.mark.asyncio
async def test_cli_builtin_skills_are_visible_and_immutable(tmp_path: Path) -> None:
    output = io.StringIO()
    app = InteractiveCli(
        _config(tmp_path),
        runner=FakeRunner(),
        output=output,
        progress_output=io.StringIO(),
    )

    assert await app.handle_command("/skills builtin")
    assert "xdsh-direct-execution" in output.getvalue()
    output.seek(0)
    output.truncate(0)
    assert await app.handle_command("/skills show xdsh-direct-execution")
    assert "shortest safe path" in output.getvalue()
    output.seek(0)
    output.truncate(0)
    assert await app.handle_command("/skills off xdsh-direct-execution")
    assert "不能覆寫" in output.getvalue()
    await app.close()


@pytest.mark.asyncio
async def test_cli_skill_evolution_and_archive_controls_are_explicit_and_reversible(
    tmp_path: Path,
) -> None:
    output = io.StringIO()
    config = _config(tmp_path)
    evolution = SkillEvolutionStore(
        config.state_root,
        id_factory=iter(("a1b2c3d4",)).__next__,
    )
    archive = SkillArchiveStore(
        config.state_root,
        id_factory=iter(("b2c3d4e5",)).__next__,
    )
    app = InteractiveCli(
        config,
        runner=FakeRunner(),
        output=output,
        progress_output=io.StringIO(),
        skill_evolution=evolution,
        skill_archive=archive,
    )
    workspace = app._workspace_for(app.sessions.current())
    skill_root = workspace / ".xdsh" / "skills" / "cli-workflow"
    skill_root.mkdir(parents=True)
    skill_root.joinpath("SKILL.md").write_text(
        "---\n"
        "name: cli-workflow\n"
        "description: A reusable CLI workflow\n"
        "x-xdsh-owner: agent-approved\n"
        "---\n\n"
        "# CLI workflow\n\nUse bounded steps and verify the result.\n",
        encoding="utf-8",
    )

    assert await app.handle_command("/skills archive cli-workflow")
    assert "未變更工作區" in output.getvalue()
    assert await app.handle_command("/skills archive approve b2c3d4e5")
    assert not skill_root.exists()
    assert await app.handle_command("/skills archive rollback b2c3d4e5")
    assert skill_root.joinpath("SKILL.md").is_file()
    await app.close()


@pytest.mark.asyncio
async def test_cli_plugins_are_readable_and_require_explicit_local_approval(
    tmp_path: Path,
) -> None:
    dsh_home = tmp_path / "dsh-home"
    profile = dsh_home / "profiles" / "xdsh"
    profile.mkdir(parents=True)
    (profile / "package.json").write_text(
        json.dumps(
            {
                "name": "dsh-profile-xdsh",
                "dependencies": {"@acme/dsh-tool-existing": "1.0.0"},
                "dsh": {"profile": {"bundles": ["@acme/dsh-tool-existing"]}},
            }
        ),
        encoding="utf-8",
    )
    marker = tmp_path / "plugin-argv.json"
    script = (
        "import json,sys; "
        f"json.dump(sys.argv[1:],open({str(marker)!r},'w')); "
        "print('official plugin command')"
    )
    manager = DshPluginManager(
        dsh_home,
        dsh_command=(sys.executable, "-c", script),
        default_profile="xdsh",
    )
    output = io.StringIO()
    runner = FakeRunner()
    app = InteractiveCli(
        _config(tmp_path),
        runner=runner,
        output=output,
        progress_output=io.StringIO(),
        plugin_control=PluginControl(manager),
    )

    assert await app.handle_command("/plugins list")
    assert "@acme/dsh-tool-existing@1.0.0" in output.getvalue()
    output.seek(0)
    output.truncate(0)
    assert await app.handle_command("/plugins install @acme/dsh-tool-new@1.2.3")
    assert "--approve" in output.getvalue()
    assert not marker.exists()
    assert await app.handle_command(
        "/plugins install @acme/dsh-tool-new@1.2.3 --approve"
    )
    await app.close()

    assert json.loads(marker.read_text(encoding="utf-8")) == [
        "plugin",
        "--profile",
        "xdsh",
        "add",
        "@acme/dsh-tool-new@1.2.3",
    ]
    assert runner.reset_sessions == ["cli-session"]


@pytest.mark.asyncio
async def test_cli_doctor_records_only_aggregate_trends(tmp_path: Path) -> None:
    output = io.StringIO()
    app = InteractiveCli(
        _config(tmp_path),
        runner=FakeRunner(),
        output=output,
        progress_output=io.StringIO(),
    )
    assert await app.handle_command("/doctor")
    text = output.getvalue()
    assert "XDSH doctor" in text
    assert "7d" in text and "30d" in text
    assert not (tmp_path / "state" / "delivery").exists()
    assert (tmp_path / "state" / "health" / "trends.sqlite3").is_file()
    assert "prompt" not in text and "answer" not in text
    await app.close()


@pytest.mark.asyncio
async def test_cli_cancel_preserves_partial_answer(tmp_path: Path) -> None:
    runner = FakeRunner(cancelable=True)
    output = io.StringIO()
    progress = io.StringIO()
    app = InteractiveCli(
        _config(tmp_path, task_timeout_seconds=10),
        runner=runner,
        output=output,
        progress_output=progress,
    )
    task = asyncio.create_task(app.run_and_display("long"))
    await asyncio.sleep(0)
    assert await app.cancel_active()
    result = await task
    assert not result.succeeded
    assert result.finish.cancelled
    assert result.answer == "answer"
    assert "部分答案" in progress.getvalue()
    await app.close()


@pytest.mark.asyncio
async def test_cli_metrics_redact_runner_error_and_finish_metadata(tmp_path: Path) -> None:
    class UnsafeMetadataRunner(FakeRunner):
        async def run(
            self,
            task: str,
            *,
            session_id: str,
            cwd: Path,
            model: str | None = None,
            reasoning_effort: ReasoningEffort = "off",
            fallback: str | None = None,
            system_prompt: str | None = None,
            resume_context: str | None = None,
        ) -> AsyncIterator[RunnerEventT]:
            del task, cwd, model, reasoning_effort, fallback, system_prompt, resume_context
            yield ErrorEvent(
                session_id=session_id,
                code="provider/path\nTOKEN=secret-value",
                message="private detail",
            )
            yield FinishEvent(
                session_id=session_id,
                reason="provider failed\nTOKEN=secret-value",
            )

    config = _config(tmp_path)
    app = InteractiveCli(
        config,
        runner=UnsafeMetadataRunner(),
        output=io.StringIO(),
        progress_output=io.StringIO(),
    )

    result = await app.run_and_display("metadata failure")
    await app.close()

    assert result.succeeded is False
    with sqlite3.connect(config.state_root / "metrics.sqlite3") as connection:
        row = connection.execute(
            "SELECT finish_reason, error_code FROM runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert row == ("provider_failed_TOKEN_REDACTED", "provider_path_TOKEN_REDACTED")


def test_console_progress_groups_tools_and_reconciles_successful_todo() -> None:
    progress = ConsoleProgressRenderer()
    progress.accept(
        ToolStartEvent(session_id="s", call_id="1", name="bash", arguments={"command": "pwd"})
    )
    progress.accept(
        ToolResultEvent(session_id="s", call_id="1", name="bash", content="ok")
    )
    progress.accept(
        ToolStartEvent(session_id="s", call_id="2", name="bash", arguments={"command": "pwd"})
    )
    progress.accept(
        TodoEvent(
            session_id="s",
            items=(
                TodoItem(content="one", status="completed"),
                TodoItem(content="two", status="pending"),
            ),
        )
    )
    progress.accept(FinishEvent(session_id="s", reason="completed"))
    rendered = progress.render(elapsed_seconds=3, final=True, one_line=True)
    assert "\N{MULTIPLICATION SIGN}2" in rendered
    assert "100%" in rendered


def test_console_progress_marks_interrupted_native_compaction() -> None:
    progress = ConsoleProgressRenderer(native_compaction_enabled=True)
    progress.accept(
        CompactionEvent(
            session_id="s",
            action=CompactionAction.START,
            compaction_id="c1",
        )
    )
    progress.accept(FinishEvent(session_id="s", reason="aborted", cancelled=True))

    rendered = progress.render(elapsed_seconds=3, final=True, one_line=True)

    assert "DSH 原生壓縮 未完成" in rendered
    assert progress.compaction_active is False
    assert progress.compaction_incomplete is True


def test_console_progress_keeps_recovered_compaction_warning_non_terminal() -> None:
    progress = ConsoleProgressRenderer(native_compaction_enabled=True)
    progress.accept(
        CompactionEvent(
            session_id="s", action=CompactionAction.START, compaction_id="failed"
        )
    )
    progress.accept(
        CompactionEvent(
            session_id="s",
            action=CompactionAction.END,
            compaction_id="failed",
            error=True,
        )
    )
    progress.accept(
        CompactionEvent(
            session_id="s", action=CompactionAction.START, compaction_id="ok"
        )
    )
    progress.accept(
        CompactionEvent(
            session_id="s",
            action=CompactionAction.SUMMARY,
            compaction_id="ok",
            shadowed_items=1,
        )
    )
    progress.accept(
        CompactionEvent(session_id="s", action=CompactionAction.END, compaction_id="ok")
    )

    rendered = progress.render(elapsed_seconds=3, final=True, one_line=True)

    assert "DSH 原生壓縮 已完成·含重試" in rendered
    assert "重試\N{MULTIPLICATION SIGN}1" in rendered
