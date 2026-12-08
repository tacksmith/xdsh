"""Native SDK idle/wakeup notifications must not disappear after foreground delivery."""

from __future__ import annotations

import asyncio
import queue
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from xdsh.core.models import ModelAvailability, ModelRouteHealth
from xdsh.runners.dsh import DshRunner, DshRunnerConfig
from xdsh.runners.sdk import _OfficialHarnessAdapter


class Subscription:
    def __init__(self) -> None:
        self.messages: queue.Queue[object] = queue.Queue()
        self.closed = False

    def __enter__(self) -> Subscription:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        self.closed = True

    def drain(self, callback: Callable[[object], None]) -> None:
        while not self.closed:
            try:
                notification = self.messages.get_nowait()
            except queue.Empty:
                return
            callback(notification)


class NativeWakeupSDK:
    """Pinned SDK 0.2.2rc2 subscription semantics for the RC2 runtime."""

    def __init__(self) -> None:
        self.client = self
        self.subscriptions: list[Subscription] = []
        self.session_id = ""
        self.sequence = 0
        self.frames: list[SimpleNamespace] = []
        self.calls = 0
        self.initial_idle = False
        self.early_late = False
        self.background_reason = "completed"

    def subscribe_session_notifications(self, session_id: str) -> Subscription:
        assert not self.session_id or session_id == self.session_id
        self.session_id = session_id
        subscription = Subscription()
        self.subscriptions.append(subscription)
        return subscription

    def event(self, kind: str, data: dict[str, object]) -> None:
        self.sequence += 1
        self.emit(
            "session.event",
            {
                "sessionId": self.session_id,
                "event": {
                    "type": kind,
                    "seq": self.sequence,
                    "data": data,
                },
            },
        )

    def emit(self, method: str, payload: dict[str, object]) -> None:
        frame = SimpleNamespace(method=method, payload=payload)
        self.frames.append(frame)
        for subscription in tuple(self.subscriptions):
            if not subscription.closed:
                subscription.messages.put(frame)

    def run(
        self, input: str, *, session_id: str, on_notification: Callable[[object], None]
    ) -> dict[str, object]:
        self.calls += 1
        with self.subscribe_session_notifications(session_id) as subscription:
            if self.initial_idle:
                self.emit("session.status", {"sessionId": session_id, "status": "idle"})
                # This report is inside the foreground SDK run, not a late turn.
                self.finish_background()
            self.event(
                "agent/inbox/spliced",
                {
                    "inserted": [
                        {
                            "id": "user-prompt",
                            "source": {"kind": "user"},
                            "content": [],
                        }
                    ]
                },
            )
            self.event(
                "tool/call",
                {
                    "turn": 1,
                    "step": 1,
                    "callId": "launch-1",
                    "name": "bash",
                    "arguments": '{"command":"analysis","run_in_background":true}',
                },
            )
            self.event(
                "tool/result",
                {
                    "turn": 1,
                    "step": 1,
                    "message": {
                        "source": {"callId": "launch-1"},
                        "content": [
                            {
                                "type": "tool-result",
                                "toolCallId": "launch-1",
                                "isError": False,
                                "content": [
                                    {"type": "text", "text": "started background job bash-1"}
                                ],
                            }
                        ],
                    },
                },
            )
            self.event("turn/end", {"turn": 1, "reason": {"kind": "completed"}})
            self.emit("session.status", {"sessionId": session_id, "status": "idle"})
            subscription.drain(on_notification)
        if self.early_late:
            self.finish_background()
        return {
            "session_id": session_id,
            "final_response": "Initial partial report.",
            "finish_reason": "completed",
            "events": [],
        }

    def finish_background(self) -> None:
        self.event(
            "agent/inbox/spliced",
            {
                "inserted": [
                    {
                        "id": "job-notice-1",
                        "source": {"kind": "plugin", "plugin": "tool-jobs", "form": "notice"},
                        "content": [],
                    }
                ]
            },
        )
        self.emit("session.status", {"sessionId": self.session_id, "status": "running"})
        self.event("turn/start", {"turn": 2})
        self.event(
            "assistant/message",
            {
                "turn": 2,
                "step": 1,
                "message": {
                    "content": [{"type": "text", "text": "Late result: partial work retained."}],
                },
            },
        )
        self.event("turn/end", {"turn": 2, "reason": {"kind": self.background_reason}})
        self.emit("session.status", {"sessionId": self.session_id, "status": "idle"})

    def close(self) -> None:
        for subscription in self.subscriptions:
            subscription.close()


