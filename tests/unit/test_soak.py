from __future__ import annotations

import asyncio
import json
import re
import stat
import time
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from xdsh.core.events import (
    ErrorEvent,
    FinishEvent,
    RunnerEventT,
    TextEvent,
    ToolResultEvent,
    ToolStartEvent,
    UsageEvent,
)
from xdsh.core.runner import ReasoningEffort
from xdsh.ops.soak import (
    MINIMUM_SOAK_SECONDS,
    SoakConfig,
    main,
    read_soak_status,
    run_soak,
    soak_health,
)


def _config(root: Path, **overrides: object) -> SoakConfig:
    values: dict[str, object] = {
        "root": root,
        "model": "qwen-3.8-27b-draft-mtp",
        "required_model": "qwen-3.8-27b-draft-mtp",
        "runtime_command": ("/opt/dsh-jsonrpc",),
        "duration_seconds": MINIMUM_SOAK_SECONDS,
        "cycle_interval_seconds": 3_600,
        "cancel_every_cycles": 0,
    }
    values.update(overrides)
    return SoakConfig(**values)  # type: ignore[arg-type]


def test_soak_requires_at_least_ten_hours_and_the_selected_local_model(
    tmp_path: Path,
) -> None:
    assert MINIMUM_SOAK_SECONDS == 36_000

    with pytest.raises(ValueError, match="at least 10 hours"):
        _config(tmp_path / "short", duration_seconds=35_999)

    with pytest.raises(ValueError, match="required local model"):
        _config(tmp_path / "wrong-model", model="ark-code-latest")


class _FakeClock:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value

    async def sleep(self, seconds: float) -> None:
        self.value += seconds


class _CompliantRunner:
    def __init__(self) -> None:
        self.closed = False
        self.cancel_waiters: dict[str, asyncio.Event] = {}
        self.resets: list[str] = []
        self.anchors: dict[str, str] = {}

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
        del cwd, model, reasoning_effort, fallback, system_prompt, resume_context
        if "sleep 30" in task:
            waiter = self.cancel_waiters.setdefault(session_id, asyncio.Event())
            yield ToolStartEvent(
                session_id=session_id,
                call_id="cancel-bash",
                name="bash",
            )
            await waiter.wait()
            yield FinishEvent(session_id=session_id, reason="cancelled", cancelled=True)
            return
        seed = re.search(r'Remember the opaque anchor "([A-Z0-9_]+)"', task)
        if seed is not None:
            self.anchors[session_id] = seed.group(1)
        exact = re.findall(r'Reply with exactly "([A-Z0-9_]+)"', task)
        if exact:
            marker = exact[-1]
        elif "What opaque anchor did I ask you to remember?" in task:
            marker = self.anchors.get(session_id, "MISSING")
        else:
            raise AssertionError("unexpected soak prompt")
        if "four independent files" in task:
            for index in range(4):
                yield ToolStartEvent(
                    session_id=session_id,
                    call_id=f"read-{index}",
                    name="read",
                )
            for index in range(4):
                yield ToolResultEvent(
                    session_id=session_id,
                    call_id=f"read-{index}",
                    name="read",
                )
        yield TextEvent(session_id=session_id, text=marker)
        yield UsageEvent(session_id=session_id, input_tokens=100, output_tokens=20)
        yield FinishEvent(session_id=session_id, reason="completed", final_text=marker)

    async def cancel(self, session_id: str) -> bool:
        waiter = self.cancel_waiters.get(session_id)
        if waiter is not None:
            waiter.set()
        return True

    async def reset(self, session_id: str) -> None:
        self.anchors.pop(session_id, None)
        self.resets.append(session_id)

    async def close(self) -> None:
        self.closed = True


class _FailingRunner(_CompliantRunner):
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
        yield TextEvent(session_id=session_id, text="partial private output")
        yield ErrorEvent(
            session_id=session_id,
            code="UPSTREAM_FAILURE",
            message="token=must-not-persist",
        )
        yield FinishEvent(session_id=session_id, reason="error")


