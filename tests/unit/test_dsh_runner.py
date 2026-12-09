from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import cast

import pytest

from xdsh.core.errors import (
    RunnerClosedError,
    RunnerConfigurationError,
    SessionBusyError,
    SessionConfigurationError,
)
from xdsh.core.events import (
    ErrorEvent,
    FinishEvent,
    JsonValue,
    QuestionRequestEvent,
    RetryEvent,
    RunnerEventT,
    RuntimeEvent,
    TextEvent,
    ToolStartEvent,
)
from xdsh.core.models import ModelAvailability, ModelRouteHealth
from xdsh.core.runner import ReasoningEffort
from xdsh.runners.dsh import DshRunner, DshRunnerConfig
from xdsh.runners.sdk import (
    DshRuntimeInitializationError,
    Harness,
    HarnessLaunch,
    HarnessRunResult,
)


async def test_hitl_question_roundtrip_reaches_the_harness(tmp_path: Path) -> None:
    import types

    seen: dict[str, object] = {}

    class Request:
        def __init__(self) -> None:
            self.questions = [{"id": "q1", "question": "Pick one"}]

    class HitlHarness:
        def __init__(self, launch: HarnessLaunch) -> None:
            self.launch = launch

        def run(
            self,
            input: str,
            *,
            session_id: str,
            on_notification: object = None,
        ) -> object:
            del input, on_notification
            handler = self.launch.user_question_handler
            assert handler is not None
            seen["answer"] = handler(Request(), None)
            return types.SimpleNamespace(
                session_id=session_id,
                final_response=json.dumps(seen["answer"]),
                finish_reason="completed",
                events=[],
            )

        def close(self) -> None:
            return None

    config = replace(
        _config(tmp_path),
        hitl_enabled=True,
        hitl_timeout_seconds=10.0,
    )
    runner = DshRunner(config, harness_factory=HitlHarness)
    events = []
    async for event in runner.run("ask", session_id="hitl-session", cwd=tmp_path):
        events.append(event)
        if isinstance(event, QuestionRequestEvent):
            assert event.questions[0]["id"] == "q1"
            assert runner.respond_hitl(
                event.request_id,
                {"answers": [{"id": "q1", "selected": ["A"]}]},
            )

    finishes = [event for event in events if isinstance(event, FinishEvent)]
    assert finishes[-1].reason == "completed"
    assert seen["answer"] == {"answers": [{"id": "q1", "selected": ["A"]}]}


async def test_runtime_initialization_failure_is_not_sdk_incompatibility(
    tmp_path: Path,
) -> None:
    def factory(launch: HarnessLaunch) -> Harness:
        raise DshRuntimeInitializationError('Initialization failed')

    runner = DshRunner(_config(tmp_path), harness_factory=factory)
    try:
        events = [event async for event in runner.run(
            'test', session_id='startup-failure', cwd=tmp_path,
        )]
        assert [event.code for event in events if isinstance(event, ErrorEvent)] == [
            'DSH_RUNTIME_INITIALIZATION_FAILED',
        ]
        assert isinstance(events[-1], FinishEvent)
        assert events[-1].reason == 'error'
    finally:
        await runner.close()


@dataclass(frozen=True, slots=True)
class Notification:
    method: str
    payload: dict[str, object]


@dataclass(slots=True)
class Result(HarnessRunResult):
    session_id: str
    final_response: str
    finish_reason: str | None
    events: list[dict[str, JsonValue]] = field(default_factory=list)


class FakeHarness:
    def __init__(self, launch: HarnessLaunch) -> None:
        self.launch = launch
        self.calls: list[tuple[str, str]] = []
        self.closed = False

    def run(
        self,
        input: str,
        *,
        session_id: str,
        on_notification: Callable[[object], None] | None = None,
    ) -> Result:
        self.calls.append((input, session_id))
        if on_notification is not None:
            on_notification(
                Notification(
                    method="session.event",
                    payload={
                        "sessionId": session_id,
                        "event": {
                            "type": "assistant/chunk",
                            "seq": 1,
                            "data": {"chunk": {"type": "text-delta", "text": input}},
                        },
                    },
                )
            )
            on_notification(
                Notification(
                    method="session.event",
                    payload={
                        "sessionId": session_id,
                        "event": {
                            "type": "turn/end",
                            "seq": 2,
                            "data": {"reason": {"kind": "completed"}},
                        },
                    },
                )
            )
        return Result(session_id, input, "completed")

    def close(self) -> None:
        self.closed = True


class ResultOnlyHarness(FakeHarness):
    """Future SDK shape that returns events but does not accept callbacks."""

    def run(
        self,
        input: str,
        *,
        session_id: str,
        on_notification: Callable[[object], None] | None = None,
    ) -> Result:
        del on_notification
        self.calls.append((input, session_id))
        return Result(
            session_id,
            "result-only answer",
            "completed",
            events=[
                {
                    "type": "assistant/chunk",
                    "data": {"chunk": {"type": "text-delta", "text": "from result"}},
                },
                {
                    "type": "turn/end",
                    "data": {"reason": {"kind": "completed"}},
                },
            ],
        )