class AvailableRoute:
    async def check(self, model: str) -> ModelRouteHealth:
        return ModelRouteHealth(model, ModelAvailability.AVAILABLE, "isolated fixture")


@pytest.mark.parametrize(
    "language,prefix",
    [
        ("en", "Background"),
        ("zh-CN", "后台"),
        ("zh-TW", "背景"),
        ("ja", "バックグラウンド"),
        ("ko", "백그라운드"),
        ("es", "Informe"),
        ("fr", "Rapport"),
        ("de", "Hintergrund"),
        ("pt-BR", "Relatório"),
        ("ru", "Дополнительный"),
        ("ar", "تقرير"),
        ("hi", "पृष्ठभूमि"),
        ("id", "Laporan"),
    ],
)
def test_deferred_labels_follow_task_language(language: str, prefix: str) -> None:
    from xdsh.telegram.deferred import cancellation_label, report_labels

    title, empty = report_labels(language, "aaaa0001")
    assert title.startswith(prefix) and "aaaa0001" in title
    assert empty and cancellation_label(language)
    unknown, _ = report_labels(language, None)
    assert "aaaa0001" not in unknown
    assert unknown != title


def test_native_sdk_closes_foreground_callback_but_kept_subscription_receives_wakeup() -> None:
    sdk = NativeWakeupSDK()
    callback_frames: list[object] = []
    with sdk.subscribe_session_notifications("test-session") as observer:
        _OfficialHarnessAdapter(sdk).run(
            "test",
            session_id="test-session",
            on_notification=callback_frames.append,
        )
        before = len(callback_frames)
        observer.drain(lambda _: None)
        sdk.finish_background()
        late_frames: list[object] = []
        observer.drain(late_frames.append)
        assert len(callback_frames) == before
        assert any(
            isinstance(frame, SimpleNamespace) and frame.method == "session.event"
            for frame in late_frames
        )


async def test_failed_persistence_keeps_original_receiver_when_next_turn_begins() -> None:
    from xdsh.core.deferred_results import DeferredResult, DeferredResultContext
    from xdsh.runners.dsh_deferred import DshDeferredObserver

    sdk = NativeWakeupSDK()
    subscription = sdk.subscribe_session_notifications("native-session")
    observer = DshDeferredObserver(
        subscription,
        session_id="session",
        native_session_id="native-session",
        runtime_generation="generation-1",
    )
    original: list[DeferredResult] = []
    unrelated: list[DeferredResult] = []
    unavailable = True

    def receive(result: DeferredResult) -> None:
        if unavailable:
            raise OSError("isolated disk unavailable")
        original.append(result)

    try:
        observer.begin(DeferredResultContext("aaaa0001", receive))
        sdk.emit("session.status", {"sessionId": sdk.session_id, "status": "idle"})
        observer.foreground_complete()
        sdk.finish_background()
        observer.poll()
        assert original == []
        observer.begin(DeferredResultContext("bbbb0002", unrelated.append))
        unavailable = False
        observer.poll()
        assert len(original) == 1
        assert unrelated == []
        assert original[0].origin_id == "aaaa0001"
    finally:
        observer.close()


@pytest.mark.parametrize("early", [False, True])
@pytest.mark.parametrize("reason", ["completed", "error"])
async def test_sdk_background_report_reaches_telegram_after_foreground_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    early: bool,
    reason: str,
) -> None:
    from test_telegram import FakeTelegramApi, _config, _update

    from xdsh.telegram.service import TelegramService

    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4000")
    monkeypatch.setenv("XDSH_LITELLM_API_KEY", "test-only-placeholder")
    sdk = NativeWakeupSDK()
    sdk.early_late = early
    sdk.background_reason = reason
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="test-model",
            runtime_command=("node", "packaged-bin.js"),
        ),
        harness_factory=lambda _: _OfficialHarnessAdapter(sdk),
        route_verifier=AvailableRoute(),
    )
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    try:
        await service.handle_update(_update("Run the analysis and retain partial results."))
        await service.wait_idle()
        assert any("Initial partial report." in text for _, text in api.rich_messages)
        if not early:
            sdk.finish_background()
        for _ in range(200):
            if any("Late result: partial work retained." in text for _, text in api.rich_messages):
                break
            await asyncio.sleep(0.01)
        assert (
            sum("Late result: partial work retained." in text for _, text in api.rich_messages) == 1
        )
        # Replayed official notifications cannot create a duplicate delivery.
        for frame in sdk.frames[-5:]:
            for subscription in sdk.subscriptions:
                if not subscription.closed:
                    subscription.messages.put(frame)
        await asyncio.sleep(0.15)
        assert (
            sum("Late result: partial work retained." in text for _, text in api.rich_messages) == 1
        )
        assert sdk.calls == 1  # monitoring never starts another model run
        if reason == "error":
            assert any("ERROR" in text for _, text in api.messages)
    finally:
        await service.shutdown()