class _InterruptingRunner(_CompliantRunner):
    def __init__(self, *, after_calls: int) -> None:
        super().__init__()
        self.after_calls = after_calls
        self.calls = 0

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
        self.calls += 1
        if self.calls > self.after_calls:
            raise RuntimeError("simulated process loss")
        async for event in super().run(
            task,
            session_id=session_id,
            cwd=cwd,
            model=model,
            reasoning_effort=reasoning_effort,
            fallback=fallback,
            system_prompt=system_prompt,
            resume_context=resume_context,
        ):
            yield event


class _MemoryCheckingRunner(_CompliantRunner):
    def __init__(self) -> None:
        super().__init__()
        self.anchors: dict[str, str] = {}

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
        if "four independent files" in task:
            async for event in super().run(
                task,
                session_id=session_id,
                cwd=cwd,
                model=model,
                reasoning_effort=reasoning_effort,
                fallback=fallback,
                system_prompt=system_prompt,
                resume_context=resume_context,
            ):
                yield event
            return
        seed = re.search(r'Remember the opaque anchor "([A-Z0-9_]+)"', task)
        if seed is not None:
            self.anchors[session_id] = seed.group(1)
            answer = "STORED"
        elif "What opaque anchor did I ask you to remember?" in task:
            answer = self.anchors.get(session_id, "MISSING")
        else:
            answer = "UNSUPPORTED"
        yield TextEvent(session_id=session_id, text=answer)
        yield UsageEvent(session_id=session_id, input_tokens=100, output_tokens=20)
        yield FinishEvent(session_id=session_id, reason="completed", final_text=answer)

    async def reset(self, session_id: str) -> None:
        self.anchors.pop(session_id, None)
        await super().reset(session_id)


@pytest.mark.asyncio
async def test_soak_runs_for_ten_active_hours_and_persists_content_free_evidence(
    tmp_path: Path,
) -> None:
    clock = _FakeClock()
    runner = _CompliantRunner()
    root = tmp_path / "soak"

    result = await run_soak(
        _config(root),
        runner=runner,
        clock=clock,
        sleep=clock.sleep,
    )

    assert result["status"] == "passed"
    assert result["active_seconds"] == 36_000
    assert result["cycles_completed"] == 10
    assert result["cases_total"] == 20
    assert result["cases_failed"] == 0
    assert result["max_parallel_tools_observed"] == 4
    assert result["model"] == "qwen-3.8-27b-draft-mtp"
    assert read_soak_status(root) == result
    assert runner.closed is True

    serialized = json.dumps(result, sort_keys=True)
    assert "Use the read tool" not in serialized
    assert "four independent files" not in serialized
    assert stat.S_IMODE((root / "state.json").stat().st_mode) == 0o600
    assert stat.S_IMODE(root.stat().st_mode) == 0o700


@pytest.mark.asyncio
async def test_soak_stops_repeated_failures_and_retains_safe_partial_report(
    tmp_path: Path,
) -> None:
    clock = _FakeClock()
    runner = _FailingRunner()
    root = tmp_path / "failed-soak"

    result = await run_soak(
        _config(root),
        runner=runner,
        clock=clock,
        sleep=clock.sleep,
    )

    assert result["status"] == "failed"
    assert result["stop_reason"] == "consecutive_failures"
    assert result["cycles_completed"] == 3
    assert result["cases_total"] == 6
    assert result["cases_failed"] == 6
    assert result["active_seconds"] == 7_200
    assert result["error_codes"] == {"UPSTREAM_FAILURE": 6}
    assert (root / "summary.json").is_file()
    persisted = (root / "state.json").read_text(encoding="utf-8")
    assert "must-not-persist" not in persisted
    assert "partial private output" not in persisted