class BlockingHarness(FakeHarness):
    def __init__(self, launch: HarnessLaunch) -> None:
        super().__init__(launch)
        self.entered = threading.Event()
        self.release = threading.Event()

    def run(
        self,
        input: str,
        *,
        session_id: str,
        on_notification: Callable[[object], None] | None = None,
    ) -> Result:
        self.calls.append((input, session_id))
        if on_notification is not None:
            on_notification(
                Notification(
                    method="session.event",
                    payload={
                        "sessionId": session_id,
                        "event": {
                            "type": "tool/call",
                            "data": {
                                "callId": "blocking-call",
                                "name": "bash",
                                "arguments": '{"command":"sleep 30"}',
                            },
                        },
                    },
                )
            )
        self.entered.set()
        self.release.wait(timeout=5.0)
        if self.closed:
            raise RuntimeError("transport closed")
        return Result(session_id, "late", "completed")

    def close(self) -> None:
        self.closed = True
        self.release.set()


class LateNotificationHarness(FakeHarness):
    """Emit a notification after close() to exercise cancellation isolation."""

    def __init__(self, launch: HarnessLaunch) -> None:
        super().__init__(launch)
        self.entered = threading.Event()
        self.release = threading.Event()

    def run(
        self,
        input: str,
        *,
        session_id: str,
        on_notification: Callable[[object], None] | None = None,
    ) -> Result:
        self.calls.append((input, session_id))
        if on_notification is not None:
            on_notification(
                Notification(
                    method="session.event",
                    payload={
                        "sessionId": session_id,
                        "event": {
                            "type": "tool/call",
                            "seq": 1,
                            "data": {"callId": "before-close", "name": "read"},
                        },
                    },
                )
            )
        self.entered.set()
        self.release.wait(timeout=5.0)
        if on_notification is not None:
            on_notification(
                Notification(
                    method="session.event",
                    payload={
                        "sessionId": session_id,
                        "event": {
                            "type": "assistant/chunk",
                            "seq": 2,
                            "data": {"chunk": {"type": "text-delta", "text": "late"}},
                        },
                    },
                )
            )
        return Result(session_id, "late", "completed")

    def close(self) -> None:
        self.closed = True
        self.release.set()


class DelayedFirstEventHarness(FakeHarness):
    """A healthy runtime whose model takes longer than process startup to answer."""

    def run(
        self,
        input: str,
        *,
        session_id: str,
        on_notification: Callable[[object], None] | None = None,
    ) -> Result:
        time.sleep(0.1)
        return super().run(
            input,
            session_id=session_id,
            on_notification=on_notification,
        )


class RecoveredTurnHarness(FakeHarness):
    def run(
        self,
        input: str,
        *,
        session_id: str,
        on_notification: Callable[[object], None] | None = None,
    ) -> Result:
        self.calls.append((input, session_id))
        if on_notification is not None:
            on_notification(
                Notification(
                    method="session.event",
                    payload={
                        "sessionId": session_id,
                        "event": {
                            "type": "turn/end",
                            "seq": 1,
                            "data": {
                                "reason": {
                                    "kind": "error",
                                    "error": {"message": "transient provider failure"},
                                }
                            },
                        },
                    },
                )
            )
            on_notification(
                Notification(
                    method="session.event",
                    payload={
                        "sessionId": session_id,
                        "event": {
                            "type": "turn/end",
                            "seq": 2,
                            "data": {"reason": {"kind": "completed"}},
                        },
                    },
                )
            )
        return Result(session_id, "XDSH-SMOKE-ONE-8274", "completed")


class FailedTurnHarness(FakeHarness):
    def run(
        self,
        input: str,
        *,
        session_id: str,
        on_notification: Callable[[object], None] | None = None,
    ) -> Result:
        self.calls.append((input, session_id))
        if on_notification is not None:
            on_notification(
                Notification(
                    method="session.event",
                    payload={
                        "sessionId": session_id,
                        "event": {
                            "type": "turn/end",
                            "seq": 1,
                            "data": {
                                "reason": {
                                    "kind": "error",
                                    "error": {"message": "terminal provider failure"},
                                }
                            },
                        },
                    },
                )
            )
        return Result(session_id, "", "error")


class SecretFailureHarness(FakeHarness):
    def run(
        self,
        input: str,
        *,
        session_id: str,
        on_notification: Callable[[object], None] | None = None,
    ) -> Result:
        del input, session_id, on_notification
        raise RuntimeError(
            'provider body {"api_key":"secret-value"}\x00 '
            "https://alice:password@example.test/"
        )


class Factory:
    def __init__(self, harness_type: type[FakeHarness] = FakeHarness) -> None:
        self.harness_type = harness_type
        self.launches: list[HarnessLaunch] = []
        self.harnesses: list[FakeHarness] = []
        self.created = asyncio.Event()

    def __call__(self, launch: HarnessLaunch) -> FakeHarness:
        self.launches.append(launch)
        harness = self.harness_type(launch)
        self.harnesses.append(harness)
        self.created.set()
        return harness


class SlowFirstConstructionFactory(Factory):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def __call__(self, launch: HarnessLaunch) -> FakeHarness:
        self.calls += 1
        self.launches.append(launch)
        if self.calls == 1:
            time.sleep(0.1)
        harness = FakeHarness(launch)
        self.harnesses.append(harness)
        self.created.set()
        return harness


@pytest.fixture(autouse=True)
def gateway_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4000")
    monkeypatch.setenv("XDSH_LITELLM_API_KEY", "unit-test-placeholder")
    async def verified_route(self: object, model: str) -> None:
        return None
    monkeypatch.setattr("xdsh.core.models.LiteLlmRouteVerifier.check", verified_route)