async def test_telegram_cancel_stops_native_runtime_even_after_foreground_finished(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from test_telegram import FakeTelegramApi, _config, _update

    from xdsh.telegram.service import TelegramService

    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4000")
    monkeypatch.setenv("XDSH_LITELLM_API_KEY", "test-only-placeholder")
    sdk = NativeWakeupSDK()
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="test-model",
            runtime_command=("node", "packaged-bin.js"),
        ),
        harness_factory=lambda _: _OfficialHarnessAdapter(sdk),
        route_verifier=AvailableRoute(),
    )
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    try:
        await service.handle_update(_update("Run a task."))
        await service.wait_idle()
        await service.handle_update(_update("/cancel"))
        sdk.finish_background()
        await asyncio.sleep(0.15)
        assert all(subscription.closed for subscription in sdk.subscriptions)
        assert not any(
            "Late result: partial work retained." in text for _, text in api.rich_messages
        )
    finally:
        await service.shutdown()


async def test_graceful_shutdown_saves_already_received_report_without_sending(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from test_telegram import FakeTelegramApi, _config, _update

    from xdsh.core.delivery import DurableDeliveryLedger
    from xdsh.telegram.service import TelegramService

    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4000")
    monkeypatch.setenv("XDSH_LITELLM_API_KEY", "test-only-placeholder")
    sdk = NativeWakeupSDK()
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="test-model",
            runtime_command=("node", "packaged-bin.js"),
        ),
        harness_factory=lambda _: _OfficialHarnessAdapter(sdk),
        route_verifier=AvailableRoute(),
    )
    ledger = DurableDeliveryLedger(tmp_path / "delivery")
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=runner, delivery=ledger)
    try:
        await service.handle_update(_update("Run a task."))
        await service.wait_idle()
        sdk.finish_background()
        # No event-loop tick between the queued notification and shutdown.
        await service.shutdown()
        reloaded = DurableDeliveryLedger(tmp_path / "delivery")
        first = reloaded.pending_outbox(42)
        assert len(first) == 1  # heading precedes the retained report
        reloaded.claim_delivery(42, first[0].id)
        reloaded.mark_delivered(42, first[0].id, telegram_message_id=100)
        assert any(
            "Late result: partial work retained." in item.text
            for item in reloaded.pending_outbox(42)
        )
        assert not any(
            "Late result: partial work retained." in text for _, text in api.rich_messages
        )
    finally:
        await service.shutdown()


async def test_idle_before_first_prompt_does_not_duplicate_foreground_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from test_telegram import FakeTelegramApi, _config, _update

    from xdsh.telegram.service import TelegramService

    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4000")
    monkeypatch.setenv("XDSH_LITELLM_API_KEY", "test-only-placeholder")
    sdk = NativeWakeupSDK()
    sdk.initial_idle = True
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="test-model",
            runtime_command=("node", "packaged-bin.js"),
        ),
        harness_factory=lambda _: _OfficialHarnessAdapter(sdk),
        route_verifier=AvailableRoute(),
    )
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    try:
        await service.handle_update(_update("Run a task."))
        await service.wait_idle()
        await asyncio.sleep(0.15)
        assert (
            sum("Late result: partial work retained." in text for _, text in api.rich_messages) <= 1
        )
        assert not any("補充報告" in text or "follow-up" in text for _, text in api.messages)
    finally:
        await service.shutdown()


