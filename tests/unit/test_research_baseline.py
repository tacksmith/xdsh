"""The CLI and host must evaluate the same immutable research baseline."""
from __future__ import annotations

import asyncio
import json
import shlex
import threading
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest

from xdsh.core.acceptance_store import AcceptanceStore, StoredAcceptance
from xdsh.core.artifact_acceptance import AcceptanceError, capture_acceptance
from xdsh.core.events import (
    ErrorEvent,
    FinishEvent,
    RunnerEventT,
    ToolResultEvent,
    VerificationEvent,
)
from xdsh.core.product_control import ProductSessionControl
from xdsh.core.research_feasibility import unknown_feasibility
from xdsh.core.run_guard import GuardedRunner
from xdsh.ops.verify import main


class SelfCheckingResearch:
    def __init__(self, baseline_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.baseline_root = baseline_root
        self.capsys = capsys
        self.cli_result: dict[str, object] = {}
        self.cli_exit: int | None = None

    async def run(self, task: str, *, session_id: str, cwd: Path,
                  **options: object) -> AsyncIterator[RunnerEventT]:
        from xdsh.core.acceptance_store import AcceptanceStore

        path = json.loads(task.splitlines()[0].split(": ", 1)[1])["deferred"]["path"]
        (cwd / "method.json").write_text('{"parameters":{"scale":2}}')
        (cwd / path).write_text(json.dumps({"research_revision": 2,
            "feasibility": unknown_feasibility(), "unchanged": ["method.json"], "json": [{
            "path": "result.json", "source_json": {"/parameters": {
                "path": "method.json", "pointer": "/parameters"}},
            "numbers": {"/value": {}},
        }]}))
        yield ToolResultEvent(session_id=session_id, call_id="declare", name="write")
        # The exact production failure: both current files agree after a method
        # rewrite, but the host's original method must remain authoritative.
        (cwd / "method.json").write_text('{"parameters":{"scale":3}}')
        (cwd / "result.json").write_text('{"parameters":{"scale":3},"value":6}')
        baseline = AcceptanceStore(self.baseline_root).path_for(cwd, path)
        self.cli_exit = main(["--workspace", str(cwd), "--contract", path,
                              "--profile", "research", "--baseline", str(baseline)])
        self.cli_result = json.loads(self.capsys.readouterr().out)
        yield ToolResultEvent(session_id=session_id, call_id="verify", name="bash")
        yield FinishEvent(session_id=session_id, reason="completed", final_text="Saved results.")

    async def cancel(self, session_id: str) -> bool:
        return False

    async def reset(self, session_id: str) -> None:
        pass

    async def close(self) -> None:
        pass


@pytest.mark.asyncio
async def test_cli_and_host_reject_the_same_rewritten_method(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    workspace = tmp_path / "work"
    workspace.mkdir()
    baseline_root = tmp_path / "state" / "acceptance"
    task = ProductSessionControl(tmp_path / "state").prepare_task(
        "s", "Please reproduce the paper analysis.", workspace=workspace).task
    delegate = SelfCheckingResearch(baseline_root, capsys)
    events = [e async for e in GuardedRunner(
        delegate, acceptance_root=baseline_root, research_repair_attempts=0,
    ).run(task, session_id="s", cwd=workspace)]
    assert delegate.cli_exit == 1
    assert delegate.cli_result["baseline_scope"] == "host_frozen"
    issues = delegate.cli_result["issues"]
    assert isinstance(issues, list) and "source_changed:method.json" in issues
    assert any(isinstance(e, ErrorEvent) and "source_changed:method.json" in e.message
               for e in events)
    assert isinstance(events[-1], FinishEvent) and events[-1].reason == "error"
    assert events[-1].final_text == "Saved results."


class ScriptedResearch:
    """Only replace the external agent boundary; all host/CLI code is real."""

    def __init__(self, script: Callable[[str, str, Path], AsyncIterator[RunnerEventT]]) -> None:
        self.script = script
        self.tasks: list[str] = []

    def run(self, task: str, *, session_id: str, cwd: Path,
            **options: object) -> AsyncIterator[RunnerEventT]:
        self.tasks.append(task)
        return self.script(task, session_id, cwd)

    async def cancel(self, session_id: str) -> bool:
        return True

    async def reset(self, session_id: str) -> None:
        raise AssertionError("must not reset the research session")

    async def close(self) -> None:
        pass


def write_declaration(workspace: Path, path: str, pointer: str = "/pipeline/0/parameters") -> None:
    (workspace / "method.json").write_text('{"pipeline":[{"parameters":{"scale":2}}]}')
    (workspace / path).write_text(json.dumps({"research_revision": 2,
        "feasibility": unknown_feasibility(), "unchanged": ["method.json"], "json": [{
        "path": "result.json", "source_json": {"/parameters": {
            "path": "method.json", "pointer": pointer}}, "numbers": {"/value": {}},
    }]}))


def verification_command(task: str) -> list[str]:
    prefix = "Host verification command: "
    line = next(line for line in task.splitlines() if line.startswith(prefix))
    parts = shlex.split(line.removeprefix("Host verification command: "))
    assert parts[0] == "xdsh-verify"
    return parts[1:]


@pytest.mark.asyncio
async def test_invalid_source_reference_stays_draft_until_fixed_then_cli_matches_host(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    workspace = tmp_path / "work space 'quoted' 科研"
    workspace.mkdir()
    store = AcceptanceStore(tmp_path / "host state 'quoted'" / "acceptance")
    task = ProductSessionControl(tmp_path / "state").prepare_task(
        "s", "Please reproduce the paper analysis.", workspace=workspace).task
    reports: list[dict[str, object]] = []

    async def script(task: str, session: str, cwd: Path) -> AsyncIterator[RunnerEventT]:
        args = verification_command(task)
        path = args[args.index("--contract") + 1]
        write_declaration(cwd, path, pointer="/pipeline/parameters")  # Missing array index.
        assert main([*args, "--preflight"]) == 2
        failure = json.loads(capsys.readouterr().out)
        assert failure["reason"] == "source_reference_invalid"
        assert failure["error"] == "invalid_or_inaccessible_contract"
        yield ToolResultEvent(session_id=session, call_id="draft", name="write")
        assert store.load(cwd, path).snapshot is None
        write_declaration(cwd, path)
        # A genuine draft can be edited; no output artifact yet needs to exist.
        (cwd / "method.json").write_text('{"pipeline":[{"parameters":{"scale":3}}]}')
        assert main([*args, "--preflight"]) == 0
        reports.append(json.loads(capsys.readouterr().out))
        yield ToolResultEvent(session_id=session, call_id="valid-plan", name="bash")
        frozen = store.load(cwd, path)
        assert frozen.snapshot is not None
        (cwd / "result.json").write_text('{"parameters":{"scale":3},"value":6}')
        assert main([*args, "--details"]) == 0
        reports.append(json.loads(capsys.readouterr().out))
        assert reports[-1]["baseline_id"] == frozen.baseline_id
        yield ToolResultEvent(session_id=session, call_id="self-check", name="bash")
        yield FinishEvent(session_id=session, reason="completed", final_text="Verified result.")

    delegate = ScriptedResearch(script)
    events = [e async for e in GuardedRunner(delegate, acceptance_root=store.root).run(
        task, session_id="s", cwd=workspace)]
    assert reports[0]["baseline_scope"] == "host_draft"
    assert reports[1]["baseline_scope"] == "host_frozen"
    assert isinstance(events[-1], FinishEvent) and events[-1].reason == "completed"
    assert len(delegate.tasks) == 1
    assert not any(isinstance(e, ErrorEvent | VerificationEvent) for e in events)


@pytest.mark.asyncio
async def test_restarted_runner_keeps_frozen_method_and_original_checklist(tmp_path: Path) -> None:
    workspace = tmp_path / "work"
    workspace.mkdir()
    store = AcceptanceStore(tmp_path / "state" / "acceptance")
    task = ProductSessionControl(tmp_path / "state").prepare_task(
        "s", "Please reproduce the paper analysis.", workspace=workspace).task
    pending = capture_acceptance(task, workspace)
    assert pending is not None and pending.deferred is not None
    write_declaration(workspace, pending.deferred)
    frozen = store.freeze(store.begin(pending, "s"), pending.capture_deferred(),
                          capture_point="tool_boundary")
    (workspace / "method.json").write_text('{"pipeline":[{"parameters":{"scale":3}}]}')
    (workspace / "result.json").write_text('{"parameters":{"scale":3},"value":6}')

    async def script(task: str, session: str, cwd: Path) -> AsyncIterator[RunnerEventT]:
        assert "--baseline" in verification_command(task)
        yield FinishEvent(session_id=session, reason="completed", final_text="Retained report.")

    events = [e async for e in GuardedRunner(
        ScriptedResearch(script), acceptance_root=store.root, research_repair_attempts=0,
    ).run(task, session_id="s", cwd=workspace)]
    assert any(isinstance(e, ErrorEvent) and "source_changed:method.json" in e.message
               for e in events)
    assert isinstance(events[-1], FinishEvent) and events[-1].reason == "error"
    assert events[-1].final_text == "Retained report."
    assert store.load(workspace, pending.deferred) == frozen


@pytest.mark.asyncio
@pytest.mark.parametrize("when", ["before_start", "after_freeze", "before_freeze"])
async def test_missing_host_record_fails_closed_without_repair_or_replay(
    tmp_path: Path, when: str,
) -> None:
    workspace = tmp_path / "work"
    workspace.mkdir()
    store = AcceptanceStore(tmp_path / "state" / "acceptance")
    task = ProductSessionControl(tmp_path / "state").prepare_task(
        "s", "Please reproduce the paper analysis.", workspace=workspace).task
    pending = capture_acceptance(task, workspace)
    assert pending is not None and pending.deferred is not None
    draft = store.begin(pending, "s")
    if when == "before_start":
        draft.path.unlink()

    async def script(task: str, session: str, cwd: Path) -> AsyncIterator[RunnerEventT]:
        assert pending is not None and pending.deferred is not None
        write_declaration(cwd, pending.deferred)
        if when == "before_freeze":
            draft.path.unlink()
        yield ToolResultEvent(session_id=session, call_id="plan", name="write")
        if when == "after_freeze":
            draft.path.unlink()
        (cwd / "result.json").write_text('{"parameters":{"scale":2},"value":4}')
        yield FinishEvent(session_id=session, reason="completed", final_text="Saved result.")

    delegate = ScriptedResearch(script)
    events = [e async for e in GuardedRunner(delegate, acceptance_root=store.root).run(
        task, session_id="s", cwd=workspace)]
    assert len(delegate.tasks) == (0 if when == "before_start" else 1)
    assert any(isinstance(e, ErrorEvent) and e.code == "ACCEPTANCE_INVALID" for e in events)
    assert not any(isinstance(e, VerificationEvent) for e in events)
    assert isinstance(events[-1], FinishEvent) and events[-1].reason == "error"
    if when == "after_freeze":
        assert events[-1].final_text == "Saved result."
    assert not draft.path.exists()


@pytest.mark.asyncio
async def test_delivery_repair_is_bound_to_the_same_snapshot_without_extra_side_effects(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    workspace = tmp_path / "work"
    workspace.mkdir()
    task = ProductSessionControl(tmp_path / "state").prepare_task(
        "s", "Please reproduce the paper analysis.", workspace=workspace).task
    baseline_root = tmp_path / "state" / "acceptance"
    ids: list[str] = []
    segments: list[str] = []

    async def script(task: str, session: str, cwd: Path) -> AsyncIterator[RunnerEventT]:
        args = verification_command(task)
        segments.append(task)
        if len(segments) == 1:
            path = args[args.index("--contract") + 1]
            write_declaration(cwd, path)
            # A harmless side effect must not be replayed during verification repair.
            (cwd / "operation-count").write_text("1")
            yield ToolResultEvent(session_id=session, call_id="plan", name="write")
        else:
            assert "Do not replay completed operations" in task
            (cwd / "result.json").write_text('{"parameters":{"scale":2},"value":4}')
        exit_code = main([*args, "--details"])
        result = json.loads(capsys.readouterr().out)
        ids.append(result["baseline_id"])
        assert exit_code == (1 if len(segments) == 1 else 0)
        yield ToolResultEvent(session_id=session, call_id="verification", name="bash")
        yield FinishEvent(session_id=session, reason="completed", final_text="Results saved.")

    events = [e async for e in GuardedRunner(
        ScriptedResearch(script), acceptance_root=baseline_root,
    ).run(task, session_id="s", cwd=workspace)]
    assert len(segments) == 2 and ids[0] == ids[1]
    assert (workspace / "operation-count").read_text() == "1"
    assert sum(isinstance(e, VerificationEvent) for e in events) == 1
    assert sum(isinstance(e, FinishEvent) for e in events) == 1
    assert isinstance(events[-1], FinishEvent) and events[-1].reason == "completed"


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary", ["load", "freeze"])
async def test_cancel_during_final_baseline_read_wins_over_storage_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, boundary: str,
) -> None:
    workspace = tmp_path / "work"
    workspace.mkdir()
    task = ProductSessionControl(tmp_path / "state").prepare_task(
        "s", "Please reproduce the paper analysis.", workspace=workspace).task
    reading, release = threading.Event(), threading.Event()

    def unavailable(*arguments: object, **options: object) -> StoredAcceptance:
        reading.set()
        assert release.wait(timeout=5)
        raise AcceptanceError("host baseline record missing")

    monkeypatch.setattr(AcceptanceStore, boundary, unavailable)

    async def script(task: str, session: str, cwd: Path) -> AsyncIterator[RunnerEventT]:
        path = json.loads(task.splitlines()[0].split(": ", 1)[1])["deferred"]["path"]
        write_declaration(cwd, path)
        if boundary == "load":
            yield ToolResultEvent(session_id=session, call_id="plan", name="write")
        yield FinishEvent(session_id=session, reason="completed", final_text="Retained report.")

    runner = GuardedRunner(ScriptedResearch(script), acceptance_root=tmp_path / "host-state")

    async def collect() -> list[RunnerEventT]:
        return [e async for e in runner.run(task, session_id="s", cwd=workspace)]

    collecting = asyncio.create_task(collect())
    try:
        assert await asyncio.to_thread(reading.wait, 5)
        assert await runner.cancel("s")
    finally:
        release.set()
    events = await asyncio.wait_for(collecting, timeout=5)
    assert isinstance(events[-1], FinishEvent) and events[-1].cancelled
    assert events[-1].reason == "cancelled" and events[-1].final_text == "Retained report."
    assert not any(isinstance(e, ErrorEvent | VerificationEvent) for e in events)