async def test_route_substitution_is_rejected_before_runtime_or_tools(tmp_path: Path) -> None:
    class Verifier:
        async def check(self, model: str) -> ModelRouteHealth:
            return ModelRouteHealth(
                model, ModelAvailability.UNAVAILABLE, "unconfigured_wildcard_route",
            )
    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory, route_verifier=Verifier())
    events = [event async for event in runner.run(
        "perform a task", session_id="route-check", cwd=tmp_path,
    )]
    assert not factory.harnesses
    assert isinstance(events[0], ErrorEvent)
    assert events[0].code == "MODEL_ROUTE_UNVERIFIED"
    assert isinstance(events[-1], FinishEvent)
    assert events[-1].reason == "route_unavailable"
    assert not (tmp_path / "dsh-home").exists()
    await runner.close()


def test_session_log_detection_recognizes_v4_compressed_logs(tmp_path: Path) -> None:
    runner = DshRunner(_config(tmp_path), harness_factory=Factory())
    session_dir = (
        tmp_path / "dsh-home/sessions/--workspace--/internal-session"
    )
    session_dir.mkdir(parents=True)
    assert not runner._session_log_exists("internal-session")
    (session_dir / "session.v4.jsonl.zstd").write_bytes(b"log")
    assert runner._session_log_exists("internal-session")


def _config(tmp_path: Path) -> DshRunnerConfig:
    return DshRunnerConfig(
        dsh_home=tmp_path / "dsh-home",
        model="test-model",
        runtime_command=("node", "packaged-bin.js"),
    )


def test_default_cold_start_window_tolerates_slow_healthy_rc2_startup(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)

    assert config.cold_start_timeout_seconds == 90.0
    assert config.cold_start_retries == 1
    assert config.max_parallel_tool_calls == 4
    assert config.stream_idle_timeout_seconds == 330.0
    assert config.auto_compaction_threshold_ratio == 0.50
    assert config.auto_compaction_retain_ratio == 0.08
    assert config.auto_compaction_threshold_tokens == 64_000


def test_stream_idle_timeout_is_bounded(tmp_path: Path) -> None:
    for invalid in (29.9, 3_600.1, float("inf"), float("nan")):
        with pytest.raises(RunnerConfigurationError, match="stream_idle_timeout_seconds"):
            DshRunnerConfig(
                dsh_home=tmp_path / "dsh-home",
                model="test-model",
                runtime_command=("node", "packaged-bin.js"),
                stream_idle_timeout_seconds=invalid,
            )


async def _collect(
    runner: DshRunner,
    session_id: str,
    cwd: Path,
    reasoning_effort: ReasoningEffort = "off",
) -> list[RunnerEventT]:
    return [
        event
        async for event in runner.run(
            "hello",
            session_id=session_id,
            cwd=cwd,
            reasoning_effort=reasoning_effort,
        )
    ]


async def test_evidence_gate_reaches_runtime_without_restarting_session(tmp_path: Path) -> None:
    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory)
    try:
        for task in ("解释 JSON 字段", "hello"):
            _ = [event async for event in runner.run(task, session_id="evidence", cwd=tmp_path)]
        assert len(factory.harnesses) == 1
        first, second = factory.harnesses[0].calls
        assert "naming convention is not a field definition" in first[0]
        assert second[0] == "hello"
    finally:
        await runner.close()


def test_native_retry_policy_recovers_only_transient_model_steps(tmp_path: Path) -> None:
    policy = _config(tmp_path).cordis.read_text()
    assert "retryableCodes: [RATE_LIMIT, TIMEOUT, TRANSPORT, SERVER, EMPTY_RESPONSE]" in policy
    assert "mode: normal" in policy
    assert "AUTH" not in policy and "INVALID_REQUEST" not in policy


async def test_reuses_one_runtime_and_stable_internal_session(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    first = await _collect(runner, "product-session", workspace)
    second = await _collect(runner, "product-session", workspace)
    await runner.close()

    assert len(factory.harnesses) == 1
    assert [call[1] for call in factory.harnesses[0].calls] == [
        "product-session",
        "product-session",
    ]
    assert isinstance(first[0], RuntimeEvent)
    assert isinstance(first[1], TextEvent)
    assert isinstance(first[-1], FinishEvent)
    assert isinstance(second[-1], FinishEvent)
    marker = first[0].runtime_generation
    assert marker is not None
    assert all(event.runtime_generation == marker for event in (*first, *second))
    assert factory.launches[0].dsh_home == (tmp_path / "dsh-home").resolve()
    assert factory.harnesses[0].closed is True
    assert runner.capabilities.protocol == "sdk-jsonrpc-stdio"
    # The legacy demo argv carries no official 0.2 package metadata, so the
    # capability label stays honest instead of claiming a version.
    assert runner.capabilities.runtime_package == "unknown"
    assert "goal" in runner.capabilities.unsupported_native
    assert "prompt" in runner.capabilities.native
    assert "automatic_compaction" in runner.capabilities.native
    assert factory.launches[0].auto_compaction_threshold_ratio == pytest.approx(
        64_000 / 262_144
    )
    assert factory.launches[0].auto_compaction_retain_ratio == 0.08
    assert factory.launches[0].auto_compaction_threshold_tokens == 64_000
    assert factory.launches[0].max_parallel_tool_calls == 4
    skill = tmp_path / "dsh-home" / "skills" / "xdsh-bounded-investigation" / "SKILL.md"
    assert "name: xdsh-bounded-investigation" in skill.read_text(encoding="utf-8")


async def test_close_at_finish_clears_worker_before_next_session_segment(tmp_path: Path) -> None:
    from xdsh.core.runner import close_event_stream

    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory)
    stream = runner.run("first", session_id="repair", cwd=tmp_path)
    try:
        while not isinstance(await anext(stream), FinishEvent):
            pass
        await close_event_stream(stream)
        # Do not wait for GC: a late old finalizer can clear the next worker.
        assert runner._runtimes["repair"].worker is None
        second = await _collect(runner, "repair", tmp_path)
        assert isinstance(second[-1], FinishEvent) and second[-1].reason == "completed"
        assert len(factory.harnesses) == 1
    finally:
        await close_event_stream(stream)
        await runner.close()