@pytest.mark.parametrize("lifecycle", ["cancel", "reset", "close"])
async def test_retired_runtime_never_delivers_late_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    lifecycle: str,
) -> None:
    from xdsh.core.deferred_results import DeferredResult, receive_deferred_results

    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4000")
    monkeypatch.setenv("XDSH_LITELLM_API_KEY", "test-only-placeholder")
    sdk = NativeWakeupSDK()
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=tmp_path / "dsh-home",
            model="test-model",
            runtime_command=("node", "packaged-bin.js"),
        ),
        harness_factory=lambda _: _OfficialHarnessAdapter(sdk),
        route_verifier=AvailableRoute(),
    )
    reports: list[DeferredResult] = []
    try:
        with receive_deferred_results("aaaa0001", reports.append):
            async for _ in runner.run("task", session_id="session", cwd=tmp_path):
                pass
        if lifecycle == "close":
            await runner.close()
        elif lifecycle == "reset":
            await runner.reset("session")
        else:
            assert await runner.cancel("session")
        sdk.finish_background()
        await asyncio.sleep(0.15)
        assert reports == []
        assert all(subscription.closed for subscription in sdk.subscriptions)
        assert sdk.calls == 1
    finally:
        await runner.close()


async def test_multiple_product_turns_leave_late_result_parent_unattributed() -> None:
    from xdsh.core.deferred_results import DeferredResult, DeferredResultContext
    from xdsh.runners.dsh_deferred import DshDeferredObserver

    sdk = NativeWakeupSDK()
    observer = DshDeferredObserver(
        sdk.subscribe_session_notifications("native-session"),
        session_id="session",
        native_session_id="native-session",
        runtime_generation="generation-1",
    )
    reports: list[DeferredResult] = []
    try:
        for origin in ("aaaa0001", "bbbb0002"):
            observer.begin(DeferredResultContext(origin, reports.append))
            sdk.emit("session.status", {"sessionId": sdk.session_id, "status": "idle"})
            observer.foreground_complete()
        sdk.finish_background()
        observer.poll()
        assert len(reports) == 1
        assert reports[0].origin_id is None
    finally:
        observer.close()


async def test_initial_idle_and_prompt_receipt_preserve_original_late_report_parent() -> None:
    from xdsh.core.deferred_results import DeferredResult, DeferredResultContext
    from xdsh.runners.dsh_deferred import DshDeferredObserver

    sdk = NativeWakeupSDK()
    observer = DshDeferredObserver(
        sdk.subscribe_session_notifications("native-session"),
        session_id="session",
        native_session_id="native-session",
        runtime_generation="generation-1",
    )
    reports: list[DeferredResult] = []
    try:
        observer.begin(DeferredResultContext("aaaa0001", reports.append))
        sdk.emit("session.status", {"sessionId": sdk.session_id, "status": "idle"})
        sdk.event(
            "agent/inbox/spliced",
            {"inserted": [{"id": "user-prompt", "source": {"kind": "user"}, "content": []}]},
        )
        observer.poll()
        # SDK collects the very same receipt as part of the foreground run.
        observer.record_foreground_notification(sdk.frames[-1])
        observer.foreground_complete()
        sdk.finish_background()
        observer.poll()
        assert len(reports) == 1
        assert reports[0].origin_id == "aaaa0001"
    finally:
        observer.close()


@pytest.mark.parametrize("mismatch", ["session", "source", "sequence"])
async def test_unrelated_or_unverifiable_frames_do_not_become_a_report(mismatch: str) -> None:
    from xdsh.core.deferred_results import DeferredResult, DeferredResultContext
    from xdsh.runners.dsh_deferred import DshDeferredObserver

    sdk = NativeWakeupSDK()
    subscription = sdk.subscribe_session_notifications("native-session")
    observer = DshDeferredObserver(
        subscription,
        session_id="session",
        native_session_id="native-session",
        runtime_generation="generation-1",
    )
    reports: list[DeferredResult] = []
    try:
        observer.begin(DeferredResultContext("aaaa0001", reports.append))
        sdk.emit("session.status", {"sessionId": sdk.session_id, "status": "idle"})
        observer.foreground_complete()
        sdk.finish_background()
        for frame in sdk.frames:
            if mismatch == "session":
                frame.payload["sessionId"] = "different-session"
            event = frame.payload.get("event", {})
            if mismatch == "sequence":
                event.pop("seq", None)
            if mismatch == "source" and event.get("type") == "agent/inbox/spliced":
                event["data"]["inserted"][0]["source"]["plugin"] = "other-plugin"
        observer.poll()
        assert reports == []
    finally:
        observer.close()