@pytest.mark.asyncio
async def test_soak_resumes_interrupted_active_time_without_counting_downtime(
    tmp_path: Path,
) -> None:
    clock = _FakeClock()
    root = tmp_path / "resumable-soak"
    config = _config(root, resume=True)
    first_runner = _InterruptingRunner(after_calls=4)

    with pytest.raises(RuntimeError, match="simulated process loss"):
        await run_soak(
            config,
            runner=first_runner,
            clock=clock,
            sleep=clock.sleep,
        )
    interrupted = read_soak_status(root)
    assert interrupted["status"] == "interrupted"
    assert interrupted["active_seconds"] == 7_200
    assert interrupted["cycles_completed"] == 2

    # Downtime advances neither the injected monotonic clock nor active time.
    resumed = await run_soak(
        config,
        runner=_CompliantRunner(),
        clock=clock,
        sleep=clock.sleep,
    )

    assert resumed["status"] == "passed"
    assert resumed["active_seconds"] == 36_000
    assert resumed["cycles_completed"] == 10
    assert resumed["invocations"] == 2
    assert resumed["run_id"] == interrupted["run_id"]


@pytest.mark.asyncio
async def test_soak_exercises_planned_cancellation_without_counting_it_as_failure(
    tmp_path: Path,
) -> None:
    clock = _FakeClock()

    result = await run_soak(
        _config(tmp_path / "cancel-soak", cancel_every_cycles=2),
        runner=_CompliantRunner(),
        clock=clock,
        sleep=clock.sleep,
    )

    assert result["status"] == "passed"
    assert result["planned_cancellations"] == 5
    assert result["cases_total"] == 20
    assert result["cases_failed"] == 0
    assert result["finish_reasons"] == {"cancelled": 5, "completed": 15}


def test_soak_health_reports_running_fresh_and_stale_states(tmp_path: Path) -> None:
    root = tmp_path / "health"
    root.mkdir()
    (root / "state.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "suite": "xdsh-local-llm-soak",
                "status": "running",
                "updated_at_epoch": 1_000.0,
            }
        ),
        encoding="utf-8",
    )

    fresh = soak_health(root, max_age_seconds=120, now=1_060.0)
    stale = soak_health(root, max_age_seconds=120, now=1_121.0)

    assert fresh == {"healthy": True, "status": "running", "age_seconds": 60.0}
    assert stale == {"healthy": False, "status": "running", "age_seconds": 121.0}


def test_soak_status_cli_returns_only_liveness_metadata(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "status-cli"
    root.mkdir()
    (root / "state.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "suite": "xdsh-local-llm-soak",
                "status": "running",
                "updated_at_epoch": time.time(),
            }
        ),
        encoding="utf-8",
    )

    exit_code = main(["status", "--root", str(root), "--max-age-seconds", "120"])

    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["healthy"] is True
    assert output["status"] == "running"
    assert set(output) == {"healthy", "status", "age_seconds"}


@pytest.mark.asyncio
async def test_soak_retires_old_session_generations_to_bound_runtime_resources(
    tmp_path: Path,
) -> None:
    clock = _FakeClock()
    runner = _CompliantRunner()

    result = await run_soak(
        _config(
            tmp_path / "rotating-soak",
            session_rotation_cycles=2,
            cancel_every_cycles=0,
        ),
        runner=runner,
        clock=clock,
        sleep=clock.sleep,
    )

    assert result["status"] == "passed"
    assert len(runner.resets) == 8
    assert all(session.startswith(("soak-answer-", "soak-read-")) for session in runner.resets)


@pytest.mark.asyncio
async def test_soak_proves_multi_turn_memory_within_each_rotated_session(
    tmp_path: Path,
) -> None:
    clock = _FakeClock()

    result = await run_soak(
        _config(
            tmp_path / "memory-soak",
            session_rotation_cycles=2,
            cancel_every_cycles=0,
        ),
        runner=_MemoryCheckingRunner(),
        clock=clock,
        sleep=clock.sleep,
    )

    assert result["status"] == "passed"
    assert result["cases_passed"] == 20