async def test_runtime_generation_is_host_owned_and_advances_after_reset(
    tmp_path: Path,
) -> None:
    runner = DshRunner(_config(tmp_path), harness_factory=Factory())
    first = await runner.runtime_generation("generation-session")
    assert len(first) == 34
    assert first.endswith(":0")
    assert await runner.runtime_generation("generation-session") == first

    await runner.reset("generation-session")
    after_reset = await runner.runtime_generation("generation-session")
    assert after_reset != first
    assert after_reset.endswith(":1")
    await runner.close()

    restarted = DshRunner(_config(tmp_path), harness_factory=Factory())
    try:
        after_restart = await restarted.runtime_generation("generation-session")
        assert after_restart.endswith(":1")
        assert after_restart != after_reset
    finally:
        await restarted.close()


async def test_event_generation_changes_on_reset_restart_and_logless_reload(
    tmp_path: Path,
) -> None:
    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory)
    try:
        first = await _collect(runner, "event-generation", tmp_path)
        first_marker = first[0].runtime_generation
        assert first_marker is not None
        assert await runner.runtime_generation("event-generation") == first_marker

        # FakeHarness writes no log, but DSH 0.2 persists logs asynchronously,
        # so a replaced runtime is always fenced with a fresh internal ID.
        reloaded = await _collect(runner, "event-generation", tmp_path, "medium")
        reload_marker = reloaded[0].runtime_generation
        assert reload_marker is not None and reload_marker != first_marker
        assert factory.harnesses[0].calls[0][1] != factory.harnesses[1].calls[0][1]
        assert all(event.runtime_generation == reload_marker for event in reloaded)
        assert await runner.runtime_generation("event-generation") == reload_marker

        await runner.reset("event-generation")
        reset_events = await _collect(runner, "event-generation", tmp_path)
        reset_marker = reset_events[0].runtime_generation
        assert reset_marker is not None and reset_marker not in {first_marker, reload_marker}
        assert all(event.runtime_generation == reset_marker for event in reset_events)
    finally:
        await runner.close()

    restarted = DshRunner(_config(tmp_path), harness_factory=Factory())
    try:
        events = await _collect(restarted, "event-generation", tmp_path)
        restart_marker = events[0].runtime_generation
        assert restart_marker is not None and restart_marker != reset_marker
        assert all(event.runtime_generation == restart_marker for event in events)
    finally:
        await restarted.close()


async def test_independent_profile_plugin_change_reloads_runtime_on_next_turn(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory()
    config = DshRunnerConfig(
        dsh_home=tmp_path / "dsh-home",
        model="test-model",
        runtime_command=("dsh", "--profile", "sdk"),
    )
    runner = DshRunner(config, harness_factory=factory)

    await _collect(runner, "plugin-refresh", workspace)
    profile = tmp_path / "dsh-home" / "profiles" / "sdk"
    profile.mkdir(parents=True)
    (profile / "package.json").write_text(
        json.dumps(
            {
                "name": "dsh-profile-sdk",
                "dependencies": {"@acme/dsh-tool-a": "1.0.0"},
                "dsh": {"profile": {"bundles": ["@acme/dsh-tool-a"]}},
            }
        ),
        encoding="utf-8",
    )
    await _collect(runner, "plugin-refresh", workspace)
    await runner.close()

    assert len(factory.harnesses) == 2
    assert factory.harnesses[0].closed is True
    assert factory.harnesses[1].closed is True
    assert factory.launches[1].runtime_command == ("dsh", "--profile", "sdk")


async def test_replays_result_events_when_future_sdk_omits_callback_notifications(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory(ResultOnlyHarness)
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    events = await _collect(runner, "result-only", workspace)
    await runner.close()

    text_events = [event for event in events if isinstance(event, TextEvent)]
    finishes = [event for event in events if isinstance(event, FinishEvent)]
    assert [event.text for event in text_events] == ["from result"]
    assert len(finishes) == 1
    assert finishes[0].final_text == "result-only answer"


@pytest.mark.parametrize("task", [
    "hello", "この製品の発売日を調べて",
    "ابحث عن تاريخ إصدار هذا المنتج", "Busca la fecha de lanzamiento",
])
async def test_runner_appends_direct_execution_policy_to_custom_prompt(
    tmp_path: Path, task: str,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    _ = [
        event
        async for event in runner.run(
            task,
            session_id="policy-session",
            cwd=workspace,
            system_prompt="Custom operator instructions.",
        )
    ]
    await runner.close()

    prompt = factory.launches[0].system_prompt
    assert prompt.startswith("Custom operator instructions.")
    assert "shortest safe path" in prompt
    assert prompt.count("Execution policy:") == 1
    assert "Official sources first, then other sources." in prompt
    assert "at most one primary procedural" in prompt
    assert prompt.count("Optional Skill routing policy:") == 1


async def test_builtin_skill_never_overwrites_an_existing_user_copy(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    skill = tmp_path / "dsh-home" / "skills" / "xdsh-bounded-investigation" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("user-owned skill\n", encoding="utf-8")
    runner = DshRunner(_config(tmp_path), harness_factory=Factory())

    with pytest.raises(RunnerConfigurationError, match="user-owned conflicts"):
        await _collect(runner, "product-session", workspace)
    await runner.close()

    assert skill.read_text(encoding="utf-8") == "user-owned skill\n"


async def test_resume_context_is_injected_only_into_a_cold_runtime(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    async def run_once() -> None:
        _ = [
            event
            async for event in runner.run(
                "current request",
                session_id="resume-session",
                cwd=workspace,
                resume_context="bounded historical context",
            )
        ]

    await run_once()
    await run_once()
    await runner.reset("resume-session")
    await run_once()
    await runner.close()

    first_input = factory.harnesses[0].calls[0][0]
    warm_input = factory.harnesses[0].calls[1][0]
    reset_input = factory.harnesses[1].calls[0][0]
    assert "bounded historical context" in first_input
    assert first_input.endswith("Current user request:\ncurrent request")
    assert warm_input == "current request"
    assert "bounded historical context" in reset_input


async def test_slow_first_model_event_does_not_restart_healthy_runtime(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory(DelayedFirstEventHarness)
    config = DshRunnerConfig(
        dsh_home=tmp_path / "dsh-home",
        model="test-model",
        runtime_command=("node", "packaged-bin.js"),
        cold_start_timeout_seconds=0.05,
        cold_start_retries=1,
    )
    runner = DshRunner(config, harness_factory=factory)

    stream = runner.run(
        "hello",
        session_id="slow-model",
        cwd=workspace,
    )
    first = await asyncio.wait_for(anext(stream), timeout=0.2)
    events = [first, *[event async for event in stream]]
    await runner.close()

    assert len(factory.harnesses) == 1
    assert isinstance(first, RuntimeEvent)
    retries = [event for event in events if isinstance(event, RetryEvent)]
    runtime_events = [event for event in events if isinstance(event, RuntimeEvent)]
    assert retries == []
    assert len(runtime_events) == 1
    assert runtime_events[0].cold is True
    assert runtime_events[0].attempt == 1
    assert isinstance(events[-1], FinishEvent)
    assert events[-1].reason == "completed"


async def test_cold_runtime_construction_timeout_retries_once(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = SlowFirstConstructionFactory()
    config = DshRunnerConfig(
        dsh_home=tmp_path / "dsh-home",
        model="test-model",
        runtime_command=("node", "packaged-bin.js"),
        cold_start_timeout_seconds=0.05,
        cold_start_retries=1,
    )
    runner = DshRunner(config, harness_factory=factory)

    events = await asyncio.wait_for(
        _collect(runner, "cold-recovery", workspace),
        timeout=2.0,
    )
    await runner.close()

    assert factory.calls == 2
    retries = [event for event in events if isinstance(event, RetryEvent)]
    runtime_events = [event for event in events if isinstance(event, RuntimeEvent)]
    assert len(retries) == 1
    assert retries[0].provider == "dsh-cold-start"
    assert len(runtime_events) == 1
    assert runtime_events[0].attempt == 2
    assert isinstance(events[-1], FinishEvent)
    assert events[-1].reason == "completed"


async def test_reasoning_effort_is_launch_scoped_and_restarts_the_runtime(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    await _collect(runner, "reasoning-session", workspace, "low")
    await _collect(runner, "reasoning-session", workspace, "low")
    persisted = (
        tmp_path / "dsh-home" / "sessions" / "--workspace--" / "reasoning-session" / "session.jsonl"
    )
    persisted.parent.mkdir(parents=True)
    persisted.write_text('{"type":"session"}\n', encoding="utf-8")
    await _collect(runner, "reasoning-session", workspace, "high")
    await runner.close()

    assert [launch.reasoning_effort for launch in factory.launches] == ["low", "high"]
    assert factory.harnesses[0].closed is True
    assert factory.harnesses[1].calls[0][1] == "reasoning-session--xdsh-reset-1"


async def test_rejects_unknown_reasoning_effort(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runner = DshRunner(_config(tmp_path), harness_factory=Factory())

    with pytest.raises(RunnerConfigurationError, match="reasoning_effort"):
        await _collect(
            runner,
            "reasoning-session",
            workspace,
            cast(ReasoningEffort, "turbo"),
        )
    await runner.close()


async def test_suppresses_transient_turn_error_when_sdk_finishes_completed(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runner = DshRunner(_config(tmp_path), harness_factory=Factory(RecoveredTurnHarness))

    events = await _collect(runner, "recovered-turn", workspace)
    await runner.close()

    assert not any(isinstance(event, ErrorEvent) for event in events)
    assert isinstance(events[-1], FinishEvent)
    assert events[-1].reason == "completed"
    assert events[-1].final_text == "XDSH-SMOKE-ONE-8274"


async def test_emits_only_the_final_turn_error_when_sdk_finishes_with_error(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runner = DshRunner(_config(tmp_path), harness_factory=Factory(FailedTurnHarness))

    events = await _collect(runner, "failed-turn", workspace)
    await runner.close()

    errors = [event for event in events if isinstance(event, ErrorEvent)]
    assert len(errors) == 1
    assert errors[0].code == "DSH_TURN_ERROR"
    assert isinstance(events[-1], FinishEvent)
    assert events[-1].reason == "error"


async def test_runner_exception_event_redacts_provider_body_credentials(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runner = DshRunner(_config(tmp_path), harness_factory=Factory(SecretFailureHarness))

    events = await _collect(runner, "secret-failure", workspace)
    await runner.close()

    error = next(event for event in events if isinstance(event, ErrorEvent))
    assert error.code == "RuntimeError"
    assert "secret-value" not in error.message
    assert "password" not in error.message
    assert "\x00" not in error.message
    assert "[REDACTED]" in error.message


async def test_cancel_closes_only_active_session_and_emits_cancelled_finish(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory(BlockingHarness)
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    task = asyncio.create_task(_collect(runner, "cancel-me", workspace))
    await asyncio.wait_for(factory.created.wait(), timeout=2.0)
    blocking = factory.harnesses[0]
    assert isinstance(blocking, BlockingHarness)
    assert await asyncio.to_thread(blocking.entered.wait, 2.0)

    assert await runner.cancel("cancel-me") is True
    events = await asyncio.wait_for(task, timeout=2.0)
    await runner.close()

    assert any(isinstance(event, ToolStartEvent) for event in events)
    assert isinstance(events[-1], FinishEvent)
    assert events[-1].cancelled is True
    assert blocking.closed is True


async def test_cancel_discards_notifications_enqueued_after_runtime_close(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory(LateNotificationHarness)
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    task = asyncio.create_task(_collect(runner, "late-events", workspace))
    await asyncio.wait_for(factory.created.wait(), timeout=2.0)
    late = factory.harnesses[0]
    assert isinstance(late, LateNotificationHarness)
    assert await asyncio.to_thread(late.entered.wait, 2.0)

    assert await runner.cancel("late-events") is True
    events = await asyncio.wait_for(task, timeout=2.0)
    await runner.close()

    assert any(isinstance(event, ToolStartEvent) for event in events)
    assert not any(isinstance(event, TextEvent) and event.text == "late" for event in events)
    assert isinstance(events[-1], FinishEvent)
    assert events[-1].cancelled is True


async def test_rejects_a_second_active_turn_for_the_same_session(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory(BlockingHarness)
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    first_task = asyncio.create_task(_collect(runner, "busy", workspace))
    await asyncio.wait_for(factory.created.wait(), timeout=2.0)
    blocking = factory.harnesses[0]
    assert isinstance(blocking, BlockingHarness)
    assert await asyncio.to_thread(blocking.entered.wait, 2.0)

    with pytest.raises(SessionBusyError):
        await _collect(runner, "busy", workspace)
    assert await runner.cancel("busy") is True
    await asyncio.wait_for(first_task, timeout=2.0)
    await runner.close()


async def test_reset_uses_new_durable_internal_session_without_deleting_history(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    await _collect(runner, "reset-me", workspace)
    await runner.reset("reset-me")
    await _collect(runner, "reset-me", workspace)
    await runner.close()

    assert factory.harnesses[0].calls[0][1] == "reset-me"
    assert factory.harnesses[1].calls[0][1] == "reset-me--xdsh-reset-1"
    generation_path = tmp_path / "dsh-home" / "xdsh-session-generations.json"
    assert json.loads(generation_path.read_text(encoding="utf-8")) == {"reset-me": 1}
    assert generation_path.stat().st_mode & 0o777 == 0o600

    resumed_factory = Factory()
    resumed_runner = DshRunner(_config(tmp_path), harness_factory=resumed_factory)
    await _collect(resumed_runner, "reset-me", workspace)
    await resumed_runner.close()
    assert resumed_factory.harnesses[0].calls[0][1] == "reset-me--xdsh-reset-1"


async def test_avoids_persisted_session_id_collision_after_runtime_restart(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    persisted = (
        tmp_path / "dsh-home" / "sessions" / "--workspace--" / "persisted-session" / "session.jsonl"
    )
    persisted.parent.mkdir(parents=True)
    persisted.write_text('{"type":"session"}\n', encoding="utf-8")
    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    await _collect(runner, "persisted-session", workspace)
    await runner.close()

    assert factory.harnesses[0].calls[0][1] == "persisted-session--xdsh-reset-1"
    generation_path = tmp_path / "dsh-home" / "xdsh-session-generations.json"
    assert json.loads(generation_path.read_text(encoding="utf-8")) == {"persisted-session": 1}


async def test_avoids_alpha_compressed_session_id_collision_after_runtime_restart(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    persisted = (
        tmp_path
        / "dsh-home"
        / "sessions"
        / "--workspace--"
        / "compressed-session"
        / "session.jsonl.zstd"
    )
    persisted.parent.mkdir(parents=True)
    persisted.write_bytes(b"compressed-session-placeholder")
    factory = Factory()
    runner = DshRunner(_config(tmp_path), harness_factory=factory)

    await _collect(runner, "compressed-session", workspace)
    await runner.close()

    assert factory.harnesses[0].calls[0][1] == "compressed-session--xdsh-reset-1"
    generation_path = tmp_path / "dsh-home" / "xdsh-session-generations.json"
    assert json.loads(generation_path.read_text(encoding="utf-8")) == {
        "compressed-session": 1
    }


async def test_concurrent_collision_recovery_persists_every_session_generation(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    for session_id in ("persisted-a", "persisted-b"):
        persisted = (
            tmp_path / "dsh-home" / "sessions" / "--workspace--" / session_id / "session.jsonl"
        )
        persisted.parent.mkdir(parents=True, exist_ok=True)
        persisted.write_text('{"type":"session"}\n', encoding="utf-8")
    runner = DshRunner(_config(tmp_path), harness_factory=Factory())
    original_write = runner._write_generations

    def reversed_write(generations: dict[str, int]) -> None:
        if len(generations) == 1:
            time.sleep(0.05)
        original_write(generations)

    runner._write_generations = reversed_write  # type: ignore[method-assign]

    await asyncio.gather(
        _collect(runner, "persisted-a", workspace),
        _collect(runner, "persisted-b", workspace),
    )
    await runner.close()

    generation_path = tmp_path / "dsh-home" / "xdsh-session-generations.json"
    assert json.loads(generation_path.read_text(encoding="utf-8")) == {
        "persisted-a": 1,
        "persisted-b": 1,
    }


async def test_session_cwd_is_stable_until_reset(tmp_path: Path) -> None:
    first_cwd = tmp_path / "first"
    second_cwd = tmp_path / "second"
    first_cwd.mkdir()
    second_cwd.mkdir()
    runner = DshRunner(_config(tmp_path), harness_factory=Factory())

    await _collect(runner, "bound", first_cwd)
    with pytest.raises(SessionConfigurationError):
        await _collect(runner, "bound", second_cwd)
    await runner.reset("bound")
    await _collect(runner, "bound", second_cwd)
    await runner.close()


async def test_rejects_non_loopback_gateway_and_closed_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runner = DshRunner(_config(tmp_path), harness_factory=Factory())
    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://192.0.2.10:4000")
    with pytest.raises(RunnerConfigurationError, match="loopback"):
        await _collect(runner, "unsafe", workspace)

    monkeypatch.setenv(
        "XDSH_LITELLM_BASE_URL",
        "http://user:secret@127.0.0.1:4000/other?target=remote",
    )
    with pytest.raises(RunnerConfigurationError, match="credential-free"):
        await _collect(runner, "unsafe-authority", workspace)

    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4000")
    await runner.close()
    with pytest.raises(RunnerClosedError):
        await _collect(runner, "closed", workspace)


def test_rejects_reserved_or_default_dsh_home(tmp_path: Path) -> None:
    with pytest.raises(RunnerConfigurationError, match="isolated"):
        DshRunnerConfig(dsh_home=tmp_path / ".xclaude" / "dsh", model="model")
    with pytest.raises(RunnerConfigurationError, match="isolated"):
        DshRunnerConfig(dsh_home=tmp_path / ".dsh", model="model")
    with pytest.raises(RunnerConfigurationError, match="isolated"):
        DshRunnerConfig(dsh_home=tmp_path / ".dsh" / "nested", model="model")


async def test_rejects_path_like_session_id(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    runner = DshRunner(_config(tmp_path), harness_factory=Factory())

    with pytest.raises(RunnerConfigurationError, match="session_id"):
        await _collect(runner, "../escape", workspace)
    await runner.close()


async def test_dsh_home_lock_rejects_a_second_runner_process(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    first = DshRunner(_config(tmp_path), harness_factory=Factory())
    second = DshRunner(_config(tmp_path), harness_factory=Factory())

    await _collect(first, "first-owner", workspace)
    with pytest.raises(RunnerConfigurationError, match="another XDSH DSH runner"):
        await _collect(second, "second-owner", workspace)

    await second.close()
    await first.close()

    third = DshRunner(_config(tmp_path), harness_factory=Factory())
    await _collect(third, "third-owner", workspace)
    await third.close()


def test_rejects_empty_runtime_arguments(tmp_path: Path) -> None:
    with pytest.raises(RunnerConfigurationError, match="runtime_command"):
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="model",
            runtime_command=("node", ""),
        )


def test_requires_explicit_runtime_command(tmp_path: Path) -> None:
    with pytest.raises(RunnerConfigurationError, match="explicit runtime_command is required"):
        DshRunnerConfig(dsh_home=tmp_path / "dsh-home", model="model")


@pytest.mark.parametrize("value", [0, 9, True])
def test_rejects_invalid_parallel_tool_limit(tmp_path: Path, value: object) -> None:
    with pytest.raises(RunnerConfigurationError, match="max_parallel_tool_calls"):
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="model",
            runtime_command=("node", "runtime.js"),
            max_parallel_tool_calls=value,  # type: ignore[arg-type]
        )


def test_native_compaction_capability_requires_both_switches(tmp_path: Path) -> None:
    disabled = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "disabled",
            model="model",
            runtime_command=("node", "runtime.js"),
            auto_compaction_enabled=False,
        )
    )
    assert "automatic_compaction" not in disabled.capabilities.native

    no_bundle = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "no-bundle",
            model="model",
            runtime_command=("node", "runtime.js"),
            native_compaction_enabled=False,
        )
    )
    assert "automatic_compaction" not in no_bundle.capabilities.native


def test_native_compaction_capability_is_fail_closed_for_custom_cordis(
    tmp_path: Path,
) -> None:
    cordis = tmp_path / "minimal.cordis.yml"
    cordis.write_text(
        "- id: sdk\n  name: '@deepseek-ai/dsh-sdk-jsonrpc-server'\n",
        encoding="utf-8",
    )
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="model",
            runtime_command=("node", "runtime.js"),
            cordis=cordis,
        )
    )

    assert "automatic_compaction" not in runner.capabilities.native
    assert "tool_result_pruning" not in runner.capabilities.native


def test_native_compaction_capability_ignores_disabled_cordis_rows(
    tmp_path: Path,
) -> None:
    cordis = tmp_path / "disabled-compaction.cordis.yml"
    cordis.write_text(
        """- id: token-meter
  name: '@deepseek-ai/dsh-token-meter'
  disabled: true
- id: compaction-basic
  name: '@deepseek-ai/dsh-compaction-basic'
  config:
    auto: false
""",
        encoding="utf-8",
    )
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="model",
            runtime_command=("node", "runtime.js"),
            cordis=cordis,
        )
    )

    assert "automatic_compaction" not in runner.capabilities.native


def test_rejects_invalid_native_compaction_ratios(tmp_path: Path) -> None:
    with pytest.raises(RunnerConfigurationError, match="threshold_ratio"):
        DshRunnerConfig(
            dsh_home=tmp_path / "bad-threshold",
            model="model",
            runtime_command=("node", "runtime.js"),
            auto_compaction_threshold_ratio=0.2,
        )
    with pytest.raises(RunnerConfigurationError, match="retain_ratio"):
        DshRunnerConfig(
            dsh_home=tmp_path / "bad-retain",
            model="model",
            runtime_command=("node", "runtime.js"),
            auto_compaction_retain_ratio=0.8,
        )


async def test_absolute_context_cap_is_forwarded_as_native_ratio(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    factory = Factory()
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="model",
            context_window=100_000,
            runtime_command=("node", "runtime.js"),
            auto_compaction_threshold_ratio=0.70,
            auto_compaction_threshold_tokens=55_000,
        ),
        harness_factory=factory,
    )

    await _collect(runner, "absolute-cap", workspace)
    await runner.close()

    assert factory.launches[0].auto_compaction_threshold_ratio == 0.55
    assert factory.launches[0].auto_compaction_threshold_tokens == 55_000


def test_absolute_context_cap_adapts_native_retention_for_large_windows(
    tmp_path: Path,
) -> None:
    config = DshRunnerConfig(
        dsh_home=tmp_path / "large-window",
        model="model",
        context_window=10_000_000,
        runtime_command=("node", "runtime.js"),
    )

    assert config.effective_auto_compaction_threshold_ratio == pytest.approx(0.0064)
    assert config.effective_auto_compaction_retain_ratio == pytest.approx(0.0032)


def test_cordis_uses_official_typed_bash_skills_jobs_and_bounded_subagents() -> None:
    cordis = (
        Path(__file__).parents[2] / "src" / "xdsh" / "runners" / "anthropic_litellm.cordis.yml"
    ).read_text(encoding="utf-8")

    assert "@deepseek-ai/dsh-bash-sandbox" in cordis
    assert "@deepseek-ai/dsh-tool-bash-persistent" not in cordis
    assert "skills:\n      enabled: true" in cordis
    assert "toolJobs: {}" in cordis
    assert "@deepseek-ai/dsh-tool-fs-search" in cordis
    assert "@deepseek-ai/dsh-repeat-tool-reminder" in cordis
    assert "@deepseek-ai/dsh-mcp-client" in cordis
    assert "XDSH_INTERNAL_MCP_ENABLED !== '1'" in cordis
    assert "http://127.0.0.1:" in cordis
    assert "@deepseek-ai/dsh-tool-cordis" not in cordis
    assert "thresholds: [3, 5, 8]" in cordis
    assert "@deepseek-ai/dsh-fs-sandbox" in cordis
    assert "@deepseek-ai/dsh-fs-local" not in cordis
    assert "@deepseek-ai/dsh-subagent-spawn-in-process" in cordis
    assert "enableRunInBackground: false" in cordis
    assert "maxDepth: 1" in cordis
    assert "@deepseek-ai/dsh-token-meter" in cordis
    assert "@deepseek-ai/dsh-compaction-basic" in cordis
    assert "@deepseek-ai/dsh-compaction-tool-result-pruner" in cordis
    assert "thresholdRatio: !!js" in cordis
    assert "retainRatio: !!js" in cordis
    assert "compactionRetries: 1" in cordis
    assert "maxOverflowRetries: 1" in cordis


def test_rejects_model_output_budget_that_consumes_context_window(tmp_path: Path) -> None:
    with pytest.raises(RunnerConfigurationError, match="model_max_tokens"):
        DshRunnerConfig(
            dsh_home=tmp_path / "bad-capacity",
            model="model",
            runtime_command=("node", "runtime.js"),
            context_window=8_192,
            model_max_tokens=8_192,
        )
