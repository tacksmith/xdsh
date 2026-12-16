from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Awaitable, Mapping, Sequence
from dataclasses import replace
from email.message import Message
from pathlib import Path
from types import TracebackType
from typing import Any, cast
from urllib.error import HTTPError
from urllib.request import Request

import pytest

from xdsh.core.credential_gate import CredentialApprovalGate
from xdsh.core.delivery import DeliveryLedgerError, DeliveryMessage, DurableDeliveryLedger
from xdsh.core.events import (
    ActivityEvent,
    ArtifactEvent,
    CompactionAction,
    CompactionEvent,
    ErrorEvent,
    FinishEvent,
    GuardAction,
    GuardEvent,
    GuardReason,
    ReasoningEvent,
    RetryEvent,
    RunnerEventT,
    SubagentAction,
    SubagentEvent,
    TextEvent,
    TodoEvent,
    TodoItem,
    ToolResultEvent,
    ToolStartEvent,
    UsageEvent,
)
from xdsh.core.external import (
    CredentialRef,
    HttpRequest,
    HttpResponse,
    InMemoryAuditSink,
    NetworkPolicy,
    SafeWebFetcher,
    StaticHostResolver,
    UrlPolicy,
)
from xdsh.core.external_runtime import ExternalClients
from xdsh.core.jobs import (
    DurableJob,
    DurableJobBoard,
    DurableJobError,
    JobLease,
    JobRequest,
    ScheduleRequest,
)
from xdsh.core.learning import LearningLedger, LearningProposal
from xdsh.core.metrics import RunMetric, RunMetricsStore
from xdsh.core.models import (
    ModelAvailability,
    ModelCatalogError,
    ModelDirectory,
    ModelProfile,
    ModelProvider,
    ModelRouteHealth,
)
from xdsh.core.plugins import DshPluginManager, PluginControl
from xdsh.core.product_control import NativeCommandReply, ProductSessionControl
from xdsh.core.providers import ProviderRegistry
from xdsh.core.review import WorkspaceReview
from xdsh.core.run_guard import RunGuardPolicy
from xdsh.core.runner import ReasoningEffort, RunnerCapabilities
from xdsh.core.skill_curator import SkillArchiveStore
from xdsh.core.skill_evolution import (
    ManagedSkillSource,
    SkillEvolutionStore,
    SkillProposal,
)
from xdsh.core.snapshots import (
    snapshot_bundle_payload,
    snapshot_contract_probe_set,
    snapshot_contract_report,
    snapshot_payload,
)
from xdsh.core.speech import SpeechEndpoint
from xdsh.telegram.api import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    TelegramApiError,
    TelegramBotApi,
    TelegramBotCommand,
)
from xdsh.telegram.commands import COMMAND_ORDER, DEFAULT_COMMAND_CATALOG
from xdsh.telegram.config import TelegramConfig, TelegramConfigurationError
from xdsh.telegram.render import (
    TELEGRAM_RICH_TEXT_CHUNK,
    TELEGRAM_TEXT_CHUNK,
    ProgressRenderer,
    TurnRenderer,
    split_text,
)
from xdsh.telegram.service import TELEGRAM_BOT_COMMANDS, TelegramService, _dsh_runner_config
from xdsh.telegram.sessions import TelegramSessionRegistry
from xdsh.telegram.state import TelegramState

_LOCALES = (
    "zh-TW", "en", "zh-CN", "ja", "ko", "es", "fr", "de",
    "pt-BR", "ru", "ar", "hi", "id",
)


def test_integrated_config_builds_no_secondary_model_client(tmp_path: Path) -> None:
    from xdsh.telegram.service import _decision_router_from_config

    config = replace(_config(tmp_path), decision_mode="integrated")
    router = _decision_router_from_config(config, observer=lambda _: None)
    assert router.mode == "integrated"
    assert router.llm is None


class FakeTelegramApi:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str]] = []
        self.edits: list[tuple[int, int, str]] = []
        self.rich_messages: list[tuple[int, str]] = []
        self.documents: list[tuple[int, str, bytes]] = []
        self.downloads: dict[str, bytes] = {}
        self.actions: list[tuple[int, str]] = []
        self.commands: tuple[TelegramBotCommand, ...] = ()
        self.scoped_commands: dict[int, tuple[TelegramBotCommand, ...]] = {}
        self.commands_registered = asyncio.Event()
        self.get_me_calls = 0
        self.keyboards: list[tuple[int, str, InlineKeyboardMarkup]] = []
        self.answered_callbacks: list[str] = []
        self._message_indexes: dict[int, int] = {}
        self._next_message_id = 1
        self.message_changed = asyncio.Event()

    async def wait_for_text(self, expected: str) -> None:
        async def wait() -> None:
            while not any(expected in text for _, text in self.messages):
                self.message_changed.clear()
                await self.message_changed.wait()

        await asyncio.wait_for(wait(), timeout=1.0)

    async def get_me(self) -> None:
        self.get_me_calls += 1

    async def set_commands(
        self,
        commands: Sequence[TelegramBotCommand],
        *,
        chat_id: int | None = None,
    ) -> None:
        if chat_id is None:
            self.commands = tuple(commands)
        else:
            self.scoped_commands[chat_id] = tuple(commands)
        self.commands_registered.set()

    async def get_updates(
        self, *, offset: int | None, timeout_seconds: int
    ) -> tuple[Mapping[str, object], ...]:
        del offset, timeout_seconds
        await asyncio.sleep(0)
        return ()

    async def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> int:
        message_id = self._next_message_id
        self._next_message_id += 1
        self.messages.append((chat_id, text))
        self._message_indexes[message_id] = len(self.messages) - 1
        if reply_markup is not None:
            self.keyboards.append((chat_id, text, reply_markup))
        self.message_changed.set()
        return message_id

    async def edit_message(
        self, chat_id: int, message_id: int, text: str, *,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> None:
        self.edits.append((chat_id, message_id, text))
        index = self._message_indexes[message_id]
        self.messages[index] = (chat_id, text)
        if reply_markup is not None:
            self.keyboards.append((chat_id, text, reply_markup))
        self.message_changed.set()

    async def send_markdown(self, chat_id: int, text: str) -> None:
        self.rich_messages.append((chat_id, text))

    async def send_document(self, chat_id: int, filename: str, content: bytes) -> None:
        self.documents.append((chat_id, filename, content))

    async def download_file(self, file_id: str, *, max_bytes: int) -> bytes:
        content = self.downloads[file_id]
        if len(content) > max_bytes:
            raise TelegramApiError("attachment too large")
        return content

    async def send_chat_action(self, chat_id: int, action: str) -> None:
        self.actions.append((chat_id, action))

    async def answer_callback_query(self, callback_query_id: str) -> None:
        self.answered_callbacks.append(callback_query_id)


class FailFirstMarkdownApi(FakeTelegramApi):
    def __init__(self) -> None:
        super().__init__()
        self.fail_markdown = True

    async def send_markdown(self, chat_id: int, text: str) -> None:
        if self.fail_markdown:
            self.fail_markdown = False
            raise TelegramApiError("ambiguous send")
        await super().send_markdown(chat_id, text)


class FakeHttpResponse:
    def __enter__(self) -> FakeHttpResponse:
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        del exception_type, exception, traceback

    def read(self) -> bytes:
        return b'{"ok":true,"result":{"id":1,"message_id":1}}'


class FakeOpener:
    def __init__(self) -> None:
        self.requests: list[Request] = []

    def open(self, request: Request, timeout: float) -> FakeHttpResponse:
        del timeout
        self.requests.append(request)
        return FakeHttpResponse()


class FakeExternalTransport:
    def __init__(self, response: HttpResponse) -> None:
        self.response = response
        self.requests: list[HttpRequest] = []

    def request(self, request: HttpRequest, *, timeout_seconds: float) -> HttpResponse:
        del timeout_seconds
        self.requests.append(request)
        return self.response


class RejectRichOpener(FakeOpener):
    def open(self, request: Request, timeout: float) -> FakeHttpResponse:
        del timeout
        self.requests.append(request)
        if request.full_url.endswith("/sendMessage"):
            payload = json.loads(cast(bytes, request.data))
            if payload.get("parse_mode") == "HTML":
                raise HTTPError(request.full_url, 400, "Bad Request", Message(), None)
        return FakeHttpResponse()


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Path]] = []
        self.cancelled: list[str] = []
        self.reset_sessions: list[str] = []
        self.models: list[str | None] = []
        self.reasoning_efforts: list[ReasoningEffort] = []
        self.fallbacks: list[str | None] = []
        self.resume_contexts: list[str | None] = []
        self.system_prompts: list[str | None] = []
        self.closed = False

    def run(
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
        self.calls.append((task, session_id, cwd))
        self.models.append(model)
        self.reasoning_efforts.append(reasoning_effort)
        self.fallbacks.append(fallback)
        self.resume_contexts.append(resume_context)
        self.system_prompts.append(system_prompt)

        async def events() -> AsyncIterator[RunnerEventT]:
            yield TextEvent(session_id=session_id, text="streamed")
            yield ToolStartEvent(
                session_id=session_id,
                call_id="call-1",
                name="bash",
            )
            yield UsageEvent(session_id=session_id, input_tokens=4, output_tokens=2)
            yield FinishEvent(
                session_id=session_id,
                reason="completed",
                final_text=f"answer:{task}",
            )

        return events()

    async def cancel(self, session_id: str) -> bool:
        self.cancelled.append(session_id)
        return True

    async def reset(self, session_id: str) -> None:
        self.reset_sessions.append(session_id)

    async def close(self) -> None:
        self.closed = True


class BlockingRunner(FakeRunner):
    def __init__(self) -> None:
        super().__init__()
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    def run(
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
        del fallback, system_prompt, resume_context
        self.calls.append((task, session_id, cwd))
        self.models.append(model)
        self.reasoning_efforts.append(reasoning_effort)

        async def events() -> AsyncIterator[RunnerEventT]:
            yield ToolStartEvent(
                session_id=session_id,
                call_id="blocking-call",
                name="bash",
            )
            self.started.set()
            await self.release.wait()
            yield FinishEvent(
                session_id=session_id,
                reason="aborted",
                cancelled=True,
            )

        return events()

    async def cancel(self, session_id: str) -> bool:
        self.cancelled.append(session_id)
        self.release.set()
        return True


class FakeModelCatalog:
    def __init__(
        self,
        *providers: ModelProvider,
        fail: bool = False,
        health: tuple[ModelRouteHealth, ...] = (),
        profiles: tuple[ModelProfile, ...] = (),
    ) -> None:
        self.directory = ModelDirectory(tuple(providers), health, profiles)
        self.fail = fail

    async def snapshot(self) -> ModelDirectory:
        if self.fail:
            raise ModelCatalogError("model catalog unavailable")
        return self.directory


def _config(tmp_path: Path, *, allowed: frozenset[int] = frozenset({7})) -> TelegramConfig:
    return TelegramConfig(
        token="independent-test-token",
        allowed_user_ids=allowed,
        state_root=tmp_path / "state",
        workspace_root=tmp_path / "workspaces",
        dsh_home=tmp_path / "state" / "dsh-home",
        litellm_base_url="http://127.0.0.1:4000",
        model="test-model",
        runtime_command=("node", "packaged-bin.js"),
    )


def test_telegram_runner_boundary_forwards_latency_protection(tmp_path: Path) -> None:
    config = replace(
        _config(tmp_path),
        dsh_stream_idle_timeout_seconds=720.0,
        auto_compact_threshold_ratio=0.45,
        auto_compact_retain_ratio=0.07,
        auto_compact_threshold_tokens=48_000,
    )

    runner = _dsh_runner_config(config)

    assert runner.stream_idle_timeout_seconds == 720.0
    assert runner.auto_compaction_threshold_ratio == 0.45
    assert runner.auto_compaction_retain_ratio == 0.07
    assert runner.auto_compaction_threshold_tokens == 48_000


def _plugin_profile(
    root: Path,
    name: str = "xdsh",
    *,
    dependencies: dict[str, str] | None = None,
    bundles: list[str] | None = None,
) -> Path:
    profile = root / "profiles" / name
    profile.mkdir(parents=True)
    (profile / "package.json").write_text(
        json.dumps(
            {
                "name": f"xdsh-{name}",
                "dependencies": dependencies or {},
                "dsh": {"profile": {"bundles": bundles or []}},
            }
        ),
        encoding="utf-8",
    )
    return profile


def _update(text: str, *, chat_id: int = 42, user_id: int = 7) -> Mapping[str, object]:
    return {
        "update_id": 10,
        "message": {
            "message_id": 11,
            "chat": {"id": chat_id},
            "from": {"id": user_id},
            "text": text,
        },
    }


@pytest.mark.asyncio
async def test_skills_personal_reads_from_effective_telegram_state_root(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    workspace = config.workspace_root / "chat-42"
    workspace.mkdir(parents=True)
    skill_content = (
        "---\nname: paper-reproduction-audit\n"
        "description: Reproduce a paper from primary data\n"
        "x-xdsh-owner: agent-approved\n---\n"
        "# Paper reproduction\n\nReproduce a paper from primary data.\n"
    )
    # The install path must use TelegramState(config.state_root).root, not the
    # raw XDSH_STATE_ROOT. Leave the store un-injected so the service uses the
    # exact production construction path.
    store = SkillEvolutionStore(TelegramState(config.state_root).root)
    candidate = store.stage(
        42,
        workspace=workspace,
        proposal=SkillProposal(
            "paper-reproduction-audit",
            "Reproduce and audit computational paper claims",
            skill_content,
        ),
        origin="proposal",
    )
    assert store.evaluate(42, candidate.id, workspace=workspace).passed
    store.approve(
        42, candidate.id, workspace=workspace, scope="personal"
    )

    api = FakeTelegramApi()
    service = TelegramService(config, api=api, runner=FakeRunner())
    await service.handle_update(_update("/language zh-CN"))
    await service.handle_update(_update("/skills personal"))

    assert "paper-reproduction-audit" in api.messages[-1][1]
    labels = [
        button.text
        for row in api.keyboards[-1][2].rows
        for button in row
    ]
    assert labels == ["↩️ 回滚并移出个人库"]
    assert all(len(row) == 1 for row in api.keyboards[-1][2].rows)


def _callback(
    data: str,
    *,
    callback_id: str = "callback-1",
    chat_id: int = 42,
    user_id: int = 7,
) -> Mapping[str, object]:
    return {
        "update_id": 11,
        "callback_query": {
            "id": callback_id,
            "from": {"id": user_id},
            "message": {"chat": {"id": chat_id}},
            "data": data,
        },
    }


def _button(markup: InlineKeyboardMarkup, text: str) -> InlineKeyboardButton:
    return next(button for row in markup.rows for button in row if text in button.text)


@pytest.mark.parametrize("command,callback", (("/model add", "model.catalog.1"),
                                              ("/session", "session.page.1"),
                                              ("/model", "model.providers"),
                                              ("/fallback", "fallback.providers")))
async def test_selector_pagination_edits_original_message(
    tmp_path: Path, command: str, callback: str,
) -> None:
    api = FakeTelegramApi()
    service = TelegramService(
        _config(tmp_path), api=api, runner=FakeRunner(),
        models=FakeModelCatalog(ModelProvider(id="vendor", models=("test-model", "other"))),
    )
    if command == "/session":
        for index in range(12):
            service._sessions.create(42, f"session-{index}")
    await service.handle_update(_update(command))
    count = len(api.messages)
    origin = api._next_message_id - 1
    update = {"callback_query": {"id": "page-1", "from": {"id": 7},
              "message": {"message_id": origin, "chat": {"id": 42}}, "data": callback}}
    await service.handle_update(update)
    assert len(api.messages) == count, "pagination must not send a second selector"
    assert api.edits[-1][1] == origin
    assert api.keyboards[-1][1] == api.messages[-1][1]
    await service.handle_update({"callback_query": {
        "id": "page-2", "from": {"id": 7},
        "message": {"message_id": origin, "chat": {"id": 42}},
        "data": callback.replace(".1", ".0"),
    }})
    assert len(api.messages) == count
    assert api.edits[-1][1] == origin
    await service.shutdown()


async def test_selector_origin_does_not_leak_to_background_tasks(tmp_path: Path) -> None:
    markup = InlineKeyboardMarkup(rows=((InlineKeyboardButton("next", "model.catalog.1"),),))

    class SelectorService(TelegramService):
        async def _handle_callback(self, chat_id: int, user_id: int, data: str) -> None:
            await self._send(chat_id, "page", reply_markup=markup)
            await asyncio.create_task(self._send(chat_id, "background", reply_markup=markup))

    api = FakeTelegramApi()
    service = SelectorService(_config(tmp_path), api=api, runner=FakeRunner())
    origin = await api.send_message(42, "original", reply_markup=markup)
    await service.handle_update({"callback_query": {"id": "test", "from": {"id": 7},
        "message": {"message_id": origin, "chat": {"id": 42}}, "data": "next"}})
    assert api.edits == [(42, origin, "page")]
    assert api.messages == [(42, "page"), (42, "background")]
    await service._send(42, "outside callback", reply_markup=markup)
    assert len(api.messages) == 3
    await service.shutdown()


async def test_selector_edit_failure_never_sends_duplicate_card(tmp_path: Path) -> None:
    class UncertainEdit(FakeTelegramApi):
        async def edit_message(self, *args: Any, **kwargs: Any) -> None:
            raise TelegramApiError("uncertain transport")

    api = UncertainEdit()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    await service.handle_update(_update("/model add"))
    await service.handle_update({"callback_query": {"id": "test", "from": {"id": 7},
        "message": {"message_id": 1, "chat": {"id": 42}}, "data": "model.catalog.1"}})
    assert len(api.messages) == 1
    await service.shutdown()


@pytest.mark.parametrize("locale", _LOCALES)
async def test_session_selector_long_ids_still_fit_one_card(tmp_path: Path, locale: str) -> None:
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    service._state.save_language(42, locale)
    current = service._sessions.current(42)
    service._sessions.select_model(42, "m" * 200)
    service._sessions.select_fallback(42, "f" * 200)
    for index in range(12):
        service._sessions.create(42, f"{index:02d}" + "n" * 46)
    await service._show_sessions(42, page=0)
    assert len(api.messages) == 1
    await service.handle_update({"callback_query": {"id": "long", "from": {"id": 7},
        "message": {"message_id": 1, "chat": {"id": 42}}, "data": "session.page.1"}})
    assert len(api.messages) == 1
    assert api.edits[-1][1] == 1
    assert len(service._sessions.list_sessions(42)) == 13
    assert current.key != service._sessions.current(42).key
    await service.shutdown()


def test_service_module_help_has_no_runpy_warning() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-W",
            "error::RuntimeWarning",
            "-m",
            "xdsh.telegram.service",
            "--help",
        ],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "RuntimeWarning" not in result.stderr


def test_package_keeps_lazy_service_export() -> None:
    import xdsh.telegram as telegram

    assert telegram.TelegramService is TelegramService


async def test_poll_backoff_catches_python310_asyncio_timeout(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    class LegacyAsyncioTimeoutError(Exception):
        pass

    async def legacy_wait_for(
        future: Awaitable[bool],
        timeout: float | None,
    ) -> bool:
        del timeout
        task = asyncio.ensure_future(future)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise LegacyAsyncioTimeoutError

    monkeypatch.setattr(asyncio, "TimeoutError", LegacyAsyncioTimeoutError)
    monkeypatch.setattr(asyncio, "wait_for", legacy_wait_for)
    service = TelegramService(
        _config(tmp_path),
        api=FakeTelegramApi(),
        runner=FakeRunner(),
    )

    await service._wait_or_stop(0.001)


async def test_service_registers_native_telegram_command_menu(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    serving = asyncio.create_task(service.serve_forever())
    await asyncio.wait_for(api.commands_registered.wait(), timeout=1.0)
    service.request_stop()
    await serving
    await service.shutdown()

    assert api.commands == TELEGRAM_BOT_COMMANDS
    assert [command.command for command in api.commands] == list(COMMAND_ORDER)


async def test_service_retries_transient_startup_api_failure(tmp_path: Path) -> None:
    class FlakyStartupApi(FakeTelegramApi):
        async def get_me(self) -> None:
            await super().get_me()
            if self.get_me_calls == 1:
                raise TelegramApiError("transient startup failure")

    async def immediate_sleep(_seconds: float) -> None:
        await asyncio.sleep(0)

    class FastStartupService(TelegramService):
        async def _wait_or_stop(self, seconds: float) -> None:
            await immediate_sleep(seconds)

    api = FlakyStartupApi()
    service = FastStartupService(
        _config(tmp_path),
        api=api,
        runner=FakeRunner(),
    )

    serving = asyncio.create_task(service.serve_forever())
    await asyncio.wait_for(api.commands_registered.wait(), timeout=1.0)
    service.request_stop()
    await serving
    await service.shutdown()

    assert api.get_me_calls == 2
    assert api.commands == TELEGRAM_BOT_COMMANDS


async def test_startup_recovers_after_network_outage_longer_than_five_attempts(
    tmp_path: Path,
) -> None:
    from xdsh.telegram.api import TelegramNotSent

    class NetworkApi(FakeTelegramApi):
        async def get_me(self) -> None:
            await super().get_me()
            if self.get_me_calls <= 7:
                raise TelegramNotSent("not submitted")

    delays: list[float] = []

    class FastService(TelegramService):
        async def _wait_or_stop(self, seconds: float) -> None:
            delays.append(seconds)

    api = NetworkApi()
    runner = FakeRunner()
    service = FastService(_config(tmp_path), api=api, runner=runner)
    assert await service._initialize_api()
    assert api.get_me_calls == 8
    assert len(delays) == 7 and min(delays) >= 1 and max(delays) <= 120
    assert not runner.calls
    await service.shutdown()


@pytest.mark.parametrize("status", [400, 401, 403, 404])
async def test_startup_does_not_retry_permanent_configuration_errors(
    tmp_path: Path, status: int,
) -> None:
    class InvalidApi(FakeTelegramApi):
        async def get_me(self) -> None:
            await super().get_me()
            raise TelegramApiError("rejected", status_code=status)

    api = InvalidApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    with pytest.raises(TelegramApiError):
        await service._initialize_api()
    assert api.get_me_calls == 1
    await service.shutdown()


async def test_network_startup_wait_remains_cancellable(tmp_path: Path) -> None:
    from xdsh.telegram.api import TelegramNotSent

    class NetworkApi(FakeTelegramApi):
        async def get_me(self) -> None:
            raise TelegramNotSent("not submitted")

    class StoppingService(TelegramService):
        async def _wait_or_stop(self, seconds: float) -> None:
            self.request_stop()

    service = StoppingService(_config(tmp_path), api=NetworkApi(), runner=FakeRunner())
    assert not await service._initialize_api()
    await service.shutdown()


async def test_task_uses_stable_chat_session_and_separate_progress_answer(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("first"))
    await service.wait_idle()
    await service.handle_update(_update("second"))
    await service.wait_idle()
    await service.shutdown()

    assert [call[1] for call in runner.calls] == ["telegram-chat-42", "telegram-chat-42"]
    assert all(call[2] == (tmp_path / "workspaces" / "chat-42").resolve() for call in runner.calls)
    texts = [text for _, text in [*api.messages, *api.rich_messages]]
    assert not any("任务已开始" in text for text in texts)
    assert not any("任务完成" in text for text in texts)
    assert not any("任务失败" in text for text in texts)
    assert any(text.startswith("📌 進度摘要") and "🧰 工具: 💻 終端" in text for text in texts)
    assert (42, "answer:first") in api.rich_messages
    assert (42, "answer:second") in api.rich_messages
    # A durable progress card replaces repeated ephemeral typing requests.
    assert api.actions == []
    assert runner.closed is True


def test_empty_stream_frames_do_not_refresh_visible_activity() -> None:
    renderer = ProgressRenderer()
    renderer.accept(TextEvent(session_id="test", text="work"), elapsed_seconds=1)
    revision = renderer.revision
    renderer.accept(ActivityEvent(session_id="test", output_characters=0), elapsed_seconds=30)
    renderer.accept(TextEvent(session_id="test", text=""), elapsed_seconds=40)
    assert renderer.last_activity_at == 1 and renderer.revision == revision


async def test_telegram_persists_execution_source_and_cannot_send_from_old_owner(
    tmp_path: Path,
) -> None:
    from xdsh.telegram.service import _TurnProgress

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    turn = service._delivery.begin_direct(
        chat_id=42, session_key="main", session_id="test", prompt="task",
    )
    lease = service._delivery.claim_execution(turn.id, owner_id="host-a")
    progress = _TurnProgress(
        session_id="test", cwd=tmp_path, model="test", effective_model="test",
        fallback_model=None, reasoning_effort="off", show_thinking=False,
        language="en", resume_context=None, started_at=0, turn_id=turn.id, execution=lease,
    )
    service._delivery.retire_execution(lease, partial_text="saved")
    newer = service._delivery.resume_execution(
        turn.id, expected_epoch=lease.epoch, owner_id="host-b",
    )
    service._delivery.checkpoint(turn.id, "newer", execution=newer)
    renderer = TurnRenderer(max_answer_chars=10_000)
    renderer.accept(FinishEvent(session_id="test", reason="completed", final_text="stale answer"))
    await service._persist_terminal_delivery(42, progress, renderer, outcome="completed")
    assert api.messages == [] and api.rich_messages == []
    assert service._delivery.pending_outbox(42) == ()
    await service.shutdown()


@pytest.mark.parametrize("invalid_sequence", [-1, 2**63])
async def test_invalid_terminal_metadata_cannot_bypass_revoked_execution(
    tmp_path: Path, invalid_sequence: int,
) -> None:
    from xdsh.telegram.service import _TurnProgress

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    turn = service._delivery.begin_direct(
        chat_id=42, session_key="main", session_id="test", prompt="task",
    )
    lease = service._delivery.claim_execution(turn.id, owner_id="old")
    progress = _TurnProgress(
        session_id="test", cwd=tmp_path, model="test", effective_model="test",
        fallback_model=None, reasoning_effort="off", show_thinking=False,
        language="en", resume_context=None, started_at=0, turn_id=turn.id,
        execution=lease, sequence=invalid_sequence,
    )
    service._delivery.retire_execution(lease, partial_text="original")
    newer = service._delivery.resume_execution(
        turn.id, expected_epoch=lease.epoch, owner_id="new",
    )
    service._delivery.checkpoint(turn.id, "new partial", execution=newer)
    renderer = TurnRenderer(max_answer_chars=10_000)
    renderer.accept(FinishEvent(session_id="test", reason="completed", final_text="STALE"))

    await service._persist_terminal_delivery(42, progress, renderer, outcome="completed")

    assert api.messages == [] and api.rich_messages == []
    assert service._delivery.pending_outbox(42) == ()
    saved = service._delivery.execution_checkpoint(turn.id)
    assert saved is not None and saved.partial_text == "new partial"
    await service.shutdown()


@pytest.mark.parametrize("claimed", [False, True])
async def test_direct_terminal_fallback_is_only_for_legacy_unclaimed_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, claimed: bool,
) -> None:
    from xdsh.telegram.service import _TurnProgress

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    turn = service._delivery.begin_direct(
        chat_id=42, session_key="main", session_id="test", prompt="task",
    )
    lease = service._delivery.claim_execution(turn.id, owner_id="host") if claimed else None
    progress = _TurnProgress(
        session_id="test", cwd=tmp_path, model="test", effective_model="test",
        fallback_model=None, reasoning_effort="off", show_thinking=False,
        language="en", resume_context=None, started_at=0, turn_id=turn.id, execution=lease,
    )

    def fail_finish(*args: object, **kwargs: object) -> None:
        raise DeliveryLedgerError("constructed storage failure")

    monkeypatch.setattr(service._delivery, "finish", fail_finish)
    renderer = TurnRenderer(max_answer_chars=10_000)
    renderer.accept(FinishEvent(session_id="test", reason="completed", final_text="answer"))
    await service._persist_terminal_delivery(42, progress, renderer, outcome="completed")

    assert bool(api.messages or api.rich_messages) is (not claimed)
    if not claimed:
        assert (42, "answer") in api.rich_messages
    await service.shutdown()


async def test_native_source_change_discards_old_frames_before_rendering(tmp_path: Path) -> None:
    class SourceRunner(FakeRunner):
        generation = "runtime-a"

        async def runtime_generation(self, session_id: str) -> str:
            return self.generation

        def run(self, task: str, *, session_id: str, cwd: Path, model: str | None = None,
                reasoning_effort: ReasoningEffort = "off", fallback: str | None = None,
                system_prompt: str | None = None, resume_context: str | None = None,
                ) -> AsyncIterator[RunnerEventT]:
            async def events() -> AsyncIterator[RunnerEventT]:
                yield TextEvent(session_id=session_id, text="first", sequence=1,
                                runtime_generation="runtime-a")
                self.generation = "runtime-b"
                yield TextEvent(session_id=session_id, text="STALE", sequence=1000,
                                runtime_generation="runtime-a")
                yield TextEvent(session_id=session_id, text="fresh", sequence=1,
                                runtime_generation="runtime-b")
                yield FinishEvent(session_id=session_id, reason="completed",
                                  sequence=2, runtime_generation="runtime-b")
            return events()

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=SourceRunner())
    await service.handle_update(_update("task"))
    await service.wait_idle()
    with sqlite3.connect(service._delivery.path) as connection:
        turn_id = str(connection.execute("SELECT id FROM turns").fetchone()[0])
    saved = service._delivery.execution_checkpoint(turn_id)
    assert saved is not None and saved.runtime_generation == "runtime-b"
    assert saved.producer_epoch == saved.lease.epoch == 2 and saved.sequence == 2
    assert "STALE" not in saved.partial_text
    assert all("STALE" not in text for _, text in [*api.messages, *api.rich_messages])
    await service.shutdown()


async def test_explicit_artifact_contract_survives_telegram_context(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    workspace = tmp_path / "workspaces" / "chat-42"
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "original.txt").write_text("unchanged")
    header = 'XDSH-VERIFY: {"unchanged":["original.txt"],"json":[]}'
    await service.handle_update(_update(header + "\n1. Read\n2. Check\n3. Report"))
    await service.wait_idle()
    await service.shutdown()
    assert runner.calls[0][0].splitlines()[0] == header


async def test_automatic_research_checks_survive_queued_followup(tmp_path: Path) -> None:
    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    runner = BlockingRunner()
    service = TelegramService(config, api=FakeTelegramApi(), runner=runner, delivery=ledger)
    await service.handle_update(_update("active task"))
    await asyncio.wait_for(runner.started.wait(), timeout=1)
    await service.handle_update(_update("Please reproduce the paper analysis."))
    queued = ledger.queued(42)[0]
    ledger.set_queue_mode(42, queued.id, "followup")
    runner.release.set()
    await service.wait_idle()
    await service.shutdown()
    assert len(runner.calls) == 2
    assert runner.calls[1][0].startswith("XDSH-VERIFY: ")


async def test_telegram_research_uses_host_baseline_in_actual_service_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    import shlex

    from xdsh.core.acceptance_store import load_host_baseline
    from xdsh.core.research_feasibility import unknown_feasibility
    from xdsh.ops.verify import main as verify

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

    config = _config(tmp_path)
    api = FakeTelegramApi()
    service = TelegramService(config, api=api, runner=CheckingRunner())
    try:
        await service.handle_update(_update("Please reproduce the paper analysis."))
        await service.wait_idle()
    finally:
        await service.shutdown()
    assert any("Research baseline verified." in text for _, text in api.rich_messages)
    assert len(list((config.state_root / "acceptance").glob("*.json"))) == 1


async def test_credential_task_requires_one_explicit_approval_then_runs_once(
    tmp_path: Path,
) -> None:
    """A credential-bearing foreground task is volatile until the user approves it."""

    api = FakeTelegramApi()
    runner = FakeRunner()
    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    service = TelegramService(config, api=api, runner=runner, delivery=ledger)

    secret_task = "用 API_KEY=super-secret-value 呼叫測試端點"
    await service.handle_update(_update(secret_task))

    assert runner.calls == []
    assert ledger.queued(42) == ()
    assert ledger.unknown_turns(42) == ()
    approval_message = next(
        text
        for chat_id, text in api.messages
        if chat_id == 42 and ("憑據" in text or "凭据" in text)
    )
    assert "super-secret-value" not in approval_message
    assert "可靠任務狀態不可用" not in approval_message
    approval_markup = api.keyboards[-1][2]
    approve = _button(approval_markup, "確認")

    await service.handle_update(_callback(approve.callback_data))
    await service.wait_idle()
    await service.handle_update(_callback(approve.callback_data, callback_id="callback-replay"))
    await service.shutdown()

    assert [call[0] for call in runner.calls] == [secret_task]
    assert secret_task not in "\n".join(text for _, text in api.messages)
    assert secret_task not in "\n".join(text for _, text in api.rich_messages)
    with sqlite3.connect(ledger.path) as connection:
        prompts = [row[0] for row in connection.execute("SELECT prompt FROM turns")]
    assert prompts and all("super-secret-value" not in str(prompt) for prompt in prompts)
    assert any("API_KEY=[REDACTED]" in str(prompt) for prompt in prompts)
    assert api.answered_callbacks == ["callback-1", "callback-replay"]
    assert any("已过期或已处理" in text for _, text in api.messages)


async def test_approved_credential_task_waits_in_memory_behind_active_turn(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = BlockingRunner()
    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    service = TelegramService(config, api=api, runner=runner, delivery=ledger)

    await service.handle_update(_update("active task"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    secret_task = "使用 Bearer sk-approved-secret 呼叫端點"
    await service.handle_update(_update(secret_task))
    approve = _button(api.keyboards[-1][2], "確認")
    await service.handle_update(_callback(approve.callback_data, callback_id="approve-busy"))

    assert ledger.queued(42) == ()
    assert [call[0] for call in runner.calls] == ["active task"]
    assert any("当前任务结束后自动执行" in text for _, text in api.messages)

    runner.release.set()
    await service.wait_idle()
    await service.shutdown()

    assert [call[0] for call in runner.calls] == ["active task", secret_task]
    assert api.answered_callbacks == ["approve-busy"]


async def test_credential_task_reject_and_expiry_never_start_runner(tmp_path: Path) -> None:
    now = [0.0]
    gate = CredentialApprovalGate(
        clock=lambda: now[0],
        ttl_seconds=30.0,
        token_factory=iter(("reject-token", "expire-token")).__next__,
    )
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        credential_gate=gate,
        clock=lambda: now[0],
    )

    await service.handle_update(_update("TOKEN=reject-secret-value"))
    reject = _button(api.keyboards[-1][2], "取消")
    await service.handle_update(_callback(reject.callback_data, callback_id="reject"))
    await service.handle_update(_update("TOKEN=expire-secret-value"))
    expire = _button(api.keyboards[-1][2], "確認")
    now[0] = 31.0
    await service.handle_update(_callback(expire.callback_data, callback_id="expired"))
    await service.shutdown()

    assert runner.calls == []
    assert gate.pending_count() == 0
    assert any("原文已从内存中丢弃" in text for _, text in api.messages)
    assert any("已过期或已处理" in text for _, text in api.messages)


async def test_cancel_discards_pending_credential_ticket(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("TOKEN=cancel-secret-value"))
    await service.handle_update(_update("/cancel"))
    await service.handle_update(_callback(api.keyboards[-1][2].rows[0][0].callback_data))
    await service.shutdown()

    assert runner.calls == []
    assert any("已取消待确认的凭据任务" in text for _, text in api.messages)
    assert any("已过期或已处理" in text for _, text in api.messages)


async def test_approved_credential_is_redacted_from_history_and_review(
    tmp_path: Path,
) -> None:
    class CapturingReviewer:
        def __init__(self) -> None:
            self.inputs: list[tuple[str, str]] = []

        async def review(
            self,
            *,
            user_text: str,
            final_text: str,
            tool_names: tuple[str, ...],
        ) -> LearningProposal | None:
            del tool_names
            self.inputs.append((user_text, final_text))
            return None

    secret_task = "用 API_KEY=review-secret-value 完成检查"
    config = replace(_config(tmp_path), learning_review_interval=1)
    reviewer = CapturingReviewer()
    api = FakeTelegramApi()
    runner = FakeRunner()
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        delivery=ledger,
        learning_reviewer=reviewer,
    )

    await service.handle_update(_update(secret_task))
    approve = _button(api.keyboards[-1][2], "確認")
    await service.handle_update(_callback(approve.callback_data))
    await service.wait_idle()
    await service.shutdown()

    assert reviewer.inputs
    assert all("review-secret-value" not in value for pair in reviewer.inputs for value in pair)
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert "review-secret-value" not in path.read_text(
                encoding="utf-8", errors="ignore"
            )


async def test_high_context_turn_auto_compacts_and_resets_generation(
    tmp_path: Path,
) -> None:
    class HighContextRunner(FakeRunner):
        def run(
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
            del fallback, system_prompt, resume_context
            self.calls.append((task, session_id, cwd))
            self.models.append(model)
            self.reasoning_efforts.append(reasoning_effort)

            async def events() -> AsyncIterator[RunnerEventT]:
                yield TextEvent(session_id=session_id, text="已整理。")
                yield UsageEvent(
                    session_id=session_id,
                    input_tokens=7_000,
                    output_tokens=20,
                )
                yield FinishEvent(
                    session_id=session_id,
                    reason="completed",
                    final_text="已整理。",
                )

            return events()

    config = replace(
        _config(tmp_path),
        context_window_tokens=8_192,
        auto_compact_threshold_ratio=0.70,
    )
    api = FakeTelegramApi()
    runner = HighContextRunner()
    service = TelegramService(config, api=api, runner=runner)

    await service.handle_update(_update("長上下文任務"))
    await service.wait_idle()

    snapshot = service._controls.snapshot("telegram-chat-42")
    assert runner.reset_sessions == ["telegram-chat-42"]
    assert snapshot.compaction_count == 1
    assert any("自動壓縮" in text for _, text in api.messages)
    await service.shutdown()


async def test_native_high_context_without_completed_compaction_resets_generation(
    tmp_path: Path,
) -> None:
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

        def run(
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
            del task, model, reasoning_effort, fallback, system_prompt, resume_context
            self.calls.append(("native", session_id, cwd))

            async def events() -> AsyncIterator[RunnerEventT]:
                yield UsageEvent(session_id=session_id, input_tokens=7_000, output_tokens=2)
                yield FinishEvent(session_id=session_id, reason="completed", final_text="ok")

            return events()

    config = replace(
        _config(tmp_path),
        context_window_tokens=8_192,
        auto_compact_threshold_ratio=0.70,
    )
    runner = NativeHighContextRunner()
    api = FakeTelegramApi()
    service = TelegramService(config, api=api, runner=runner)

    await service.handle_update(_update("native task"))
    await service.wait_idle()

    assert runner.reset_sessions == ["telegram-chat-42"]
    assert service._controls.snapshot("telegram-chat-42").compaction_count == 1
    assert any("原生壓縮未確認" in text for _, text in api.messages)
    await service.shutdown()


async def test_completed_native_compaction_avoids_defensive_generation_reset(
    tmp_path: Path,
) -> None:
    class NativeCompactingRunner(FakeRunner):
        @property
        def capabilities(self) -> RunnerCapabilities:
            return RunnerCapabilities(
                protocol="fake-jsonrpc",
                runtime_package="0.2.2-rc.5",
                runtime_identity="fake-native-compaction",
                native=frozenset({"prompt", "automatic_compaction"}),
                unsupported_native=frozenset(),
            )

        def run(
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
            del task, model, reasoning_effort, fallback, system_prompt, resume_context
            self.calls.append(("native", session_id, cwd))

            async def events() -> AsyncIterator[RunnerEventT]:
                yield CompactionEvent(
                    session_id=session_id,
                    action=CompactionAction.START,
                    compaction_id="compact-1",
                )
                yield CompactionEvent(
                    session_id=session_id,
                    action=CompactionAction.SUMMARY,
                    compaction_id="compact-1",
                    shadowed_items=12,
                    shadowed_tokens=6_000,
                )
                yield CompactionEvent(
                    session_id=session_id,
                    action=CompactionAction.END,
                    compaction_id="compact-1",
                )
                yield UsageEvent(session_id=session_id, input_tokens=7_000, output_tokens=2)
                yield FinishEvent(session_id=session_id, reason="completed", final_text="ok")

            return events()

    config = replace(
        _config(tmp_path),
        context_window_tokens=8_192,
        auto_compact_threshold_ratio=0.70,
        auto_compact_threshold_tokens=None,
    )
    runner = NativeCompactingRunner()
    service = TelegramService(config, api=FakeTelegramApi(), runner=runner)

    await service.handle_update(_update("native compacting task"))
    await service.wait_idle()

    snapshot = service._controls.snapshot("telegram-chat-42")
    assert runner.reset_sessions == []
    assert snapshot.compaction_count == 0
    assert snapshot.last_compaction_turn == 1
    await service.shutdown()


async def test_service_guard_stops_flail_and_sends_partial_answer(tmp_path: Path) -> None:
    class FlailingRunner(FakeRunner):
        def run(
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
            del fallback, system_prompt, resume_context
            self.calls.append((task, session_id, cwd))
            self.models.append(model)
            self.reasoning_efforts.append(reasoning_effort)

            async def events() -> AsyncIterator[RunnerEventT]:
                yield TodoEvent(
                    session_id=session_id,
                    items=(
                        TodoItem(content="盤點", status="completed"),
                        TodoItem(content="修正", status="in_progress"),
                        TodoItem(content="驗證", status="pending"),
                    ),
                )
                yield TextEvent(session_id=session_id, text="已完成盤點。")
                for index in range(3):
                    yield ToolStartEvent(
                        session_id=session_id,
                        call_id=f"repeat-{index}",
                        name="bash",
                        arguments={"command": "pwd"},
                    )
                yield TextEvent(session_id=session_id, text="不應送達")

            return events()

    config = replace(
        _config(tmp_path),
        run_guard_policy=RunGuardPolicy(
            max_same_tool_calls=3,
            warning_ratio=0.5,
        ),
    )
    api = FakeTelegramApi()
    runner = FlailingRunner()
    service = TelegramService(config, api=api, runner=runner)

    await service.handle_update(_update("執行大型任務"))
    await service.wait_idle()
    await service.shutdown()

    assert runner.cancelled == ["telegram-chat-42"]
    assert api.rich_messages == [(42, "已完成盤點。")]
    visible = "\n".join(text for _, text in api.messages)
    assert "🛑 任務保護已停止執行: 相同工具重複 3/3" in visible
    assert "📋 計畫: 1/3" in visible
    assert "此前答案與進度均已保留" in visible
    assert "任務失敗" not in visible
    assert "不應送達" not in visible


async def test_long_task_collapses_repeated_tools_and_surfaces_streamed_output(
    tmp_path: Path,
) -> None:
    class LongTaskRunner(FakeRunner):
        def run(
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
            del task, model, reasoning_effort, fallback, system_prompt, resume_context
            self.calls.append(("long", session_id, cwd))

            async def events() -> AsyncIterator[RunnerEventT]:
                yield TextEvent(session_id=session_id, text="正在分析專案。\n")
                yield ToolStartEvent(
                    session_id=session_id,
                    call_id="bash-1",
                    name="bash",
                )
                yield ToolStartEvent(
                    session_id=session_id,
                    call_id="bash-2",
                    name="bash",
                )
                yield TextEvent(
                    session_id=session_id,
                    text="測試已完成, 正在整理結果。\n",
                )
                yield ToolStartEvent(
                    session_id=session_id,
                    call_id="read-1",
                    name="read",
                )
                yield FinishEvent(
                    session_id=session_id,
                    reason="completed",
                    final_text="最終答案",
                )

            return events()

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=LongTaskRunner())

    await service.handle_update(_update("large task"))
    await service.wait_idle()
    await service.shutdown()

    progress = [text for _, text in api.messages if text.startswith(("📌 進度摘要", "进度:"))]
    assert len(progress) == 1
    assert "🧰 工具: 💻 終端 \N{MULTIPLICATION SIGN}2 · 📖 讀取" in progress[0]
    assert "正在分析專案" in progress[0]
    assert "測試已完成, 正在整理結果" in progress[0]
    progress_edits = [
        entry for entry in api.edits
        if entry[2].startswith(("📌", "⏳"))
    ]
    assert len(progress_edits) == 1
    assert api.rich_messages[-1] == (42, "最終答案")


async def test_long_task_edits_live_progress_before_the_final_answer(
    tmp_path: Path,
) -> None:
    class ManualClock:
        now = 0.0

        def __call__(self) -> float:
            return self.now

    class LiveProgressRunner(FakeRunner):
        def __init__(self, clock: ManualClock) -> None:
            super().__init__()
            self.clock = clock
            self.updated = asyncio.Event()
            self.release = asyncio.Event()

        def run(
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
            del task, model, reasoning_effort, fallback, system_prompt, resume_context

            async def events() -> AsyncIterator[RunnerEventT]:
                yield TextEvent(session_id=session_id, text="開始檢查。")
                yield ToolStartEvent(
                    session_id=session_id,
                    call_id="bash-1",
                    name="bash",
                )
                yield ToolStartEvent(
                    session_id=session_id,
                    call_id="bash-2",
                    name="bash",
                )
                self.clock.now = 5.0
                yield TextEvent(session_id=session_id, text="關鍵測試輸出可見。")
                self.updated.set()
                await self.release.wait()
                yield FinishEvent(
                    session_id=session_id,
                    reason="completed",
                    final_text="最終答案",
                )

            return events()

    clock = ManualClock()
    runner = LiveProgressRunner(clock)
    api = FakeTelegramApi()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        clock=clock,
    )

    await service.handle_update(_update("long task"))
    await asyncio.wait_for(runner.updated.wait(), timeout=1.0)
    await api.wait_for_text("關鍵測試輸出可見")

    progress = [text for _, text in api.messages if text.startswith("⏳ 進度更新")]
    assert len(progress) == 1
    assert "💻 終端 \N{MULTIPLICATION SIGN}2" in progress[0]
    assert "關鍵測試輸出可見" in progress[0]
    assert len(api.edits) == 1
    assert not api.rich_messages

    runner.release.set()
    await service.wait_idle()
    await service.shutdown()

    assert api.messages[0][1].startswith("📌 進度摘要")
    assert "關鍵測試輸出可見" in api.messages[0][1]
    assert api.rich_messages[-1] == (42, "最終答案")


async def test_quiet_model_wait_gets_a_visible_card_without_typing_action_storm(
    tmp_path: Path,
) -> None:
    class ManualClock:
        now = 0.0

        def __call__(self) -> float:
            return self.now

    class TwoTickSleep:
        def __init__(self, clock: ManualClock) -> None:
            self.clock = clock
            self.calls = 0
            self.first_tick = asyncio.Event()
            self.forever = asyncio.Event()

        async def __call__(self, seconds: float) -> None:
            self.calls += 1
            self.clock.now += seconds
            await asyncio.sleep(0)
            if self.calls == 1:
                self.first_tick.set()
                return
            await self.forever.wait()

    class QuietRunner(FakeRunner):
        def __init__(self) -> None:
            super().__init__()
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        def run(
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

            async def events() -> AsyncIterator[RunnerEventT]:
                self.started.set()
                await self.release.wait()
                yield FinishEvent(
                    session_id=session_id,
                    reason="completed",
                    final_text="完成",
                )

            return events()

    clock = ManualClock()
    sleeper = TwoTickSleep(clock)
    runner = QuietRunner()
    api = FakeTelegramApi()
    service = TelegramService(
        replace(
            _config(tmp_path),
            progress_update_seconds=2.0,
            progress_heartbeat_seconds=20.0,
        ),
        api=api,
        runner=runner,
        clock=clock,
        sleep=sleeper,
    )

    await service.handle_update(_update("quiet model"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    await asyncio.wait_for(sleeper.first_tick.wait(), timeout=1.0)
    await api.wait_for_text("等待模型")

    assert len(api.messages) == 1
    assert api.messages[0][1].startswith("⏳")
    assert "等待模型" in api.messages[0][1]
    assert api.actions == []

    runner.release.set()
    await service.wait_idle()
    await service.shutdown()


@pytest.mark.parametrize("outcome", ["completed", "error", "cancelled"])
async def test_slow_progress_transport_does_not_hold_completed_runner_answer(
    tmp_path: Path, outcome: str,
) -> None:
    class ManualClock:
        now = 10.0

        def __call__(self) -> float:
            return self.now

    class SlowProgressApi(FakeTelegramApi):
        def __init__(self) -> None:
            super().__init__()
            self.created = asyncio.Event()
            self.edit_started = asyncio.Event()
            self.release_edit = asyncio.Event()
            self.answer_delivered = asyncio.Event()

        async def send_message(
            self, chat_id: int, text: str, *,
            reply_markup: InlineKeyboardMarkup | None = None,
        ) -> int:
            result = await super().send_message(chat_id, text, reply_markup=reply_markup)
            self.created.set()
            return result

        async def edit_message(
            self, chat_id: int, message_id: int, text: str,
            *, reply_markup: InlineKeyboardMarkup | None = None,
        ) -> None:
            self.edit_started.set()
            await self.release_edit.wait()
            await super().edit_message(chat_id, message_id, text, reply_markup=reply_markup)

        async def send_markdown(self, chat_id: int, text: str) -> None:
            await super().send_markdown(chat_id, text)
            self.answer_delivered.set()

    clock = ManualClock()
    api = SlowProgressApi()

    class BufferedRunner(FakeRunner):
        async def run(
            self, task: str, *, session_id: str, cwd: Path,
            model: str | None = None, reasoning_effort: ReasoningEffort = "off",
            fallback: str | None = None, system_prompt: str | None = None,
            resume_context: str | None = None,
        ) -> AsyncIterator[RunnerEventT]:
            yield ToolStartEvent(session_id=session_id, call_id="one", name="read")
            await api.created.wait()
            clock.now += 3.0
            yield TextEvent(session_id=session_id, text="working")
            await api.edit_started.wait()
            for _ in range(200):
                yield ActivityEvent(session_id=session_id)
            if outcome == "error":
                raise RuntimeError("synthetic runner failure")
            if outcome == "cancelled":
                raise asyncio.CancelledError
            yield ToolResultEvent(session_id=session_id, call_id="one", name="read")
            yield FinishEvent(session_id=session_id, reason="completed", final_text="DONE")

    service = TelegramService(_config(tmp_path), api=api, runner=BufferedRunner(), clock=clock)
    try:
        await service.handle_update(_update("small buffered task"))
        await asyncio.wait_for(api.edit_started.wait(), timeout=1.0)
        # A pending progress edit must not hold SDK event consumption, final
        # answer persistence, or delivery. No network timing guess is needed.
        await asyncio.wait_for(api.answer_delivered.wait(), timeout=0.5)
        assert api.rich_messages[-1] == (42, "DONE" if outcome == "completed" else "working")
        assert service._delivery.health_summary().running_turns == 0
    finally:
        api.release_edit.set()
        await service.wait_idle()
        await service.shutdown()


async def test_progress_round_trip_above_interval_does_not_replay_every_chunk(
    tmp_path: Path,
) -> None:
    class ManualClock:
        now = 10.0

        def __call__(self) -> float:
            return self.now

    clock = ManualClock()

    class ThreeSecondApi(FakeTelegramApi):
        async def send_message(
            self, chat_id: int, text: str, *,
            reply_markup: InlineKeyboardMarkup | None = None,
        ) -> int:
            clock.now += 3.0
            await asyncio.sleep(0)
            return await super().send_message(chat_id, text, reply_markup=reply_markup)

        async def edit_message(
            self, chat_id: int, message_id: int, text: str,
            *, reply_markup: InlineKeyboardMarkup | None = None,
        ) -> None:
            clock.now += 3.0
            await asyncio.sleep(0)
            await super().edit_message(chat_id, message_id, text, reply_markup=reply_markup)

    class BurstRunner(FakeRunner):
        async def run(
            self, task: str, *, session_id: str, cwd: Path,
            model: str | None = None, reasoning_effort: ReasoningEffort = "off",
            fallback: str | None = None, system_prompt: str | None = None,
            resume_context: str | None = None,
        ) -> AsyncIterator[RunnerEventT]:
            yield ToolStartEvent(session_id=session_id, call_id="one", name="read")
            for i in range(200):
                yield TextEvent(session_id=session_id, text=f"chunk {i}\n")
            yield ToolResultEvent(session_id=session_id, call_id="one", name="read")
            yield FinishEvent(session_id=session_id, reason="completed", final_text="DONE")

    api = ThreeSecondApi()
    service = TelegramService(_config(tmp_path), api=api, runner=BurstRunner(), clock=clock)
    try:
        await service.handle_update(_update("small buffered task"))
        await service.wait_idle()
        assert api.rich_messages[-1] == (42, "DONE")
        assert len(api.edits) <= 3
        assert clock.now - 10.0 < 20.0
    finally:
        await service.shutdown()


async def test_progress_429_coalesces_events_and_respects_retry_after(tmp_path: Path) -> None:
    class ManualClock:
        now = 10.0

        def __call__(self) -> float:
            return self.now

    clock = ManualClock()

    class RateLimitedProgressApi(FakeTelegramApi):
        def __init__(self) -> None:
            super().__init__()
            self.attempts: list[float] = []
            self.rejected = asyncio.Event()
            self.recovered = asyncio.Event()

        async def send_message(
            self, chat_id: int, text: str, *,
            reply_markup: InlineKeyboardMarkup | None = None,
        ) -> int:
            self.attempts.append((clock.now, text))
            if len(self.attempts) == 1:
                self.rejected.set()
                raise TelegramApiError("limited", status_code=429, retry_after_seconds=30.0)
            result = await super().send_message(chat_id, text, reply_markup=reply_markup)
            self.recovered.set()
            return result

    api = RateLimitedProgressApi()

    class RateLimitRunner(FakeRunner):
        async def run(
            self, task: str, *, session_id: str, cwd: Path,
            model: str | None = None, reasoning_effort: ReasoningEffort = "off",
            fallback: str | None = None, system_prompt: str | None = None,
            resume_context: str | None = None,
        ) -> AsyncIterator[RunnerEventT]:
            yield ToolStartEvent(session_id=session_id, call_id="one", name="read")
            await api.rejected.wait()
            clock.now = 39.0
            for i in range(200):
                yield TextEvent(session_id=session_id, text=f"chunk {i}\n")
            assert [stamp for stamp, _ in api.attempts] == [10.0]
            clock.now = 41.0
            yield TextEvent(session_id=session_id, text="latest")
            await asyncio.wait_for(api.recovered.wait(), timeout=1.0)
            yield ToolResultEvent(session_id=session_id, call_id="one", name="read")
            yield FinishEvent(session_id=session_id, reason="completed", final_text="DONE")

    service = TelegramService(_config(tmp_path), api=api, runner=RateLimitRunner(), clock=clock)
    try:
        await service.handle_update(_update("progress rate limit task"))
        await service.wait_idle()
        progress_attempts = [
            stamp for stamp, text in api.attempts
            if text.startswith(("📌", "⏳"))
        ]
        assert progress_attempts == [10.0, 41.0]
        assert api.rich_messages[-1] == (42, "DONE")
    finally:
        await service.shutdown()


async def test_todo_step_transition_edits_progress_before_task_finish(
    tmp_path: Path,
) -> None:
    class ManualClock:
        now = 0.0

        def __call__(self) -> float:
            return self.now

    class TodoTransitionRunner(FakeRunner):
        def __init__(self, clock: ManualClock) -> None:
            super().__init__()
            self.clock = clock
            self.transition_consumed = asyncio.Event()
            self.release = asyncio.Event()

        def run(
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

            async def events() -> AsyncIterator[RunnerEventT]:
                yield TodoEvent(
                    session_id=session_id,
                    items=(
                        TodoItem(content="盤點", status="in_progress"),
                        TodoItem(content="修改", status="pending"),
                        TodoItem(content="驗證", status="pending"),
                    ),
                )
                await api.wait_for_text("🎯 目前: 盤點")
                self.clock.now = 1.0
                yield TodoEvent(
                    session_id=session_id,
                    items=(
                        TodoItem(content="盤點", status="completed"),
                        TodoItem(content="修改", status="in_progress"),
                        TodoItem(content="驗證", status="pending"),
                    ),
                )
                self.clock.now = 2.0
                yield TodoEvent(
                    session_id=session_id,
                    items=(
                        TodoItem(content="盤點", status="completed"),
                        TodoItem(content="修改", status="in_progress"),
                        TodoItem(content="驗證", status="pending"),
                    ),
                )
                self.transition_consumed.set()
                await self.release.wait()
                yield FinishEvent(
                    session_id=session_id,
                    reason="completed",
                    final_text="完成",
                )

            return events()

    clock = ManualClock()
    runner = TodoTransitionRunner(clock)
    api = FakeTelegramApi()
    service = TelegramService(
        replace(
            _config(tmp_path),
            progress_update_seconds=4.0,
            progress_heartbeat_seconds=20.0,
        ),
        api=api,
        runner=runner,
        clock=clock,
    )

    await service.handle_update(_update("todo task"))
    await asyncio.wait_for(runner.transition_consumed.wait(), timeout=1.0)
    await api.wait_for_text("🎯 目前: 修改")

    assert any("🎯 目前: 修改" in text for _, _, text in api.edits)
    assert any("📋 計畫: 1/3" in text for _, _, text in api.edits)
    assert len(api.edits) == 1

    runner.release.set()
    await service.wait_idle()
    await service.shutdown()


@pytest.mark.parametrize("answer", [
    "# 標題\n\n這是 **粗體**。",
    "**已完成验证。**\n\n- 结果：A 已确认。\n- 限制：B 仍未知。",  # noqa: RUF001
    "保留命令和来源。\n\n```sh\nprintf '%s\\n' 'check-only'\n```\n\n"
    "[来源](https://example.com/docs)",
])
async def test_final_answer_renders_markdown_heading_and_bold_for_telegram(
    tmp_path: Path, answer: str,
) -> None:
    class MarkdownRunner(FakeRunner):
        def run(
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
            del task, model, reasoning_effort, fallback, system_prompt, resume_context
            self.calls.append(("markdown", session_id, cwd))

            async def events() -> AsyncIterator[RunnerEventT]:
                yield FinishEvent(
                    session_id=session_id,
                    reason="completed",
                    final_text=answer,
                )

            return events()

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=MarkdownRunner())

    await service.handle_update(_update("format this"))
    await service.wait_idle()
    await service.shutdown()

    from xdsh.core.answer_contract import format_answer

    assert api.rich_messages[-1] == (42, format_answer("format this", answer))


async def test_completed_answer_shortening_is_recorded_and_usage_not_context(
    tmp_path: Path,
) -> None:
    from xdsh.core.answer_shortening import ModelReply

    class Shortener:
        calls = 0

        async def complete(self, **kwargs: str) -> ModelReply:
            self.calls += 1
            return ModelReply("brief:answer" if self.calls == 1 else
                              '{"same_claims":true,"all_conditions":true,"no_new_facts":true}',
                              12, 8)

    # Exercise the service seam with a real completed renderer and progress;
    # token accounting must not increase the runtime's retained-context meter.
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner(),
                              answer_shortener=Shortener())
    from xdsh.telegram.render import ProgressRenderer
    from xdsh.telegram.service import _TurnProgress

    renderer = TurnRenderer(max_answer_chars=1000)
    renderer.text_parts = ["brief:answer " * 20]
    progress = _TurnProgress(session_id="s", cwd=tmp_path, model="test-model",
                             effective_model="test-model", fallback_model=None,
                             reasoning_effort="off", show_thinking=False,
                             language="zh-CN", resume_context=None, started_at=0,
                             turn_id="synthetic", live=ProgressRenderer())
    await service._shorten_completed_answer("50字内", progress, renderer)
    assert renderer.text_parts == ["brief:answer"]
    assert progress.live.input_tokens == 24 and progress.live.output_tokens == 16
    assert progress.live.last_context_tokens == 0
    await service.shutdown()


def test_renderer_omits_success_boilerplate_and_reports_terminal_error_once() -> None:
    successful = TurnRenderer(max_answer_chars=1_000)
    successful.accept(FinishEvent(session_id="session", reason="completed", final_text="answer"))
    assert successful.terminal_notice() is None

    failed = TurnRenderer(max_answer_chars=1_000)
    progress = failed.accept(
        ErrorEvent(
            session_id="session",
            code="DSH_TURN_ERROR",
            message="provider error",
        )
    )
    failed.accept(FinishEvent(session_id="session", reason="error"))

    assert progress == "執行錯誤 (DSH_TURN_ERROR)。"
    assert failed.terminal_notice() == "執行錯誤 (DSH_TURN_ERROR); 目前沒有可保留的輸出。"


def test_renderer_error_terminal_notice_keeps_partial_output_and_429_metadata() -> None:
    renderer = TurnRenderer(max_answer_chars=1_000)
    renderer.accept(TextEvent(session_id="session", text="partial answer"))
    renderer.accept(
        ErrorEvent(
            session_id="session",
            code="RATE_LIMIT_EXHAUSTED",
            message="private provider response",
            status_code=429,
            retry_after_seconds=2.5,
        )
    )
    renderer.accept(FinishEvent(session_id="session", reason="error"))

    notice = renderer.terminal_notice()

    assert notice == "執行錯誤 (HTTP 429 限流); 已保留部分輸出。退避 2.5s。"
    assert "private provider response" not in notice


@pytest.mark.parametrize("language", ["zh-CN", "zh-TW", "en"])
@pytest.mark.parametrize("code", ["TIMEOUT", "INVALID_REQUEST", "UPSTREAM_STREAM_INCOMPLETE"])
def test_renderer_provider_error_has_recovery_hint(language: str, code: str) -> None:
    renderer = TurnRenderer(max_answer_chars=1_000, language=language)
    renderer.accept(ErrorEvent(session_id="session", code=code, message="private detail"))
    renderer.accept(FinishEvent(session_id="session", reason="error"))
    notice = renderer.terminal_notice() or ""
    assert "\n" in notice
    assert "/doctor" in notice
    assert "private detail" not in notice


def test_renderer_error_code_is_safe_for_progress_and_terminal_messages() -> None:
    renderer = TurnRenderer(max_answer_chars=1_000)
    progress = renderer.accept(
        ErrorEvent(
            session_id="session",
            code="provider/path\nTOKEN=secret-value",
            message="private detail",
        )
    )
    renderer.accept(FinishEvent(session_id="session", reason="error"))

    assert progress == "執行錯誤 (provider_path_TOKEN_REDACTED)。"
    assert renderer.terminal_notice() == (
        "執行錯誤 (provider_path_TOKEN_REDACTED); 目前沒有可保留的輸出。"
    )
    assert "secret-value" not in (progress or "")
    assert "private detail" not in (progress or "")


def test_guard_stop_is_actionable_and_keeps_incomplete_todo_truthful() -> None:
    guard = GuardEvent(
        session_id="session",
        action=GuardAction.STOP,
        reason=GuardReason.TOKEN_BUDGET,
        observed=2_010_000,
        limit=2_000_000,
    )
    progress = ProgressRenderer()
    progress.accept(
        TodoEvent(
            session_id="session",
            items=(
                TodoItem(content="收集", status="completed"),
                TodoItem(content="整理", status="in_progress"),
                TodoItem(content="輸出", status="pending"),
            ),
        )
    )
    progress.accept(guard)
    progress.accept(FinishEvent(session_id="session", reason="guarded"))
    turn = TurnRenderer(max_answer_chars=1_000)
    turn.accept(TextEvent(session_id="session", text="可用的部分答案"))
    turn.accept(guard)
    turn.accept(FinishEvent(session_id="session", reason="guarded"))

    rendered = progress.render(final=True, elapsed_seconds=300)

    assert rendered is not None
    assert "📋 計畫: 1/3" in rendered
    assert "🛑 任務保護已停止執行: 累計 Token 2.0m/2.0m" in rendered
    assert "100%" not in rendered
    assert turn.answer_chunks() == ("可用的部分答案",)
    assert turn.terminal_notice() == (
        "🛡️ 任務保護已停止執行: 累計 Token 2.0m/2.0m\n"
        "此前答案與進度均已保留；請先核對原因再續作。"  # noqa: RUF001
    )


def test_progress_renderer_is_bounded_and_never_exposes_reasoning() -> None:
    renderer = ProgressRenderer()
    renderer.accept(ReasoningEvent(session_id="session", text="private reasoning"))
    renderer.accept(TextEvent(session_id="session", text="甲" * 4_000))
    renderer.accept(ToolStartEvent(session_id="session", call_id="bash-1", name="bash"))
    renderer.accept(ToolStartEvent(session_id="session", call_id="bash-2", name="bash"))
    for index in range(20):
        renderer.accept(
            ToolStartEvent(
                session_id="session",
                call_id=f"tool-{index}",
                name=f"tool-{index}-" + "x" * 100,
            )
        )

    rendered = renderer.render(final=False, elapsed_seconds=65)

    assert rendered is not None
    assert "💻 終端 \N{MULTIPLICATION SIGN}2" in rendered
    assert "另 13 種" in rendered
    assert "private reasoning" not in rendered
    assert len(rendered) <= TELEGRAM_TEXT_CHUNK


def test_progress_renderer_surfaces_structured_model_retries() -> None:
    renderer = ProgressRenderer()

    renderer.accept(
        RetryEvent(session_id="session", provider="litellm-anthropic"),
        elapsed_seconds=30,
    )
    renderer.accept(
        RetryEvent(session_id="session", provider="private-provider-name"),
        elapsed_seconds=45,
    )

    rendered = renderer.render(final=False, elapsed_seconds=45)

    assert rendered is not None
    assert rendered.startswith("⏳ 進度更新 · 🔁 模型重試")
    assert "🔁 上游模型重試: 2 次 · 系統已自動續跑" in rendered
    assert "litellm-anthropic" not in rendered
    assert "private-provider-name" not in rendered


def test_progress_renderer_surfaces_subagent_lifecycle_and_bounded_output() -> None:
    renderer = ProgressRenderer()
    renderer.accept(
        SubagentEvent(
            session_id="session",
            child_session_id="child-1",
            action=SubagentAction.STARTED,
        )
    )
    renderer.accept(
        SubagentEvent(
            session_id="session",
            child_session_id="child-1",
            action=SubagentAction.FINISHED,
            status="ok",
            final_text="子代理完成資料整理",
        )
    )

    rendered = renderer.render(final=False, elapsed_seconds=12)

    assert rendered is not None
    assert "🤖 子代理: 完成 1/1" in rendered
    assert "子代理完成資料整理" in rendered


def test_progress_renderer_warns_when_latest_model_context_is_large() -> None:
    renderer = ProgressRenderer()
    renderer.accept(UsageEvent(session_id="session", input_tokens=89_725, output_tokens=1_800))

    rendered = renderer.render(final=False, elapsed_seconds=60)

    assert rendered is not None
    assert "⚠️ 長上下文: 本回合峰值 89.7k · 後續模型步驟可能變慢" in rendered


def test_progress_renderer_uses_semantic_icons_and_plain_language_tool_labels() -> None:
    renderer = ProgressRenderer()
    renderer.accept(TextEvent(session_id="session", text="已完成初步盤點。", delta=False))
    renderer.accept(
        TodoEvent(
            session_id="session",
            items=(
                TodoItem(content="盤點", status="completed"),
                TodoItem(content="修改程式", status="in_progress"),
                TodoItem(content="部署", status="pending"),
            ),
        ),
        elapsed_seconds=20,
    )
    renderer.accept(
        ArtifactEvent(
            session_id="session",
            operation="write",
            path="/workspace/report.md",
        )
    )
    for call_id, name in (
        ("bash-1", "bash"),
        ("bash-2", "bash"),
        ("read-1", "read"),
        ("edit-1", "str_replace_editor"),
        ("todo-1", "todo_write"),
        ("custom-1", "custom_tool"),
    ):
        renderer.accept(
            ToolStartEvent(session_id="session", call_id=call_id, name=name),
            elapsed_seconds=20,
        )
        if call_id != "custom-1":
            renderer.accept(
                ToolResultEvent(session_id="session", call_id=call_id, name=name),
                elapsed_seconds=20,
            )
    renderer.accept(UsageEvent(session_id="session", input_tokens=1_200, output_tokens=300))

    rendered = renderer.render(final=False, elapsed_seconds=25)

    assert rendered is not None
    assert rendered.startswith("⏳ 進度更新 · ⚙️ 執行工具 · ⏱️ 25 秒")
    assert (
        "🧰 工具: 💻 終端 \N{MULTIPLICATION SIGN}2 · 📖 讀取 · "
        "✏️ 編輯 · ✅ 待辦 · 🧰 custom_tool" in rendered
    )
    assert "📋 計畫: 1/3" in rendered
    assert "🎯 目前: 修改程式" in rendered
    assert "⏭️ 下一步: 部署" in rendered
    assert "🔄 執行中: 🧰 custom_tool · 已 5 秒" in rendered
    assert "📊 用量: 入 1.2k · 出 300" in rendered
    assert "最近檔案" not in rendered
    assert "💬 最新輸出:" in rendered


def test_progress_renderer_merges_tools_by_canonical_type() -> None:
    renderer = ProgressRenderer()
    for index in range(2):
        renderer.accept(ToolStartEvent(
            session_id="session", call_id=f"mcp-a-{index}", name="mcp__fetch",
        ))
    for index in range(11):
        renderer.accept(ToolStartEvent(
            session_id="session", call_id=f"mcp-b-{index}", name="mcp.web_search",
        ))

    rendered = renderer.render(final=False, elapsed_seconds=3)

    assert rendered is not None
    assert "🔌 MCP ×13" in rendered  # noqa: RUF001
    assert "🔌 MCP ×2" not in rendered  # noqa: RUF001
    assert "🔌 MCP ×11" not in rendered  # noqa: RUF001


@pytest.mark.parametrize("language,marker", [("zh-CN", "原文"), ("zh-TW", "原文"),
                                             ("en", "original")])
def test_progress_quotes_are_identified_as_original_not_translated_summary(
    language: str, marker: str,
) -> None:
    renderer = ProgressRenderer(language=language)
    renderer.accept(TextEvent(session_id="session", text="Checking the dependency graph."))
    rendered = renderer.render(final=False, elapsed_seconds=5) or ""
    assert marker in rendered
    assert "Checking the dependency graph." in rendered


def test_successful_finish_preserves_unreconciled_todo_without_faking_completion() -> None:
    todo = TodoEvent(
        session_id="session",
        items=(
            TodoItem(content="收集資料", status="completed"),
            TodoItem(content="整理資料", status="completed"),
            TodoItem(content="輸出報告", status="in_progress"),
        ),
    )

    successful = ProgressRenderer()
    successful.accept(todo, elapsed_seconds=60)
    before_finish = successful.render(final=False, elapsed_seconds=60)
    successful.accept(FinishEvent(session_id="session", reason="completed"))
    after_finish = successful.render(final=True, elapsed_seconds=61)

    cancelled = ProgressRenderer()
    cancelled.accept(todo, elapsed_seconds=60)
    cancelled.accept(FinishEvent(session_id="session", reason="aborted", cancelled=True))
    after_cancel = cancelled.render(final=True, elapsed_seconds=61)

    failed = ProgressRenderer()
    failed.accept(todo, elapsed_seconds=60)
    failed.accept(ErrorEvent(session_id="session", code="DSH_TURN_ERROR", message="failed"))
    failed.accept(FinishEvent(session_id="session", reason="error"))
    after_failure = failed.render(final=True, elapsed_seconds=61)

    assert before_finish is not None and "📋 計畫: 2/3" in before_finish
    assert after_finish is not None and "📋 計畫: 2/3" in after_finish
    assert "100%" not in after_finish
    assert "清單尚未核對" in after_finish
    assert "🎯 目前:" not in after_finish
    assert after_cancel is not None and "📋 計畫: 2/3" in after_cancel
    assert after_failure is not None and "📋 計畫: 2/3" in after_failure


async def test_ten_step_plan_publishes_each_milestone_without_waiting_for_finish(
    tmp_path: Path,
) -> None:
    class Clock:
        now = 0.0

        def __call__(self) -> float:
            return self.now

    class MilestoneRunner(FakeRunner):
        def __init__(self) -> None:
            super().__init__()
            self.observed = asyncio.Event()
            self.release = asyncio.Event()

        def run(self, task: str, **kwargs: Any) -> AsyncIterator[RunnerEventT]:
            async def events() -> AsyncIterator[RunnerEventT]:
                for done in range(4):
                    clock.now = float(done)
                    yield TodoEvent(session_id=kwargs["session_id"], items=tuple(
                        TodoItem(content=f"Step {index + 1}", status=(
                            "completed" if index < done
                            else "in_progress" if index == done else "pending"
                        )) for index in range(10)
                    ))
                    await api.wait_for_text(f"{done * 10}%")
                self.observed.set()
                await self.release.wait()
                yield FinishEvent(session_id=kwargs["session_id"], reason="completed")
            return events()

    clock = Clock()
    api = FakeTelegramApi()
    runner = MilestoneRunner()
    service = TelegramService(
        replace(_config(tmp_path), progress_update_seconds=4.0, progress_heartbeat_seconds=20.0),
        api=api, runner=runner, clock=clock,
    )
    try:
        await service.handle_update(_update("ten step task"))
        await asyncio.wait_for(runner.observed.wait(), timeout=2.0)
        for percent in (10, 20, 30):
            assert any(f"{percent}%" in text for _, _, text in api.edits)
    finally:
        runner.release.set()
        await service.shutdown()


def test_stale_plan_is_labelled_and_refreshes_on_real_todo_event() -> None:
    renderer = ProgressRenderer(language="en")
    renderer.accept(TodoEvent(session_id="s", items=(
        TodoItem(content="A", status="in_progress"), TodoItem(content="B", status="pending"),
    )), elapsed_seconds=10)
    stale = renderer.render(final=False, elapsed_seconds=80) or ""
    assert "Plan snapshot" in stale
    assert "Plan snapshot 0/2" in stale
    assert "last updated 1m 10s ago" in stale
    assert "0%" not in stale
    assert "Current: A" not in stale
    assert "Next: B" not in stale
    renderer.accept(TodoEvent(session_id="s", items=(
        TodoItem(content="A", status="completed"), TodoItem(content="B", status="in_progress"),
    )), elapsed_seconds=81)
    rendered = renderer.render(final=False, elapsed_seconds=82) or ""
    assert "Plan snapshot" not in rendered
    assert "1/2" in rendered and "Current: B" in rendered


@pytest.mark.parametrize("language,marker", [
    ("zh-CN", "计划快照"), ("zh-TW", "計畫快照"), ("en", "Plan snapshot"),
])
def test_stale_plan_does_not_label_old_counts_or_eta_as_live_progress(
    language: str, marker: str,
) -> None:
    renderer = ProgressRenderer(language=language)
    renderer.accept(TodoEvent(session_id="s", items=(
        TodoItem(content="A", status="completed"),
        TodoItem(content="B", status="in_progress"),
        TodoItem(content="C", status="pending"),
    )), elapsed_seconds=0)
    renderer.accept(ToolStartEvent(session_id="s", call_id="call", name="read"),
                    elapsed_seconds=70)
    stale = renderer.render(final=False, elapsed_seconds=70) or ""
    assert marker in stale and "1/3" in stale
    assert "33%" not in stale and "▰" not in stale and "▱" not in stale
    assert "⏭️" not in stale and "🎯" not in stale
    assert "ETA" not in stale and "剩餘" not in stale and "剩余" not in stale
    assert "🧰" in stale  # Actual tool activity stays visible.
    assert renderer.todo_items[1].status == "in_progress"  # No fabricated state.


def test_identical_todo_event_is_a_fresh_confirmation_not_a_clock_tick() -> None:
    renderer = ProgressRenderer(language="en")
    snapshot = TodoEvent(session_id="s", items=(
        TodoItem(content="A", status="in_progress"), TodoItem(content="B", status="pending"),
    ))
    renderer.accept(snapshot, elapsed_seconds=0)
    assert "Plan snapshot" in (renderer.render(final=False, elapsed_seconds=60) or "")
    renderer.accept(snapshot, elapsed_seconds=61)
    fresh = renderer.render(final=False, elapsed_seconds=62) or ""
    assert "Plan snapshot" not in fresh
    assert "0%" in fresh and "Current: A" in fresh
    assert renderer.todo_updated_at == 61


def test_stale_plan_shows_recent_real_activity_without_inventing_completion() -> None:
    renderer = ProgressRenderer(language="en")
    renderer.accept(TodoEvent(session_id="s", items=(
        TodoItem(content="Research", status="in_progress"),
        TodoItem(content="Report", status="pending"),
    )), elapsed_seconds=0)
    renderer.accept(ToolStartEvent(session_id="s", call_id="r", name="read"),
                    elapsed_seconds=95)
    renderer.accept(ToolResultEvent(session_id="s", call_id="r", content="result"),
                    elapsed_seconds=99)
    renderer.accept(UsageEvent(session_id="s", input_tokens=10, output_tokens=2),
                    elapsed_seconds=100)
    text = renderer.render(final=False, elapsed_seconds=102) or ""
    assert "Live activity" in text
    assert "1 tool results" in text and "1 model rounds" in text
    assert "2s ago" in text
    assert "Plan snapshot 0/2" in text and "0%" not in text
    later = renderer.render(final=False, elapsed_seconds=112) or ""
    assert "12s ago" in later  # Clock does not refresh actual activity.
    assert renderer.todo_items[0].status == "in_progress"


def test_progress_renderer_restores_task_list_activity_eta_usage_and_redaction() -> None:
    renderer = ProgressRenderer()
    renderer.accept(
        TodoEvent(
            session_id="session",
            items=(
                TodoItem(content="盤點現況", status="completed"),
                TodoItem(content="建立測試", status="completed"),
                TodoItem(content="執行測試", status="in_progress"),
                TodoItem(content="部署驗證", status="pending"),
            ),
        ),
        elapsed_seconds=120,
    )
    renderer.accept(
        TextEvent(
            session_id="session",
            text="正在檢查 Bearer sk-supersecretvalue",
        ),
        elapsed_seconds=120,
    )
    renderer.accept(
        ToolStartEvent(
            session_id="session",
            call_id="editor-1",
            name="str_replace_editor",
            arguments={"command": "view", "path": "/workspace/project/render.py"},
        ),
        elapsed_seconds=120,
    )
    renderer.accept(
        UsageEvent(
            session_id="session",
            input_tokens=1_250,
            output_tokens=460,
            cache_read_tokens=3_000,
        ),
        elapsed_seconds=120,
    )
    renderer.accept(
        ArtifactEvent(
            session_id="session",
            operation="write",
            path="/workspace/project/result.md",
        ),
        elapsed_seconds=120,
    )

    # This case verifies a fresh plan's ETA and redaction. An unchanged,
    # structured confirmation keeps it fresh without inventing completion.
    renderer.accept(TodoEvent(session_id="session", items=renderer.todo_items),
                    elapsed_seconds=180)
    rendered = renderer.render(final=False, elapsed_seconds=180)

    assert rendered is not None
    assert rendered.startswith("⏳ 進度更新 · ⚙️ 執行工具 · ⏱️ 3 分 0 秒")
    assert "📋 計畫: 2/4 ▰▰▰▰▰▰▰▱▱▱▱▱▱▱ 50%" in rendered
    assert "🎯 目前: 執行測試" in rendered
    assert "⏭️ 下一步: 部署驗證" in rendered
    assert "⌛ 粗估剩餘: 3 分 0 秒" in rendered
    assert "🔄 執行中: ✏️ 編輯 · render.py · 已 1 分 0 秒" in rendered
    assert "📊 用量: 入 1.2k · 出 460 · 快取 3.0k" in rendered
    assert "最近檔案" not in rendered
    assert "sk-supersecretvalue" not in rendered
    assert "Bearer ***" in rendered

    renderer.accept(
        ToolResultEvent(
            session_id="session",
            call_id="editor-1",
            name="str_replace_editor",
        ),
        elapsed_seconds=181,
    )
    settled = renderer.render(final=False, elapsed_seconds=181)
    assert settled is not None
    assert "🔄 執行中:" not in settled


async def test_quiet_active_tool_gets_a_heartbeat_edit(tmp_path: Path) -> None:
    class ManualClock:
        now = 0.0

        def __call__(self) -> float:
            return self.now

    class ControlledSleep:
        def __init__(self, clock: ManualClock) -> None:
            self.clock = clock
            self.allowed = asyncio.Event()
            self.heartbeat = asyncio.Event()
            self.forever = asyncio.Event()

        async def __call__(self, seconds: float) -> None:
            await self.allowed.wait()
            self.clock.now += seconds
            await asyncio.sleep(0)
            if self.clock.now >= 24:
                self.heartbeat.set()
                await self.forever.wait()

    clock = ManualClock()
    sleeper = ControlledSleep(clock)
    runner = BlockingRunner()
    api = FakeTelegramApi()
    config = replace(_config(tmp_path), progress_heartbeat_seconds=20.0)
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        clock=clock,
        sleep=sleeper,
    )

    await service.handle_update(_update("quiet tool"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    sleeper.allowed.set()
    await asyncio.wait_for(sleeper.heartbeat.wait(), timeout=1.0)

    assert any("🔄 執行中: 💻 終端" in text for _, _, text in api.edits)

    runner.release.set()
    await service.wait_idle()
    await service.shutdown()


async def test_explicit_one_second_progress_clock_updates_without_runner_events(
    tmp_path: Path,
) -> None:
    from xdsh.telegram.service import _TurnProgress

    now = [0.0]
    api = FakeTelegramApi()

    class TimedService(TelegramService):
        async def _wait_for_progress(self, progress: _TurnProgress, seconds: float) -> None:
            now[0] += seconds
            if len(api.edits) >= 2:
                progress.refresh_final = True

    config = replace(_config(tmp_path), progress_update_seconds=1.0,
                     progress_heartbeat_seconds=1.0)
    service = TimedService(config, api=api, runner=FakeRunner(), clock=lambda: now[0])
    progress = _TurnProgress(
        session_id="clock-test", cwd=tmp_path, model="model", effective_model="model",
        fallback_model=None, reasoning_effort="off", show_thinking=False,
        language="zh-TW", resume_context=None, started_at=0.0, turn_id="clock-test",
    )
    await service._activity_loop(42, progress)
    assert len(api.messages) == 1
    assert "⏱️ 2 秒\n" in api.edits[0][2]
    assert "⏱️ 3 秒\n" in api.edits[1][2]
    assert len({message_id for _, message_id, _ in api.edits}) == 1
    assert progress.live.todo_items == ()  # A clock tick is not task progress.
    assert progress.first_event_ms is None  # Nor is it model activity.


@pytest.mark.parametrize("language", ["zh-TW", "zh-CN", "en", "ja", "de"])
def test_long_progress_clock_keeps_second_resolution(language: str) -> None:
    from xdsh.telegram.render import format_elapsed

    assert format_elapsed(3601, language=language) != format_elapsed(3602, language=language)
    assert format_elapsed(90001, language=language) != format_elapsed(90002, language=language)


async def test_progress_flood_cooldown_learns_spacing_across_turns(tmp_path: Path) -> None:
    from xdsh.telegram.service import _TurnProgress

    now = [10.0]

    class FloodApi(FakeTelegramApi):
        attempts = 0

        async def edit_message(
            self, chat_id: int, message_id: int, text: str,
            *, reply_markup: InlineKeyboardMarkup | None = None,
        ) -> None:
            self.attempts += 1
            if self.attempts == 1:
                raise TelegramApiError("limited", status_code=429, retry_after_seconds=120)
            await super().edit_message(chat_id, message_id, text, reply_markup=reply_markup)

    api = FloodApi()
    await api.send_message(42, "initial")
    config = replace(_config(tmp_path), progress_update_seconds=1.0,
                     progress_heartbeat_seconds=1.0)
    service = TelegramService(config, api=api, runner=FakeRunner(),
                              clock=lambda: now[0])

    def progress(key: str) -> _TurnProgress:
        return _TurnProgress(
            session_id=key, cwd=tmp_path, model="model", effective_model="model",
            fallback_model=None, reasoning_effort="off", show_thinking=False,
            language="en", resume_context=None, started_at=0, turn_id=key, message_id=1,
        )

    first = progress("first")
    await service._refresh_progress(42, first, force=True)
    now[0] = 129
    # Even a new turn cannot evade the chat's Retry-After.
    second = progress("second")
    await service._refresh_progress(42, second, force=True)
    assert api.attempts == 1
    now[0] = 130
    await service._refresh_progress(42, second, force=True)
    assert api.attempts == 2
    now[0] = 131
    await service._refresh_progress(42, second, force=True)
    assert api.attempts == 2  # Do not resume the same one-second flood pattern.
    now[0] = 134
    await service._refresh_progress(42, second, force=True)
    assert api.attempts == 3
    now[0] = 135
    await service._refresh_progress(42, second, force=True, final=True)
    assert api.attempts == 4  # Final summary bypasses learned spacing, not Retry-After.


async def test_busy_status_cancel_and_new_session_commands(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = BlockingRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("long task"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    await service.handle_update(_update("second task"))
    await service.handle_update(_update("/status"))
    await service.handle_update(_update("/new"))
    await service.handle_update(_update("/cancel"))
    await service.wait_idle()
    await service.handle_update(_update("/new"))
    await service.shutdown()

    texts = [text for _, text in api.messages]
    assert any(text.startswith("📥 已排隊 ") for text in texts)
    assert any(
        text.startswith("📍 XDSH 狀態")
        and "⏳ 進度更新" in text
        and "名稱: Main" in text
        for text in texts
    )
    from xdsh.core.settings_i18n import settings_text
    assert settings_text("zh-TW", "busy") in texts
    assert texts.count("任務已取消。") == 2
    assert [call[0] for call in runner.calls] == ["long task", "second task"]
    assert runner.cancelled == ["telegram-chat-42"]
    assert runner.reset_sessions == []
    assert any("已建立並切換到會話" in text for text in texts)


async def test_background_job_keeps_foreground_chat_responsive_and_delivers_result(
    tmp_path: Path,
) -> None:
    class ConcurrentRunner(FakeRunner):
        def __init__(self) -> None:
            super().__init__()
            self.background_started = asyncio.Event()
            self.background_release = asyncio.Event()
            self.foreground_started = asyncio.Event()

        def run(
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
            self.calls.append((task, session_id, cwd))
            self.models.append(model)
            self.reasoning_efforts.append(reasoning_effort)
            self.fallbacks.append(fallback)
            self.resume_contexts.append(resume_context)
            self.system_prompts.append(system_prompt)

            async def events() -> AsyncIterator[RunnerEventT]:
                if session_id.startswith("telegram-job-"):
                    yield TextEvent(session_id=session_id, text="background partial")
                    self.background_started.set()
                    await self.background_release.wait()
                    yield FinishEvent(
                        session_id=session_id,
                        reason="completed",
                        final_text="background result",
                    )
                    return
                self.foreground_started.set()
                yield FinishEvent(
                    session_id=session_id,
                    reason="completed",
                    final_text="foreground result",
                )

            return events()

    ids = iter(("aaaa1111", "bbbb2222"))
    config = _config(tmp_path)
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=lambda: next(ids),
    )
    api = FakeTelegramApi()
    runner = ConcurrentRunner()
    metrics = RunMetricsStore(config.state_root / "background-metrics.sqlite3")
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        jobs=board,
        metrics=metrics,
    )

    await service.handle_update(_update("/background collect evidence"))
    await asyncio.wait_for(runner.background_started.wait(), timeout=1.0)
    await service.handle_update(_update("/status"))
    await service.handle_update(_update("foreground question"))

    await asyncio.wait_for(runner.foreground_started.wait(), timeout=1.0)
    await service.handle_update(_update("/jobs"))

    assert any("共享目前會話 workspace" in text for _, text in api.messages)
    assert any("🧩 背景看板: running 1" in text for _, text in api.messages)
    assert any("aaaa1111" in text and "running" in text for _, text in api.messages)
    assert {call[1] for call in runner.calls} == {
        "telegram-job-42-aaaa1111",
        "telegram-chat-42",
    }

    runner.background_release.set()
    await service.wait_idle()
    await service.shutdown()

    assert board.get(7, 42, "aaaa1111").status == "completed"
    assert any("background result" in text for _, text in api.rich_messages)
    assert any("foreground result" in text for _, text in api.rich_messages)
    assert runner.reset_sessions == ["telegram-job-42-aaaa1111"]
    summary = metrics.summary(since=0)
    assert (summary.total, summary.succeeded) == (2, 2)


async def test_jobs_cancel_stops_only_named_background_agent(tmp_path: Path) -> None:
    config = _config(tmp_path)
    ids = iter(("aaaa1111", "bbbb2222"))
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=lambda: next(ids),
    )
    api = FakeTelegramApi()
    runner = BlockingRunner()
    service = TelegramService(config, api=api, runner=runner, jobs=board)

    await service.handle_update(_update("/background long analysis"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    await service.handle_update(_update("/jobs cancel aaaa1111"))
    await service.wait_idle()
    await service.shutdown()

    assert runner.cancelled == ["telegram-job-42-aaaa1111"]
    assert runner.reset_sessions == ["telegram-job-42-aaaa1111"]
    assert board.get(7, 42, "aaaa1111").status == "cancelled"
    assert any("背景工作 aaaa1111 · cancelled" in text for _, text in api.messages)


async def test_jobs_board_and_stats_use_bounded_owner_scoped_projection(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=iter(("aaaa1111", "bbbb2222", "cccc3333", "dddd4444")).__next__,
        clock=lambda: 1_000.0,
        max_parallel_jobs=1,
    )
    first = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="private prompt must stay out of board projection",
            model="test-model",
        )
    )
    second = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="queued private prompt",
            model="test-model",
        )
    )
    board.submit(
        JobRequest(
            owner_user_id=8,
            chat_id=84,
            session_key="main",
            source_session_id="telegram-chat-84",
            task="other owner prompt",
            model="test-model",
        )
    )
    lease = board.tick("worker").leases[0]
    assert lease.job.id == first.id

    api = FakeTelegramApi()
    service = TelegramService(config, api=api, runner=FakeRunner(), jobs=board)
    await service.handle_update(_update("/jobs board running"))
    await service.handle_update(_update("/jobs stats"))
    await service.handle_update(_update("/jobs board queued"))
    await service.shutdown()

    text = "\n".join(message for _, message in api.messages)
    assert first.id in text
    assert second.id in text
    assert "private prompt" not in text
    assert "other owner prompt" not in text
    assert "partial 0字/result 0字" in text
    assert "age" in text and "lease" in text


async def test_jobs_inspect_is_metadata_only_and_owner_scoped(tmp_path: Path) -> None:
    config = _config(tmp_path)
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=iter(("aaaa1111", "bbbb2222")).__next__,
        clock=lambda: 1_000.0,
    )
    job = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="private inspect task",
            model="test-model",
        )
    )
    api = FakeTelegramApi()
    service = TelegramService(config, api=api, runner=FakeRunner(), jobs=board)
    await service.handle_update(_update(f"/jobs inspect {job.id}"))
    await service.handle_update(_update(f"/jobs inspect {job.id}"))
    await service.handle_update(_update(f"/jobs inspect {job.id}"))
    await service.shutdown()

    text = "\n".join(message for _, message in api.messages)
    assert f"metadata · {job.id}" in text
    assert "private inspect task" not in text
    assert "audit=empty" in text

    other_api = FakeTelegramApi()
    other_service = TelegramService(
        replace(config, allowed_user_ids=frozenset({8})),
        api=other_api,
        runner=FakeRunner(),
        jobs=board,
    )
    await other_service.handle_update(_update(f"/jobs inspect {job.id}", user_id=8))
    await other_service.shutdown()
    assert job.id not in "\n".join(message for _, message in other_api.messages)


async def test_jobs_self_check_reports_full_shared_snapshot_registry_without_runner(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=iter(("aaaa1111", "bbbb2222")).__next__,
    )
    board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="private self-check task must not be disclosed",
            model="test-model",
        )
    )
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(config, api=api, runner=runner, jobs=board)

    await service.handle_update(_update("/jobs self-check"))
    await service.shutdown()

    output = api.messages[-1][1]
    assert "jobs contract self-check" in output
    assert "overall=pass" in output
    for label in (
        "board=pass",
        "stats=pass",
        "snapshot=pass",
        "check=pass",
        "contract-validate=pass",
        "inspect=pass",
        "diff=pass",
        "validate=pass",
        "bundle=pass",
        "verify=pass",
        "events=pass",
        "events-validate=pass",
        "health=pass",
    ):
        assert label in output
    assert "fingerprint/bundle manifest: pass" in output
    assert "private self-check task" not in output
    assert runner.calls == []


async def test_jobs_contract_validation_document_is_state_free_and_bounded(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    board = DurableJobBoard(config.state_root / "telegram")
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(config, api=api, runner=runner, jobs=board)

    probes = snapshot_contract_probe_set(
        owner_user_id=7,
        chat_id=42,
        observed_at=1_000.0,
    )
    report = snapshot_contract_report({"cli": probes, "telegram": probes})
    contract = snapshot_payload(
        "jobs_contract_check",
        "owner-chat",
        {
            "state_present": False,
            "audit_integrity": {
                "status": "empty",
                "checked_events": 0,
                "first_bad_sequence": None,
            },
            "stale_policy": {
                "status": "normal",
                "running_jobs": 0,
                "pending_jobs": 0,
            },
            "checks": report["checks"],
            "registry": report["registry"],
        },
    )
    encoded = json.dumps(contract, separators=(",", ":")).encode("utf-8")
    api.downloads["contract-file"] = encoded
    update = {
        "update_id": 20,
        "message": {
            "message_id": 21,
            "chat": {"id": 42},
            "from": {"id": 7},
            "caption": "/jobs validate-contract",
            "document": {
                "file_id": "contract-file",
                "file_name": "jobs-contract.json",
                "mime_type": "application/json",
                "file_size": len(encoded),
            },
        },
    }
    before = board.path.stat().st_mtime_ns if board.path.exists() else None
    await service.handle_update(update)
    output = api.messages[-1][1]
    assert "jobs contract 有效" in output
    assert "status=pass" in output
    assert "adapters=cli,telegram" in output
    assert "無狀態驗證" in output
    assert runner.calls == []
    if before is None:
        assert not board.path.exists()
    else:
        assert board.path.stat().st_mtime_ns == before

    drifted = json.loads(encoded)
    drifted["registry"]["version"] = 99
    drifted_bytes = json.dumps(drifted, separators=(",", ":")).encode("utf-8")
    api.downloads["contract-drift"] = drifted_bytes
    drift_update = dict(update)
    drift_message = dict(cast(Mapping[str, object], drift_update["message"]))
    drift_message["document"] = {
        "file_id": "contract-drift",
        "file_name": "jobs-contract.json",
        "mime_type": "application/json",
        "file_size": len(drifted_bytes),
    }
    drift_update["message"] = drift_message
    await service.handle_update(drift_update)
    drift_output = api.messages[-1][1]
    assert "jobs contract 有漂移" in drift_output
    assert "drift=registry" in drift_output
    assert runner.calls == []

    malformed_update = dict(update)
    malformed_message = dict(cast(Mapping[str, object], malformed_update["message"]))
    malformed_message["caption"] = "/jobs validate-contract unexpected"
    malformed_message["document"] = {
        "file_id": "must-not-download",
        "file_name": "jobs-contract.json",
        "mime_type": "application/json",
        "file_size": 1,
    }
    malformed_update["message"] = malformed_message
    await service.handle_update(malformed_update)
    assert "用法" in api.messages[-1][1]
    assert "must-not-download" not in api.downloads
    await service.shutdown()


async def test_jobs_diff_document_is_owner_scoped_metadata_only_and_does_not_run_dsh(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=iter(("aaaa1111", "bbbb2222")).__next__,
        clock=lambda: 1_000.0,
    )
    job = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="private diff task must never be echoed",
            model="test-model",
        )
    )
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(config, api=api, runner=runner, jobs=board)
    snapshot, _card, _health, _integrity = service._job_inspect_snapshot(
        7,
        42,
        job.id,
        now=1_000.0,
    )
    encoded = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    api.downloads["inspect-file"] = encoded
    update = {
        "update_id": 12,
        "message": {
            "message_id": 13,
            "chat": {"id": 42},
            "from": {"id": 7},
            "caption": f"/jobs diff {job.id}",
            "document": {
                "file_id": "inspect-file",
                "file_name": "inspect.json",
                "mime_type": "application/json",
                "file_size": len(encoded),
            },
        },
    }

    await service.handle_update(update)
    first = "\n".join(text for _, text in api.messages)
    assert "metadata diff" in first
    assert "changed=false" in first
    assert "沒有穩定 metadata 變化" in first
    assert "private diff task" not in first
    assert runner.calls == []

    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE jobs SET status = 'running', attempts = 2, lease_expires = ? WHERE id = ?",
            (2_000.0, job.id),
        )
    await service.handle_update(update)
    second = "\n".join(text for _, text in api.messages)
    assert "changed=true" in second
    assert "status" in second and "attempts" in second and "lease_state" in second
    assert runner.calls == []
    await service.shutdown()


async def test_jobs_diff_attachment_rejects_cross_owner_and_malformed_input(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=iter(("aaaa1111", "bbbb2222")).__next__,
    )
    job = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="private input",
            model="test-model",
        )
    )
    api = FakeTelegramApi()
    service = TelegramService(config, api=api, runner=FakeRunner(), jobs=board)

    def make_update(content: bytes, caption: str, *, user_id: int = 7) -> Mapping[str, object]:
        api.downloads["bad-file"] = content
        return {
            "update_id": 14,
            "message": {
                "message_id": 15,
                "chat": {"id": 42},
                "from": {"id": user_id},
                "caption": caption,
                "document": {
                    "file_id": "bad-file",
                    "file_name": "snapshot.json",
                    "mime_type": "application/json",
                    "file_size": len(content),
                },
            },
        }

    await service.handle_update(make_update(b"{not-json", f"/jobs diff {job.id}"))
    assert "未執行" in api.messages[-1][1]
    assert "not-json" not in api.messages[-1][1]
    await service.handle_update(
        make_update(b"{}", f"/jobs diff {job.id}", user_id=8)
    )
    # Unauthorized users are ignored before any file download or disclosure.
    assert len(api.messages) == 1
    await service.handle_update(make_update(b"{}", f"/jobs diff {job.id} extra"))
    assert "用法" in api.messages[-1][1]
    await service.shutdown()


async def test_jobs_validate_document_is_state_free_and_runner_free(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=iter(("aaaa1111", "bbbb2222")).__next__,
    )
    job = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="private validate task",
            model="test-model",
        )
    )
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(config, api=api, runner=runner, jobs=board)
    snapshot, _card, _health, _integrity = service._job_inspect_snapshot(
        7,
        42,
        job.id,
        now=1_000.0,
    )
    encoded = json.dumps(snapshot, separators=(",", ":")).encode("utf-8")
    api.downloads["valid-file"] = encoded
    update = {
        "update_id": 16,
        "message": {
            "message_id": 17,
            "chat": {"id": 42},
            "from": {"id": 7},
            "caption": f"/jobs validate {job.id}",
            "document": {
                "file_id": "valid-file",
                "file_name": "inspect.json",
                "mime_type": "application/json",
                "file_size": len(encoded),
            },
        },
    }
    before = board.path.stat().st_mtime_ns
    await service.handle_update(update)
    text = "\n".join(message for _, message in api.messages)
    assert "inspect 快照有效" in text
    assert "未讀取 SQLite" in text
    assert "private validate task" not in text
    assert runner.calls == []
    assert board.path.stat().st_mtime_ns == before

    bundle = snapshot_bundle_payload(snapshot)
    bundle_fingerprint = cast(str, bundle["fingerprint"])
    bundle_bytes = json.dumps(bundle, separators=(",", ":")).encode("utf-8")
    api.downloads["valid-bundle"] = bundle_bytes
    bundle_update = dict(update)
    bundle_message = dict(cast(Mapping[str, object], bundle_update["message"]))
    bundle_message["document"] = {
        "file_id": "valid-bundle",
        "file_name": "bundle.json",
        "mime_type": "application/json",
        "file_size": len(bundle_bytes),
    }
    bundle_update["message"] = bundle_message
    await service.handle_update(bundle_update)
    assert "inspect 快照有效" in api.messages[-1][1]
    assert "fingerprint=sha256:" in api.messages[-1][1]

    api.downloads["verify-bundle"] = bundle_bytes
    verify_update = dict(bundle_update)
    verify_message = dict(cast(Mapping[str, object], verify_update["message"]))
    verify_message["caption"] = f"/jobs verify {job.id} {bundle_fingerprint}"
    verify_message["document"] = {
        "file_id": "verify-bundle",
        "file_name": "bundle.json",
        "mime_type": "application/json",
        "file_size": len(bundle_bytes),
    }
    verify_update["message"] = verify_message
    await service.handle_update(verify_update)
    assert "jobs bundle 已驗證" in api.messages[-1][1]
    assert bundle_fingerprint in api.messages[-1][1]
    assert runner.calls == []

    verify_message["caption"] = f"/jobs verify {job.id} {'sha256:' + '0' * 64}"
    await service.handle_update(verify_update)
    assert "驗證失敗" in api.messages[-1][1]

    verify_message["caption"] = f"/jobs verify {job.id} {bundle_fingerprint} --record"
    await service.handle_update(verify_update)
    recorded_text = api.messages[-1][1]
    assert "outcome=accepted" in recorded_text
    assert "已記錄 event=" in recorded_text
    await service.handle_update(verify_update)
    assert api.messages[-1][1].split("已記錄 event=")[1].split(";")[0] == recorded_text.split(
        "已記錄 event="
    )[1].split(";")[0]

    verify_message["caption"] = f"/jobs verify {job.id} {'sha256:' + '0' * 64} --record"
    await service.handle_update(verify_update)
    assert "outcome=rejected" in api.messages[-1][1]
    assert "已記錄 event=" in api.messages[-1][1]
    verification_events = [
        event for event in board.history(7, 42, job.id)
        if event.action.startswith("bundle_verify:")
    ]
    assert len(verification_events) == 2

    events_bytes = board.export_job_events(7, 42, job.id).encode("utf-8")
    api.downloads["valid-events"] = events_bytes
    events_message = dict(verify_message)
    events_message["caption"] = (
        f"/jobs validate-events {job.id} --expected-integrity verified"
    )
    events_message["document"] = {
        "file_id": "valid-events",
        "file_name": "events.json",
        "mime_type": "application/json",
        "file_size": len(events_bytes),
    }
    events_update = dict(verify_update)
    events_update["update_id"] = 18
    events_update["message"] = events_message
    before_events = board.path.stat().st_mtime_ns
    await service.handle_update(events_update)
    assert "events audit 有效" in api.messages[-1][1]
    assert "integrity=verified" in api.messages[-1][1]
    assert "未讀取 SQLite" in api.messages[-1][1]
    assert runner.calls == []
    assert board.path.stat().st_mtime_ns == before_events

    tampered_events = json.loads(events_bytes)
    tampered_events["events"][0]["action"] = "other"
    api.downloads["tampered-events"] = json.dumps(tampered_events).encode("utf-8")
    events_message["document"] = {
        "file_id": "tampered-events",
        "file_name": "events.json",
        "mime_type": "application/json",
        "file_size": len(api.downloads["tampered-events"]),
    }
    tampered_update = dict(events_update)
    tampered_update["update_id"] = 19
    await service.handle_update(tampered_update)
    assert "events audit 驗證失敗" in api.messages[-1][1]
    assert "private validate task" not in api.messages[-1][1]

    malformed_events_update = dict(events_update)
    malformed_events_message = dict(
        cast(Mapping[str, object], malformed_events_update["message"])
    )
    malformed_events_message["caption"] = "/jobs validate-events --unknown"
    malformed_events_message["document"] = {
        "file_id": "must-not-download-events",
        "file_name": "events.json",
        "mime_type": "application/json",
        "file_size": 1,
    }
    malformed_events_update["message"] = malformed_events_message
    await service.handle_update(malformed_events_update)
    assert "用法" in api.messages[-1][1]
    assert "must-not-download-events" not in api.downloads
    await service.shutdown()


async def test_jobs_snapshot_document_age_bound_is_explicit_and_bounded(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=iter(("aaaa1111", "bbbb2222")).__next__,
    )
    job = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="private age task",
            model="test-model",
        )
    )
    api = FakeTelegramApi()
    service = TelegramService(config, api=api, runner=FakeRunner(), jobs=board)
    snapshot, _card, _health, _integrity = service._job_inspect_snapshot(
        7,
        42,
        job.id,
        now=time.time(),
    )
    snapshot["observed_at"] = time.time() - 120.0
    encoded = json.dumps(snapshot, separators=(",", ":")).encode("utf-8")
    api.downloads["old-file"] = encoded
    update = {
        "update_id": 18,
        "message": {
            "message_id": 19,
            "chat": {"id": 42},
            "from": {"id": 7},
            "caption": f"/jobs validate {job.id} --max-age-seconds 10",
            "document": {
                "file_id": "old-file",
                "file_name": "inspect.json",
                "mime_type": "application/json",
                "file_size": len(encoded),
            },
        },
    }
    await service.handle_update(update)
    assert "驗證失敗" in api.messages[-1][1]
    assert "private age task" not in api.messages[-1][1]
    await service.shutdown()


async def test_jobs_interaction_commands_are_explicit_and_fail_closed(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=iter(("aaaa1111", "bbbb2222", "cccc3333")).__next__,
        clock=lambda: 1_000.0,
        max_parallel_jobs=1,
    )
    job = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="long background task",
            model="test-model",
        )
    )
    lease = board.tick("worker").leases[0]
    assert lease.job.id == job.id
    api = FakeTelegramApi()
    service = TelegramService(config, api=api, runner=FakeRunner(), jobs=board)

    await service.handle_update(_update(f"/jobs steer {job.id} narrow the scope"))
    await service.handle_update(_update(f"/jobs requests {job.id}"))
    await service.handle_update(_update("/jobs ack cccc3333"))
    await service.handle_update(_update("/jobs requests"))
    await service.handle_update(_update("/jobs audit"))
    await service.shutdown()

    text = "\n".join(message for _, message in api.messages)
    assert "steer 請求 cccc3333 已記錄" in text
    assert "narrow the scope" in text
    assert "已確認收到" in text
    assert "未套用" in text
    assert board.get(7, 42, job.id).status == "running"
    assert board.interactions(7, 42, job.id)[0].status == "acknowledged"
    assert api.documents[0][1] == "xdsh-job-interactions.json"
    audit = api.documents[0][2].decode("utf-8")
    assert "long background task" not in audit
    assert "narrow the scope" in audit


async def test_jobs_event_history_is_redacted_and_owner_scoped(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=iter(("aaaa1111", "bbbb2222", "cccc3333")).__next__,
        clock=lambda: 1_000.0,
    )
    job = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="private event task",
            model="test-model",
        )
    )
    fingerprint = "sha256:" + "a" * 64
    board.record_verification(
        7,
        42,
        job.id,
        expected_fingerprint=fingerprint,
        actual_fingerprint=fingerprint,
        outcome="accepted",
    )
    api = FakeTelegramApi()
    service = TelegramService(config, api=api, runner=FakeRunner(), jobs=board)

    await service.handle_update(_update(f"/jobs history {job.id}"))
    await service.handle_update(_update("/jobs events"))
    await service.shutdown()

    output = "\n".join(message for _, message in api.messages)
    assert "bundle_verify:accepted" in output
    assert "integrity=verified" in output
    assert "a" * 64 not in output
    assert "private event task" not in output
    assert "worker:" not in output

    other_api = FakeTelegramApi()
    other_service = TelegramService(
        replace(config, allowed_user_ids=frozenset({8})),
        api=other_api,
        runner=FakeRunner(),
        jobs=board,
    )
    await other_service.handle_update(_update(f"/jobs events {job.id}", user_id=8))
    await other_service.shutdown()
    assert job.id not in "\n".join(message for _, message in other_api.messages)


async def test_background_job_stops_when_durable_lease_heartbeat_fails(
    tmp_path: Path,
) -> None:
    class FailingHeartbeatBoard(DurableJobBoard):
        def __init__(self, state_root: Path) -> None:
            super().__init__(
                state_root,
                id_factory=iter(("aaaa1111", "bbbb2222")).__next__,
            )
            self.heartbeat_attempted = asyncio.Event()

        def heartbeat(
            self,
            lease: JobLease,
            *,
            partial_text: str,
            lease_seconds: float = 90.0,
        ) -> DurableJob:
            del lease, partial_text, lease_seconds
            self.heartbeat_attempted.set()
            raise DurableJobError("lease storage unavailable")

    class SilentRunner(FakeRunner):
        def __init__(self) -> None:
            super().__init__()
            self.started = asyncio.Event()
            self.cancel_observed = asyncio.Event()

        def run(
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
            del fallback, system_prompt, resume_context
            self.calls.append((task, session_id, cwd))
            self.models.append(model)
            self.reasoning_efforts.append(reasoning_effort)

            async def events() -> AsyncIterator[RunnerEventT]:
                self.started.set()
                await asyncio.Event().wait()
                yield FinishEvent(session_id=session_id, reason="unreachable")

            return events()

        async def cancel(self, session_id: str) -> bool:
            result = await super().cancel(session_id)
            self.cancel_observed.set()
            return result

    async def immediate_sleep(_seconds: float) -> None:
        await asyncio.sleep(0)

    config = _config(tmp_path)
    board = FailingHeartbeatBoard(config.state_root / "telegram")
    runner = SilentRunner()
    service = TelegramService(
        config,
        api=FakeTelegramApi(),
        runner=runner,
        jobs=board,
        sleep=immediate_sleep,
    )

    await service.handle_update(_update("/background quiet durable work"))
    await asyncio.wait_for(board.heartbeat_attempted.wait(), timeout=1.0)
    await asyncio.wait_for(runner.cancel_observed.wait(), timeout=1.0)
    # Losing the lease may cancel admission before the delegate starts. Do not
    # require cancelled work to have begun; require bounded, durable cleanup.
    await asyncio.wait_for(service.wait_idle(), timeout=1.0)
    await service.shutdown()

    assert board.get(7, 42, "aaaa1111").status == "cancelled"
    assert runner.cancelled == ["telegram-job-42-aaaa1111"]


async def test_dispatch_delivers_dependency_manual_review_transition(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    ids = iter(("aaaa1111", "bbbb2222", "cccc3333", "dddd4444"))
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=lambda: next(ids),
    )
    prerequisite = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="collect evidence",
            model="test-model",
        )
    )
    dependent = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="write report",
            model="test-model",
            dependencies=(prerequisite.id,),
        )
    )
    lease = board.tick("old-worker").leases[0]
    board.finish(lease, outcome="failed", error_text="source unavailable")
    api = FakeTelegramApi()
    service = TelegramService(
        config,
        api=api,
        runner=FakeRunner(),
        jobs=board,
    )

    await service._dispatch_jobs()
    await service.shutdown()

    assert board.get(7, 42, dependent.id).status == "manual_review"
    assert any(f"背景工作 {dependent.id} · manual_review" in text for _, text in api.messages)


async def test_restart_marks_background_job_unknown_without_rerun(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    ids = iter(("aaaa1111", "bbbb2222"))
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=lambda: next(ids),
    )
    board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="possibly wrote a file",
            model="test-model",
        )
    )
    lease = board.tick("old-worker").leases[0]
    board.heartbeat(lease, partial_text="saved partial evidence")
    api = FakeTelegramApi()
    runner = FakeRunner()
    recovered = TelegramService(config, api=api, runner=runner, jobs=board)

    await recovered._recover_durable_state()
    await recovered.shutdown()

    job = board.get(7, 42, "aaaa1111")
    assert job.status == "unknown"
    assert job.partial_text == "saved partial evidence"
    assert runner.calls == []
    assert any("副作用狀態未知, 不會自動重跑" in text for _, text in api.messages)


async def test_restart_delivers_completed_background_result_without_rerun(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    ids = iter(("aaaa1111", "bbbb2222"))
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=lambda: next(ids),
    )
    board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="completed before notification enqueue",
            model="test-model",
        )
    )
    lease = board.tick("old-worker").leases[0]
    board.finish(lease, outcome="completed", result_text="durable background result")
    api = FakeTelegramApi()
    runner = FakeRunner()
    recovered = TelegramService(config, api=api, runner=runner, jobs=board)

    await recovered._recover_durable_state()
    await recovered.shutdown()

    assert runner.calls == []
    assert board.pending_results(frozenset({7})) == ()
    assert any("背景工作 aaaa1111 · completed" in text for _, text in api.messages)
    assert api.rich_messages == [(42, "durable background result")]


async def test_cron_one_shot_is_owner_scoped_and_runs_through_background_ledger(
    tmp_path: Path,
) -> None:
    now = [1_000.0]
    config = replace(_config(tmp_path), scheduler_timezone="UTC")
    ids = iter(("aaaa1111", "bbbb2222", "cccc3333"))
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=lambda: next(ids),
        clock=lambda: now[0],
    )
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(config, api=api, runner=runner, jobs=board)

    await service.handle_update(_update("/cron at 1970-01-01T00:20 scheduled status"))
    await service.handle_update(_update("/cron"))

    assert any("排程 aaaa1111 已建立" in text for _, text in api.messages)
    assert any("aaaa1111" in text and "enabled" in text for _, text in api.messages)

    now[0] = 1_200.0
    await service._dispatch_jobs()
    await service.wait_idle()
    await service.shutdown()

    snapshot = board.snapshot(7, 42)
    assert snapshot.schedules[0].enabled is False
    assert [(job.kind, job.status) for job in snapshot.jobs] == [("scheduled", "completed")]
    assert runner.calls[0][1] == "telegram-job-42-bbbb2222"
    assert any("背景工作 bbbb2222 · completed" in text for _, text in api.messages)


async def test_scheduler_runs_due_job_while_telegram_polling_is_unavailable(
    tmp_path: Path,
) -> None:
    class FailingPollApi(FakeTelegramApi):
        def __init__(self) -> None:
            super().__init__()
            self.poll_started = asyncio.Event()

        async def get_updates(
            self,
            *,
            offset: int | None,
            timeout_seconds: int,
        ) -> tuple[Mapping[str, object], ...]:
            del offset, timeout_seconds
            self.poll_started.set()
            raise TelegramApiError("poll unavailable")

    class SignallingRunner(FakeRunner):
        def __init__(self) -> None:
            super().__init__()
            self.started = asyncio.Event()

        def run(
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
            events = super().run(
                task,
                session_id=session_id,
                cwd=cwd,
                model=model,
                reasoning_effort=reasoning_effort,
                fallback=fallback,
                system_prompt=system_prompt,
                resume_context=resume_context,
            )
            self.started.set()
            return events

    now = [1_000.0]
    config = replace(
        _config(tmp_path),
        scheduler_timezone="UTC",
        job_poll_seconds=0.05,
    )
    ids = iter(("aaaa1111", "bbbb2222", "cccc3333"))
    board = DurableJobBoard(
        config.state_root / "telegram",
        id_factory=lambda: next(ids),
        clock=lambda: now[0],
    )
    board.schedule(
        ScheduleRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="run during Telegram outage",
            model="test-model",
            kind="at",
            expression="1970-01-01T00:20",
            timezone="UTC",
        )
    )
    api = FailingPollApi()
    runner = SignallingRunner()
    service = TelegramService(config, api=api, runner=runner, jobs=board)

    serving = asyncio.create_task(service.serve_forever())
    await asyncio.wait_for(api.poll_started.wait(), timeout=1.0)
    first_heartbeat = service._state.heartbeat_path.read_text(encoding="ascii")
    now[0] = 1_200.0
    await asyncio.wait_for(runner.started.wait(), timeout=0.5)
    second_heartbeat = service._state.heartbeat_path.read_text(encoding="ascii")
    service.request_stop()
    await serving
    await service.wait_idle()
    await service.shutdown()

    assert runner.calls[0][1] == "telegram-job-42-bbbb2222"
    assert second_heartbeat != first_heartbeat


async def test_startup_delivers_never_attempted_outbox_without_rerunning_task(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    turn = ledger.begin_direct(
        chat_id=42,
        session_key="main",
        session_id="telegram-chat-42",
        prompt="finished before process death",
    )
    ledger.finish(
        turn.id,
        outcome="completed",
        partial_text="durable final",
        messages=(DeliveryMessage("markdown", "durable final"),),
    )
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        delivery=ledger,
    )

    await service._recover_durable_state()
    await service.shutdown()

    assert api.rich_messages == [(42, "durable final")]
    assert runner.calls == []
    assert ledger.pending_outbox(42) == ()
    assert ledger.unknown_outbox(42) == ()


def test_owner_workspace_scope_is_explicit_and_private(tmp_path: Path) -> None:
    from dataclasses import replace

    config = replace(_config(tmp_path), workspace_scope="owner", allowed_user_ids=frozenset({42}))
    service = TelegramService(config, api=FakeTelegramApi(), runner=FakeRunner())
    assert service._workspace_for(42, service._sessions.current(42)) == (
        config.workspace_root.resolve()
    )
    assert service._workspace_for(-123, service._sessions.current(-123)) != (
        config.workspace_root.resolve()
    )
    with pytest.raises(TelegramConfigurationError):
        replace(config, allowed_user_ids=frozenset({42, 43}))
    with pytest.raises(TelegramConfigurationError):
        replace(config, state_root=config.workspace_root / "state")
    with pytest.raises(TelegramConfigurationError):
        replace(config, workspace_root=Path("/"))


async def test_proven_unsent_reply_stays_pending_and_recovers_after_cooldown(
    tmp_path: Path,
) -> None:
    from xdsh.telegram.api import TelegramNotSent

    class TemporarilyOfflineApi(FakeTelegramApi):
        fail = True

        async def send_markdown(self, chat_id: int, text: str) -> None:
            if self.fail:
                raise TelegramNotSent("synthetic pre-connect failure")
            await super().send_markdown(chat_id, text)

    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    api = TemporarilyOfflineApi()
    service = TelegramService(config, api=api, runner=FakeRunner(), delivery=ledger)
    await service.handle_update(_update("one task"))
    await service.wait_idle()
    assert ledger.unknown_outbox(42) == ()
    assert ledger.pending_outbox(42)
    api.fail = False
    await service._deliver_pending(42)
    assert api.rich_messages == []  # cooldown prevents the polling loop from flooding
    service._delivery_retry_at[42] = 0
    await service._deliver_pending(42)
    assert len(api.rich_messages) == 1
    assert ledger.pending_outbox(42) == ()
    await service.shutdown()


@pytest.mark.parametrize('settles', [True, False])
async def test_cancelled_task_does_not_lose_inflight_delivery_ack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settles: bool,
) -> None:
    monkeypatch.setattr('xdsh.telegram.service._DELIVERY_ACK_GRACE_SECONDS', 0.03)
    started, release = asyncio.Event(), asyncio.Event()

    class SlowAckApi(FakeTelegramApi):
        async def send_message(self, chat_id: int, text: str, **kwargs: object) -> int:
            started.set()
            await release.wait()
            self.messages.append((chat_id, text))
            return 123

    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / 'telegram')
    turn = ledger.begin_direct(chat_id=42, session_key='main', session_id='test', prompt='test')
    ledger.finish(turn.id, outcome='completed', partial_text='answer',
                  messages=(DeliveryMessage('text', 'answer'),))
    api = SlowAckApi()
    service = TelegramService(config, api=api, runner=FakeRunner(), delivery=ledger)
    delivery = asyncio.create_task(service._deliver_pending(42))
    await asyncio.wait_for(started.wait(), 1)
    delivery.cancel()
    await asyncio.sleep(0)
    if settles:
        release.set()
    with pytest.raises(asyncio.CancelledError):
        await delivery
    recovered = ledger.reconcile()
    assert recovered.unknown_deliveries == ()
    if settles:
        assert api.messages == [(42, 'answer')]
        assert ledger.pending_outbox(42) == ()
    else:
        assert api.messages == []
        assert len(ledger.unknown_outbox(42)) == 1
        assert len(ledger.pending_outbox(42)) == 1  # one notice, no blind answer retry


async def test_ambiguous_send_is_not_replayed_and_requires_manual_resend(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    first_api = FailFirstMarkdownApi()
    first_runner = FakeRunner()
    first = TelegramService(
        config,
        api=first_api,
        runner=first_runner,
        delivery=ledger,
    )

    await first.handle_update(_update("one task"))
    await first.wait_idle()
    unknown = ledger.unknown_outbox(42)
    await first.shutdown()

    assert len(unknown) == 1
    assert first_api.rich_messages == []

    recovery_api = FakeTelegramApi()
    recovery_runner = FakeRunner()
    recovered = TelegramService(
        config,
        api=recovery_api,
        runner=recovery_runner,
        delivery=ledger,
    )
    await recovered._recover_durable_state()

    assert recovery_api.rich_messages == []
    assert recovery_runner.calls == []
    assert any(
        unknown[0].id in text and "不會自動重送" in text for _, text in recovery_api.messages
    )

    await recovered.handle_update(_update(f"/queue resend {unknown[0].id}"))
    await recovered.shutdown()

    assert len(recovery_api.rich_messages) == 1
    assert ledger.unknown_outbox(42) == ()


async def test_completed_answer_precedes_optional_no_thinking_notice(
    tmp_path: Path,
) -> None:
    class FailNoThinkingNoticeApi(FakeTelegramApi):
        async def send_message(
            self,
            chat_id: int,
            text: str,
            *,
            reply_markup: InlineKeyboardMarkup | None = None,
        ) -> int:
            if text.startswith("🧠 本次未收到"):
                raise TelegramApiError("ambiguous optional notice")
            return await super().send_message(chat_id, text, reply_markup=reply_markup)

    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    api = FailNoThinkingNoticeApi()
    service = TelegramService(config, api=api, runner=FakeRunner(), delivery=ledger)
    service._sessions.set_show_thinking(42, True)

    await service.handle_update(_update("one task"))
    await service.wait_idle()
    await service.shutdown()

    assert api.rich_messages == [(42, "answer:one task")]
    assert len(ledger.unknown_outbox(42)) == 1


async def test_successful_poll_flushes_recovery_notice_after_ambiguous_answer(
    tmp_path: Path,
) -> None:
    class RecoveringPollApi(FailFirstMarkdownApi):
        def __init__(self) -> None:
            super().__init__()
            self.update_sent = False
            self.recovery_notice_sent = asyncio.Event()

        async def get_updates(
            self,
            *,
            offset: int | None,
            timeout_seconds: int,
        ) -> tuple[Mapping[str, object], ...]:
            del offset, timeout_seconds
            await asyncio.sleep(0.01)
            if self.update_sent:
                return ()
            self.update_sent = True
            return (_update("one task"),)

        async def send_message(
            self,
            chat_id: int,
            text: str,
            *,
            reply_markup: InlineKeyboardMarkup | None = None,
        ) -> int:
            if text.startswith("⚠️ 回覆") and '/queue resend' in text:
                self.recovery_notice_sent.set()
            return await super().send_message(chat_id, text, reply_markup=reply_markup)

    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    api = RecoveringPollApi()
    service = TelegramService(config, api=api, runner=FakeRunner(), delivery=ledger)
    serving = asyncio.create_task(service.serve_forever())
    try:
        await asyncio.wait_for(api.recovery_notice_sent.wait(), timeout=1.0)
    finally:
        service.request_stop()
        await serving
        await service.wait_idle()
        await service.shutdown()

    assert api.rich_messages == []
    assert len(ledger.unknown_outbox(42)) == 1
    assert ledger.pending_outbox(42) == ()


async def test_startup_marks_running_turn_unknown_and_preserves_partial_only(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    turn = ledger.begin_direct(
        chat_id=42,
        session_key="main",
        session_id="telegram-chat-42",
        prompt="task with possible side effect",
    )
    ledger.checkpoint(turn.id, "verified partial result")
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        delivery=ledger,
    )

    await service._recover_durable_state()
    await service.shutdown()

    assert runner.calls == []
    assert [item.id for item in ledger.unknown_turns(42)] == [turn.id]
    assert any(turn.id in text and "不會自動重跑" in text for _, text in api.messages)
    assert api.rich_messages == [(42, "### 中斷前保留的部分答案\n\nverified partial result")]


async def test_startup_executes_explicitly_queued_task_once(tmp_path: Path) -> None:
    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    ledger.enqueue(chat_id=42, session_key="main", prompt="queued after restart")
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        delivery=ledger,
    )

    await service._recover_durable_state()
    await service.wait_idle()
    await service.shutdown()

    assert [call[0] for call in runner.calls] == ["queued after restart"]
    assert ledger.queued(42) == ()


async def test_shutdown_keeps_first_short_partial_for_crash_reconciliation(
    tmp_path: Path,
) -> None:
    class CrashRunner(FakeRunner):
        def __init__(self) -> None:
            super().__init__()
            self.started = asyncio.Event()
            self.never = asyncio.Event()

        def run(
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
            del model, fallback, system_prompt, resume_context
            self.calls.append((task, session_id, cwd))
            self.reasoning_efforts.append(reasoning_effort)

            async def events() -> AsyncIterator[RunnerEventT]:
                yield TextEvent(session_id=session_id, text="short durable partial")
                yield ToolStartEvent(
                    session_id=session_id,
                    call_id="blocking-call",
                    name="bash",
                )
                self.started.set()
                await self.never.wait()

            return events()

        async def cancel(self, session_id: str) -> bool:
            self.cancelled.append(session_id)
            return True

    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    runner = CrashRunner()
    service = TelegramService(
        config,
        api=FakeTelegramApi(),
        runner=runner,
        delivery=ledger,
    )

    await service.handle_update(_update("crash-prone task"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    await service.shutdown()
    recovered = ledger.reconcile()

    assert len(recovered.unknown_turns) == 1
    assert "short durable partial" in recovered.unknown_turns[0].partial_text


async def test_queue_drop_never_executes_removed_busy_input(tmp_path: Path) -> None:
    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    runner = BlockingRunner()
    service = TelegramService(
        config,
        api=FakeTelegramApi(),
        runner=runner,
        delivery=ledger,
    )

    await service.handle_update(_update("active task"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    await service.handle_update(_update("remove me"))
    queue_id = ledger.queued(42)[0].id
    await service.handle_update(_update(f"/queue drop {queue_id}"))
    runner.release.set()
    await service.wait_idle()
    await service.shutdown()

    assert [call[0] for call in runner.calls] == ["active task"]
    assert ledger.queued(42) == ()


async def test_queue_replace_cancels_active_then_executes_promoted_input(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    ledger = DurableDeliveryLedger(config.state_root / "telegram")
    runner = BlockingRunner()
    api = FakeTelegramApi()
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        delivery=ledger,
    )

    await service.handle_update(_update("active task"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    await service.handle_update(_update("replace with me"))
    queue_id = ledger.queued(42)[0].id
    await service.handle_update(_update(f"/queue replace {queue_id}"))
    await service.wait_idle()
    await service.shutdown()

    assert [call[0] for call in runner.calls] == ["active task", "replace with me"]
    assert runner.cancelled == ["telegram-chat-42"]
    assert any("已升為下一個" in text for _, text in api.messages)


@pytest.mark.parametrize("locale", _LOCALES)
async def test_queue_choice_card_translates_actions_not_callbacks(
    tmp_path: Path, locale: str,
) -> None:
    from xdsh.core.delivery import QueuedTask
    from xdsh.core.queue_i18n import queue_text
    from xdsh.core.queue_policy import analyze_busy_prompt

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    service._state.save_language(42, locale)
    item = QueuedTask("test-id", 42, "main", "private task text", 0.0, 0)
    await service._send_queued_task(42, item, analysis=analyze_busy_prompt("task A", "补充说明"))
    text, markup = api.keyboards[-1][1:]
    assert queue_text(locale, "notice") not in text
    assert queue_text(locale, "reason.supplement") in text
    assert "private task text" not in text
    buttons = {button.callback_data: button.text for row in markup.rows for button in row}
    assert len(buttons) == 5
    for action, callback in (
        ("interrupt", "interrupt"), ("merge", "merge"), ("queue", "keep"),
        ("replace", "replace"), ("drop", "drop"),
    ):
        assert queue_text(locale, action) in buttons[f"queue.{callback}.test-id"]
    await service.shutdown()


async def test_busy_queue_card_exposes_analysis_and_five_explicit_choices(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = BlockingRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("整理部署日志并给出根因"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    await service.handle_update(_update("补充: 把刚才的根因整理成修复清单"))

    queued_text, markup = api.keyboards[-1][1], api.keyboards[-1][2]
    queued_item = service._delivery.queued(42)[0]
    labels = [button.text for row in markup.rows for button in row]
    callbacks = [button.callback_data for row in markup.rows for button in row]
    assert queued_text.startswith("📥 已排隊 ")
    assert "關係判斷" in queued_text
    assert "合併" in queued_text
    assert queued_item.parent_turn_id is not None
    assert len(labels) == 5
    assert any("插隊" in label for label in labels)
    assert any("正常排隊" in label for label in labels)
    assert any(callback.startswith("queue.interrupt.") for callback in callbacks)
    assert any(callback.startswith("queue.merge.") for callback in callbacks)
    assert any(callback.startswith("queue.keep.") for callback in callbacks)

    runner.release.set()
    await service.wait_idle()
    await service.shutdown()


@pytest.mark.parametrize("locale", _LOCALES)
async def test_busy_queue_merge_changes_running_task_without_waiting(
    tmp_path: Path, locale: str,
) -> None:
    from xdsh.core.queue_i18n import queue_text

    api = FakeTelegramApi()
    runner = BlockingRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    service._state.save_language(42, locale)
    await service.handle_update(_update("active task"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    await service.handle_update(_update("补充当前任务的检查项"))
    queue_id = service._delivery.queued(42)[0].id
    await service.handle_update(_callback(f"queue.merge.{queue_id}"))

    try:
        async def resumed() -> None:
            while len(runner.calls) < 2:  # noqa: ASYNC110 - bounded runner-call observation
                await asyncio.sleep(0.001)

        await asyncio.wait_for(resumed(), timeout=0.5)
        assert runner.cancelled == ["telegram-chat-42"]
        assert "active task" in runner.calls[1][0]
        assert "补充当前任务的检查项" in runner.calls[1][0]
        assert runner.calls[0][1] == runner.calls[1][1]
        assert sum(queue_text(locale, "handoff.merge", id=queue_id) in text
                   for _, text in api.messages) == 1
        assert not any(text.startswith("任務已取消") for _, text in api.messages)
    finally:
        runner.release.set()
        await service.wait_idle()
        await service.shutdown()


async def test_handoff_does_not_cancel_terminal_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    recording = asyncio.Event()

    class AcknowledgedRunner(FakeRunner):
        released: asyncio.Event

        def __init__(self) -> None:
            super().__init__()
            self.released = asyncio.Event()
            self.started = asyncio.Event()

        async def run(
            self, task: str, *, session_id: str, cwd: Path, **kwargs: Any,
        ) -> AsyncIterator[RunnerEventT]:
            if not self.calls:
                self.calls.append((task, session_id, cwd))
                self.started.set()
                yield ToolStartEvent(session_id=session_id, call_id="a", name="bash")
                await self.released.wait()
                yield FinishEvent(session_id=session_id, reason="aborted", cancelled=True)
            else:
                async for event in super().run(task, session_id=session_id, cwd=cwd, **kwargs):
                    yield event

        async def cancel(self, session_id: str) -> bool:
            self.cancelled.append(session_id)
            self.released.set()
            await recording.wait()
            return True

    runner = AcknowledgedRunner()
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=runner)

    async def delayed_record(*args: object, **kwargs: object) -> None:
        recording.set()
        await asyncio.sleep(0.02)

    monkeypatch.setattr(service, "_record_product_turn", delayed_record)
    try:
        await service.handle_update(_update("A: current goal"))
        await asyncio.wait_for(runner.started.wait(), timeout=1)
        await service.handle_update(_update("B: supplement"))
        queued = service._delivery.queued(42)[0]
        await service.handle_update(_callback(f"queue.merge.{queued.id}"))
        await asyncio.wait_for(service.wait_idle(), timeout=2)
        assert len(runner.calls) == 2
        assert not service._delivery.held_handoffs(42)
    finally:
        await service.shutdown()


@pytest.mark.parametrize("action", ["interrupt", "merge", "replace"])
async def test_stale_interrupt_card_cannot_cancel_later_task(tmp_path: Path, action: str) -> None:
    runner = BlockingRunner()
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=runner)
    try:
        await service.handle_update(_update("A: first task"))
        await asyncio.wait_for(runner.started.wait(), timeout=1)
        await service.handle_update(_update("B: queued during A"))
        queue_id = service._delivery.queued(42)[0].id
        service._queue_paused.add(42)
        runner.release.set()
        await service.wait_idle()
        runner.started.clear()
        runner.release.clear()
        await service.handle_update(_update("C: unrelated task"))
        await asyncio.wait_for(runner.started.wait(), timeout=1)
        await service.handle_update(_callback(f"queue.{action}.{queue_id}"))
        assert runner.cancelled == []
    finally:
        service._queue_paused.discard(42)
        runner.release.set()
        await service.wait_idle()
        await service.shutdown()


@pytest.mark.parametrize("locale", _LOCALES)
async def test_interrupt_cancellation_has_a_deadline(tmp_path: Path, locale: str) -> None:
    from xdsh.core.queue_i18n import queue_text

    class HangingCancelRunner(BlockingRunner):
        async def cancel(self, session_id: str) -> bool:
            self.cancelled.append(session_id)
            await asyncio.Event().wait()
            return False

    runner = HangingCancelRunner()
    config = replace(
        _config(tmp_path), run_guard_policy=RunGuardPolicy(cancel_timeout_seconds=0.02),
    )
    api = FakeTelegramApi()
    service = TelegramService(config, api=api, runner=runner)
    service._state.save_language(42, locale)
    try:
        await service.handle_update(_update("A: task"))
        await asyncio.wait_for(runner.started.wait(), timeout=1)
        await service.handle_update(_update("B: urgent task"))
        queue_id = service._delivery.queued(42)[0].id
        await asyncio.wait_for(
            service.handle_update(_callback(f"queue.interrupt.{queue_id}")), timeout=0.2,
        )
        assert len(runner.calls) == 1
        assert service._delivery.held_handoffs(42)[0].state == "unknown"
        assert any(queue_text(locale, "handoff.uncertain", code="CANCEL_TIMEOUT") in text
                   for _, text in api.messages)
        runner.release.set()
        await service.wait_idle()
        await service.handle_update(_update("C: must not overlap an uncertain stop"))
        assert len(runner.calls) == 1
    finally:
        runner.release.set()
        await service.wait_idle()
        await service.shutdown()


async def test_merge_can_be_reselected_after_a_confirmed_no_stop(tmp_path: Path) -> None:
    class RefuseOnceRunner(BlockingRunner):
        refused = False

        async def cancel(self, session_id: str) -> bool:
            if not self.refused:
                self.refused = True
                return False
            return await super().cancel(session_id)

    runner = RefuseOnceRunner()
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=runner)
    try:
        await service.handle_update(_update("A: task"))
        await asyncio.wait_for(runner.started.wait(), timeout=1)
        await service.handle_update(_update("B: supplement"))
        item = service._delivery.queued(42)[0]
        await service.handle_update(_callback(f"queue.merge.{item.id}"))
        assert not service._delivery.queue_choice_consumed(42, item.id)
        assert service._delivery.queued(42)[0].id == item.id
        await service.handle_update(_callback(f"queue.merge.{item.id}", callback_id="retry"))
        await service.wait_idle()
        assert len(runner.calls) == 2
        assert "A: task" in runner.calls[1][0] and "B: supplement" in runner.calls[1][0]
    finally:
        runner.release.set()
        await service.wait_idle()
        await service.shutdown()


async def test_queue_confirmation_is_not_repeated_after_service_restart(tmp_path: Path) -> None:
    runner = BlockingRunner()
    api = FakeTelegramApi()
    config = _config(tmp_path)
    service = TelegramService(config, api=api, runner=runner)
    await service.handle_update(_update("A"))
    await asyncio.wait_for(runner.started.wait(), timeout=1)
    await service.handle_update(_update("B"))
    item = service._delivery.queued(42)[0]
    await service.handle_update(_callback(f"queue.keep.{item.id}"))
    await service.shutdown()
    reloaded = TelegramService(config, api=api, runner=FakeRunner())
    await reloaded.handle_update(_callback(f"queue.keep.{item.id}", callback_id="after-restart"))
    await reloaded.shutdown()
    assert sum(text.startswith("📥 已保持正常排隊") for _, text in api.messages) == 1


async def test_repeated_merges_retain_original_and_both_amendments(tmp_path: Path) -> None:
    class StepRunner(FakeRunner):
        def __init__(self) -> None:
            super().__init__()
            self.starts: asyncio.Queue[int] = asyncio.Queue()
            self.release = asyncio.Event()

        def run(self, task: str, *, session_id: str, cwd: Path,
                model: str | None = None, reasoning_effort: ReasoningEffort = "off",
                fallback: str | None = None, system_prompt: str | None = None,
                resume_context: str | None = None) -> AsyncIterator[RunnerEventT]:
            self.calls.append((task, session_id, cwd))
            self.resume_contexts.append(resume_context)
            self.release = asyncio.Event()
            release = self.release
            async def events() -> AsyncIterator[RunnerEventT]:
                yield TextEvent(session_id=session_id, text="partial work retained")
                self.starts.put_nowait(len(self.calls))
                await release.wait()
                yield FinishEvent(session_id=session_id, reason="aborted", cancelled=True)
            return events()

        async def cancel(self, session_id: str) -> bool:
            self.cancelled.append(session_id)
            self.release.set()
            return True

    runner = StepRunner()
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=runner)
    try:
        await service.handle_update(_update("A: original goal"))
        await asyncio.wait_for(runner.starts.get(), timeout=1)
        for index, amendment in enumerate(("B: first amendment", "C: second amendment"), start=2):
            await service.handle_update(_update(amendment))
            item = service._delivery.queued(42)[0]
            await service.handle_update(_callback(f"queue.merge.{item.id}", callback_id=str(index)))
            assert await asyncio.wait_for(runner.starts.get(), timeout=1) == index
        assert all(part in runner.calls[-1][0] for part in (
            "A: original goal", "B: first amendment", "C: second amendment",
        ))
        assert "partial work retained" in (runner.resume_contexts[-1] or "")
    finally:
        runner.release.set()
        await service.wait_idle()
        await service.shutdown()


async def test_replayed_queue_choice_sends_one_confirmation(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = BlockingRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("active task"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    await service.handle_update(_update("queue this task"))
    queue_id = service._delivery.queued(42)[0].id
    callback_data = f"queue.keep.{queue_id}"
    await service.handle_update(_callback(callback_data, callback_id="keep-1"))
    await service.handle_update(_callback(callback_data, callback_id="keep-replay"))

    confirmations = [
        text for _, text in api.messages if text.startswith("📥 已保持正常排隊")
    ]
    assert len(confirmations) == 1
    assert api.answered_callbacks[-2:] == ["keep-1", "keep-replay"]

    runner.release.set()
    await service.wait_idle()
    await service.shutdown()


async def test_busy_queue_interrupt_runs_b_then_resumes_a_with_partial_checkpoint(
    tmp_path: Path,
) -> None:
    class InterruptRunner(FakeRunner):
        def __init__(self) -> None:
            super().__init__()
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        def run(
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
            del model, reasoning_effort, fallback, system_prompt
            self.calls.append((task, session_id, cwd))
            self.resume_contexts.append(resume_context)
            call_number = len(self.calls)

            async def events() -> AsyncIterator[RunnerEventT]:
                if call_number == 1:
                    yield TextEvent(session_id=session_id, text="A 的部分進度")
                    yield ToolStartEvent(
                        session_id=session_id,
                        call_id="a-block",
                        name="bash",
                    )
                    self.started.set()
                    await self.release.wait()
                yield TextEvent(session_id=session_id, text=f"完成第 {call_number} 项")
                yield FinishEvent(session_id=session_id, reason="completed")

            return events()

        async def cancel(self, session_id: str) -> bool:
            self.cancelled.append(session_id)
            self.release.set()
            return True

    api = FakeTelegramApi()
    runner = InterruptRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("A: 完成大型迁移"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    # Add the ordinary backlog only after A owns the chat, so the queue worker
    # cannot legitimately dispatch it before the active turn is registered.
    service._delivery.enqueue(
        chat_id=42,
        session_key="main",
        prompt="older ordinary backlog",
    )
    await service.handle_update(_update("紧急: 先检查服务健康"))
    queue_id = next(
        item.id
        for item in service._delivery.queued(42)
        if item.prompt == "紧急: 先检查服务健康"
    )
    await service.handle_update(_callback(f"queue.interrupt.{queue_id}"))
    await service.wait_idle()
    await service.shutdown()

    assert len(runner.calls) == 4
    assert runner.calls[0][0] == "A: 完成大型迁移"
    assert runner.calls[1][0] == "紧急: 先检查服务健康"
    assert runner.calls[2][0] == "A: 完成大型迁移"
    assert runner.calls[3][0] == "older ordinary backlog"
    assert runner.resume_contexts[2] is not None
    assert "interruption checkpoint" in runner.resume_contexts[2]
    assert "A 的部分進度" in runner.resume_contexts[2]
    assert runner.cancelled == ["telegram-chat-42"]
    assert service._delivery.queued(42) == ()
    assert any("自動續接 A" in text for _, text in api.messages)


@pytest.mark.parametrize("locale", _LOCALES)
async def test_busy_queue_interrupt_refuses_credential_task_replay(
    tmp_path: Path, locale: str,
) -> None:
    from xdsh.core.queue_i18n import queue_text, validate_queue_catalog

    validate_queue_catalog()
    api = FakeTelegramApi()
    runner = BlockingRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    service._state.save_language(42, locale)
    # The active turn is created through the same approved foreground path as
    # production; its raw prompt must never become a resumable queue item.
    await service.handle_update(_update("普通任务"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    active = service._active[42]
    active.original_text = "API_KEY=secret-value"
    await service.handle_update(_update("紧急: 先处理"))
    queue_id = service._delivery.queued(42)[0].id
    await service.handle_update(_callback(f"queue.interrupt.{queue_id}"))

    assert service._delivery.queued(42)[0].priority == 0
    assert any(queue_text(locale, "handoff.credentials") in text for _, text in api.messages)
    assert not runner.cancelled
    runner.release.set()
    await service.wait_idle()
    await service.shutdown()


async def test_cancel_preserves_partial_answer_and_finalizes_progress(tmp_path: Path) -> None:
    class PartialRunner(BlockingRunner):
        def run(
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
            del task, model, reasoning_effort, fallback, system_prompt, resume_context

            async def events() -> AsyncIterator[RunnerEventT]:
                yield TextEvent(session_id=session_id, text="已完成的部分成果")
                yield ToolStartEvent(
                    session_id=session_id,
                    call_id="blocking-call",
                    name="bash",
                )
                self.started.set()
                await self.release.wait()

            return events()

    api = FakeTelegramApi()
    runner = PartialRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("long task"))
    await asyncio.wait_for(runner.started.wait(), timeout=1.0)
    await service.handle_update(_update("/cancel"))
    await service.wait_idle()
    await service.shutdown()

    assert (42, "任務已取消; 以下保留中止前已生成內容。") in api.messages
    assert (42, "已完成的部分成果") in api.rich_messages
    assert api.messages[0][1].startswith("📌 進度摘要")
    with sqlite3.connect(service._delivery.path) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM turns WHERE status = 'running'"
        ).fetchone() == (0,)
        assert connection.execute(
            "SELECT COUNT(*) FROM turns WHERE status = 'cancelled'"
        ).fetchone() == (1,)


async def test_merged_commands_route_clear_model_doctor_and_compat_controls(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        models=FakeModelCatalog(
            ModelProvider(id="anthropic", models=("other-model", "test-model")),
        ),
    )

    await service.handle_update(_update("/clear"))
    await service.handle_update(_update("/model other-model"))
    await service.handle_update(_update("task after model switch"))
    await service.wait_idle()
    await service.handle_update(_update("/doctor"))
    await service.handle_update(_update("/help"))
    await service.handle_update(_update("/compact"))
    await service.handle_update(_update("/profile"))
    await service.handle_update(_update("/not_a_real_command"))
    await service.shutdown()

    texts = [text for _, text in api.messages]
    assert runner.reset_sessions == ["telegram-chat-42", "telegram-chat-42"]
    assert runner.models[-1] == "other-model"
    assert any("DSH=0.2.2-rc.5" in text for text in texts)
    assert any("jobs=empty; schedules=0" in text for text in texts)
    assert any("requests=0" in text for text in texts)
    assert any("request-audit=empty" in text for text in texts)
    assert any(
        "external=web:off,search:off,mcp:off,browser:off,media:ready,agent-mcp:off"
        in text for text in texts
    )
    assert any(
            "guard=120steps/160tools/3subagents/2000000tokens/600s-stall/"
            "unlimited-active-runtime" in text
        for text in texts
    )
    assert any(
        "rate-limit=2inflight/250ms/5retries/5-120s-backoff/cap120s/120s-queue" in text
        for text in texts
    )
    assert any("tool-concurrency=4safe" in text for text in texts)
    assert any("XDSH 相容壓縮完成" in text for text in texts)
    assert any("XDSH 工作 Profile" in text for text in texts)
    assert any("40/40 個命令可執行" in text for text in texts)
    assert any("未知命令 /not_a_real_command" in text for text in texts)
    assert not any("xclaude" in text.lower() for text in texts)
    assert [call[0] for call in runner.calls] == ["task after model switch"]


async def test_information_commands_render_scannable_multiline_cards(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=FakeRunner(),
        models=FakeModelCatalog(
            ModelProvider(id="anthropic", models=("test-model",)),
        ),
    )

    cases = (
        ("/doctor", "🩺 XDSH 診斷", ("🏷️ 版本", "🤖 執行", "🛡️ 防護", "📊 可靠性")),
        ("/status", "📍 XDSH 狀態", ("💬 會話", "🤖 模型", "🧩 背景工作")),
        ("/cost", "💰 本會話用量", ("🔄 回合", "⬇️ 輸入", "⬆️ 輸出", "🧠 推理")),
        ("/context", "🧭 上下文狀態", ("📏 使用量", "🗜️ 自動壓縮", "🎯 任務控制")),
        ("/help", "📚 XDSH 命令指南", ("🚀 任務", "💬 會話", "🧠 模型與上下文")),
        ("/session", "💬 會話選擇器", ("📌 目前會話", "📚 會話列表", "🛠️ 管理")),
        ("/profile", "👤 XDSH 工作 Profile", ("📌 目前 Profile", "📚 Profile 列表", "🛠️ 管理")),
        ("/jobs", "🧩 持久工作看板", ("📊 摘要", "📋 工作", "🛠️ 管理")),
        ("/cron", "⏱️ 排程", ("🕒 時區", "📋 排程列表", "🛠️ 管理")),
        (
            "/skills",
            "🧩 XDSH Skills",
            ("📦 XDSH 內置 Skills", "🗂️ 專案 Skills", "🛠️ 管理"),
        ),
        ("/media", "🗂️ 媒體安全管線", ("📏 資源上限", "📄 支援範圍", "🛡️ 安全檢查")),
        ("/permission", "🔐 XDSH 權限檢視", ("🐳 容器", "📁 DSH", "🌐 網路", "🚫 不允許")),
    )
    for command, title, labels in cases:
        before = len(api.messages)
        await service.handle_update(_update(command))
        responses = api.messages[before:]
        assert len(responses) == 1
        text = responses[0][1]
        assert text.startswith(title + "\n")
        assert len(text.splitlines()) >= len(labels) + 2
        assert max(len(line) for line in text.splitlines()) <= 120
        for label in labels:
            assert f"\n{label}" in text

    await service.shutdown()


async def test_doctor_exposes_cross_run_guard_and_route_health(tmp_path: Path) -> None:
    metrics = RunMetricsStore(tmp_path / "state" / "metrics.sqlite3")
    metrics.record(
        RunMetric(
            finished_at=1_000.0,
            model="route-a",
            succeeded=True,
            finish_reason="completed",
            duration_ms=1_000,
            first_event_ms=100,
            cold_start_ms=80,
            cold_start_retries=0,
            tool_calls=2,
            total_tokens=100,
        )
    )
    metrics.record(
        RunMetric(
            finished_at=1_010.0,
            model="route-a",
            succeeded=False,
            finish_reason="guarded",
            duration_ms=4_000,
            first_event_ms=200,
            cold_start_ms=150,
            cold_start_retries=1,
            tool_calls=8,
            total_tokens=500,
            guard_reason="repeated_tool",
        )
    )
    api = FakeTelegramApi()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=FakeRunner(),
        metrics=metrics,
        wall_clock=lambda: 1_100.0,
    )

    await service.handle_update(_update("/doctor"))
    await service.shutdown()

    doctor = api.messages[-1][1]
    assert "XDSH=0.2.2-rc.5" in doctor
    assert "DSH=0.2.2-rc.5" in doctor
    assert "guards=repeated_tool:1" in doctor
    assert "routes=route-a:1/2" in doctor


async def test_product_controls_feed_tasks_track_usage_compact_and_export(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("/goal 完成跨進程續話"))
    await service.handle_update(_update("/plan on"))
    await service.handle_update(_update("/feedback 進度卡很好讀"))
    await service.handle_update(_update("run planned task"))
    await service.wait_idle()
    await service.handle_update(_update("/cost"))
    await service.handle_update(_update("/context"))
    await service.handle_update(_update("/permission status"))
    await service.handle_update(_update("/export"))
    await service.handle_update(_update("/compact"))
    await service.shutdown()

    task = runner.calls[0][0]
    texts = [text for _, text in api.messages]
    assert "Session goal: 完成跨進程續話" in task
    assert "Plan mode is enabled" in task
    assert any("輸入 4" in text and "輸出 2" in text for text in texts)
    assert any("最近回合峰值輸入: 4" in text for text in texts)
    assert any("不可提升權限" in text for text in texts)
    assert any("XDSH 相容壓縮完成" in text for text in texts)
    assert len(api.documents) == 1
    assert api.documents[0][1].endswith("-export.md")
    exported = api.documents[0][2].decode("utf-8")
    assert "進度卡很好讀" in exported
    assert "run planned task" in exported


async def test_fallback_provider_selector_persists_and_reaches_runner(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    sessions = TelegramSessionRegistry(tmp_path / "state", default_model="test-model")
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        sessions=sessions,
        models=FakeModelCatalog(
            ModelProvider(id="primary", models=("test-model",)),
            ModelProvider(id="remote", models=("secondary-model",)),
        ),
    )

    await service.handle_update(_update("/fallback"))
    provider_button = _button(api.keyboards[-1][2], "remote")
    await service.handle_update(_callback(provider_button.callback_data, callback_id="f1"))
    model_button = _button(api.keyboards[-1][2], "secondary-model")
    await service.handle_update(_callback(model_button.callback_data, callback_id="f2"))
    await service.handle_update(_update("task with fallback"))
    await service.wait_idle()
    await service.shutdown()

    assert api.answered_callbacks == ["f1", "f2"]
    assert sessions.current(42).fallback_model == "secondary-model"
    assert runner.fallbacks[-1] == "secondary-model"
    assert any("只重試一次" in text for _, text in api.messages)


async def test_profile_alias_uses_isolated_named_session_workspace(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("/profile new Research"))
    await service.handle_update(_update("profile task"))
    await service.wait_idle()
    await service.handle_update(_update("/profile use main"))
    await service.handle_update(_update("main task"))
    await service.wait_idle()
    await service.handle_update(_update("/profile"))
    await service.shutdown()

    assert runner.calls[0][2].name.startswith("chat-42-s-")
    assert runner.calls[1][2].name == "chat-42"
    assert runner.calls[0][2] != runner.calls[1][2]
    assert any("XDSH 工作 Profile" in text for _, text in api.messages)


async def test_skills_init_and_no_tools_review_are_real_workflows(tmp_path: Path) -> None:
    class FakeWorkspaceReviewer:
        async def review(
            self,
            *,
            workspace: Path,
            scope: str | None = None,
        ) -> WorkspaceReview:
            assert workspace.name == "chat-42"
            assert scope == "app.py"
            return WorkspaceReview("## Verdict\n\nNo defect.", 1, 20)

    workspace = tmp_path / "workspaces" / "chat-42"
    skill_root = workspace / ".xdsh" / "skills" / "research"
    skill_root.mkdir(parents=True)
    (skill_root / "SKILL.md").write_text(
        "# Research\nUse primary sources for research tasks.\n",
        encoding="utf-8",
    )
    (workspace / "app.py").write_text("print('ok')\n", encoding="utf-8")
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        workspace_reviewer=FakeWorkspaceReviewer(),
    )

    await service.handle_update(_update("/skills disable research"))
    await service.handle_update(_update("research task disabled"))
    await service.wait_idle()
    await service.handle_update(_update("/skills enable research"))
    await service.handle_update(_update("research task enabled"))
    await service.wait_idle()
    await service.handle_update(_update("/init"))
    match = re.search(r"/init apply ([a-f0-9]{8})", api.rich_messages[-1][1])
    assert match is not None
    await service.handle_update(_update(f"/init apply {match.group(1)}"))
    await service.handle_update(_update("/review app.py"))
    await service.shutdown()

    assert '<skill name="research">' not in runner.calls[0][0]
    assert '<skill name="research">' in runner.calls[1][0]
    assert (workspace / "AGENTS.md").is_file()
    assert any("No defect" in text for _, text in api.rich_messages)
    assert any("審查範圍: 1 檔" in text for _, text in api.rich_messages)


async def test_builtin_skills_are_listed_read_only_and_have_dsh_projection_semantics(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())

    await service.handle_update(_update("/skills builtin"))
    await service.handle_update(_update("/skills show xdsh-direct-execution"))
    await service.handle_update(_update("/skills disable xdsh-direct-execution"))
    await service.shutdown()

    builtin_listing = api.messages[0][1]
    assert "XDSH 內置 Skills" in builtin_listing
    assert "xdsh-direct-execution" in builtin_listing
    assert "Bundle v2026.09.27" in builtin_listing
    assert api.rich_messages
    assert "# XDSH 內置 Skill: xdsh-direct-execution" in api.rich_messages[0][1]
    assert "shortest safe path" in api.rich_messages[0][1]
    assert "不能透過 /skills enable|disable 覆寫" in api.messages[-1][1]


async def test_skill_curator_and_archive_controls_require_explicit_approval(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    workspace = config.workspace_root / "chat-42"
    skill_root = workspace / ".xdsh" / "skills" / "legacy"
    skill_root.mkdir(parents=True)
    (skill_root / "SKILL.md").write_text(
        "---\n"
        "name: legacy\n"
        "description: A project workflow\n"
        "x-xdsh-owner: agent-approved\n"
        "---\n"
        "# Legacy\n\nUse this bounded workflow.\n",
        encoding="utf-8",
    )
    archive_ids = iter(("a1b2c3d4",))
    archive = SkillArchiveStore(
        config.state_root / "telegram",
        id_factory=lambda: next(archive_ids),
    )
    api = FakeTelegramApi()
    service = TelegramService(
        config,
        api=api,
        runner=FakeRunner(),
        skill_archive=archive,
    )

    await service.handle_update(_update("/skills curate"))
    assert "只讀建議" in api.messages[-1][1]
    await service.handle_update(_update("/skills archive legacy"))
    candidate = archive.snapshot(42).pending[0]
    assert "未變更工作區" in api.messages[-1][1]
    assert skill_root.exists()

    await service.handle_update(_update(f"/skills archive approve {candidate.id}"))
    assert not skill_root.exists()
    archive_root = workspace / ".xdsh" / "skills-archive" / f"legacy-{candidate.id}"
    assert archive_root.exists()

    await service.handle_update(_update(f"/skills archive rollback {candidate.id}"))
    assert skill_root.exists()
    assert not archive_root.exists()
    await service.shutdown()


async def test_plugins_inventory_and_approval_delegate_to_official_cli(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    _plugin_profile(
        config.dsh_home,
        dependencies={"@acme/dsh-tool-existing": "1.0.0"},
        bundles=["@acme/dsh-tool-existing"],
    )
    marker = tmp_path / "plugin-argv.json"
    script = (
        "import json,sys; "
        f"json.dump(sys.argv[1:],open({str(marker)!r},'w')); "
        "print('official plugin command');"
    )
    manager = DshPluginManager(
        config.dsh_home,
        dsh_command=(sys.executable, "-c", script),
        default_profile="xdsh",
    )
    api = FakeTelegramApi()
    service = TelegramService(
        config,
        api=api,
        runner=FakeRunner(),
        plugin_control=PluginControl(manager),
    )

    await service.handle_update(_update("/plugins"))
    assert any("@acme/dsh-tool-existing@1.0.0" in text for _, text in api.messages)
    await service.handle_update(
        _update("/plugins install @acme/dsh-tool-new@1.2.3", user_id=7)
    )
    assert not marker.exists()
    approval = _button(api.keyboards[-1][2], "批准並執行")
    await service.handle_update(_callback(approval.callback_data, callback_id="plugin-approve"))
    await service.shutdown()

    assert json.loads(marker.read_text(encoding="utf-8")) == [
        "plugin",
        "--profile",
        "xdsh",
        "add",
        "@acme/dsh-tool-new@1.2.3",
    ]
    assert any("官方 CLI" in text and "成功" in text for _, text in api.messages)


async def test_plugins_direct_invoke_requires_declared_authenticated_capability(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    _plugin_profile(
        config.dsh_home,
        dependencies={"@acme/dsh-command-calendar": "1.0.0"},
        bundles=["@acme/dsh-command-calendar"],
    )

    class Gateway:
        @property
        def capabilities(self) -> frozenset[str]:
            return frozenset({"plugin:@acme/dsh-command-calendar"})

        async def invoke(
            self,
            *,
            plugin: object,
            arguments: str,
            session_id: str,
            cwd: Path,
        ) -> str:
            del plugin, session_id, cwd
            return f"calendar:{arguments}"

    manager = DshPluginManager(
        config.dsh_home,
        dsh_command=None,
        default_profile="xdsh",
    )
    api = FakeTelegramApi()
    service = TelegramService(
        config,
        api=api,
        runner=FakeRunner(),
        plugin_control=PluginControl(manager, invocation_gateway=Gateway()),
    )

    await service.handle_update(_update("/plugins invoke @acme/dsh-command-calendar today"))
    await service.shutdown()

    assert any("calendar:today" in text for _, text in api.rich_messages)


async def test_plugins_capabilities_are_visible_through_the_shared_catalog(
    tmp_path: Path,
) -> None:
    config = _config(tmp_path)
    _plugin_profile(
        config.dsh_home,
        dependencies={"@acme/dsh-command-calendar": "1.0.0"},
        bundles=["@acme/dsh-command-calendar"],
    )
    package_root = (
        config.dsh_home
        / "profiles"
        / "xdsh"
        / "node_modules"
        / "@acme"
        / "dsh-command-calendar"
    )
    package_root.mkdir(parents=True)
    (package_root / "package.json").write_text(
        json.dumps(
            {
                "name": "@acme/dsh-command-calendar",
                "version": "1.0.0",
                "dsh": {
                    "capabilities": ["calendar.read"],
                    "commands": [{"name": "calendar.list"}],
                },
            }
        ),
        encoding="utf-8",
    )
    manager = DshPluginManager(config.dsh_home, dsh_command=None)
    api = FakeTelegramApi()
    service = TelegramService(
        config,
        api=api,
        runner=FakeRunner(),
        plugin_control=PluginControl(manager),
    )

    await service.handle_update(_update("/plugins capabilities calendar.read"))
    await service.shutdown()

    assert any("calendar.read" in text and "calendar.list" in text for _, text in api.messages)


async def test_official_host_capability_takes_priority_over_compatibility(
    tmp_path: Path,
) -> None:
    class FakeHostCommands:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str]] = []

        @property
        def capabilities(self) -> frozenset[str]:
            return frozenset({"goal"})

        async def execute(
            self,
            *,
            name: str,
            arguments: str,
            session_id: str,
            cwd: Path,
        ) -> NativeCommandReply:
            del session_id, cwd
            self.calls.append((name, arguments))
            return NativeCommandReply("native DSH goal result")

    api = FakeTelegramApi()
    controls = ProductSessionControl(tmp_path / "state")
    host = FakeHostCommands()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=FakeRunner(),
        controls=controls,
        host_commands=host,
    )

    await service.handle_update(_update("/goal native objective"))
    await service.shutdown()

    assert host.calls == [("goal", "native objective")]
    assert controls.snapshot("telegram-chat-42").goal is None
    assert (42, "native DSH goal result") in api.messages


async def test_model_command_is_a_provider_then_model_selector(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        models=FakeModelCatalog(
            ModelProvider(id="anthropic", models=("deepseek-v4-pro", "kimi-k2.6")),
            ModelProvider(id="openai", models=("qwen-local", "test-model")),
        ),
    )

    await service.handle_update(_update("/model"))
    provider_markup = api.keyboards[-1][2]
    provider_button = _button(provider_markup, "anthropic")
    await service.handle_update(_callback(provider_button.callback_data, callback_id="p1"))
    model_markup = api.keyboards[-1][2]
    model_button = _button(model_markup, "kimi-k2.6")
    await service.handle_update(_callback(model_button.callback_data, callback_id="m1"))
    await service.handle_update(_update("provider-selected task"))
    await service.wait_idle()
    await service.shutdown()

    assert api.answered_callbacks == ["p1", "m1"]
    assert runner.models[-1] == "kimi-k2.6"
    assert any("提供商" in text for _, text in api.messages)
    assert any("模型已切換" in text for _, text in api.messages)


@pytest.mark.parametrize("locale", _LOCALES)
async def test_provider_setup_intercepts_private_credentials_before_durable_task_routing(
    tmp_path: Path, locale: str,
) -> None:
    from xdsh.core.provider_ui_i18n import provider_ui

    api = FakeTelegramApi()
    runner = FakeRunner()
    registry = ProviderRegistry(tmp_path / "providers")
    config = _config(tmp_path)
    service = TelegramService(config, api=api, runner=runner, provider_registry=registry)
    service._state.save_language(7, locale)
    try:
        await service.handle_update(_update("/model add", chat_id=7))
        for value in ["custom", "openai", "http://127.0.0.1:8080/v1", "custom-model"]:
            await service.handle_update(_update(value, chat_id=7))
        secret = "synthetic-private-key-not-for-the-agent"
        await service.handle_update(_update(secret, chat_id=7))
        assert not registry.connections()
        approve = next(button.callback_data for row in api.keyboards[-1][2].rows
                       for button in row if button.callback_data.startswith("model.setup.approve."))
        await service.handle_update(_callback(approve, chat_id=7, user_id=8))
        assert not registry.connections()
        await service.handle_update(_callback(approve, chat_id=7))
        await service.handle_update(_callback(approve, chat_id=7))
        assert len(registry.connections()) == 1
        assert registry.credential(registry.connections()[0], {}) == secret
        assert not runner.calls
        assert secret not in repr(api.messages) + repr(api.keyboards)
        assert sum(provider_ui(locale, "saved") in text for _, text in api.messages) == 1
    finally:
        await service.shutdown()
    # No task/state persistence may contain the credential. Only the separate
    # explicitly approved provider-secret file above is allowed to store it.
    for path in config.state_root.rglob("*"):
        if path.is_file():
            assert secret.encode() not in path.read_bytes()


@pytest.mark.parametrize("locale", _LOCALES)
async def test_model_selection_and_expired_choice_are_localized(
    tmp_path: Path, locale: str,
) -> None:
    from xdsh.core.model_i18n import model_text, validate_model_catalog
    from xdsh.core.settings_i18n import settings_text

    validate_model_catalog()
    api = FakeTelegramApi()
    service = TelegramService(
        _config(tmp_path), api=api, runner=FakeRunner(),
        models=FakeModelCatalog(ModelProvider(id="vendor", models=("test-model", "exact-model"))),
    )
    service._state.save_language(42, locale)
    await service.handle_update(_update("/model"))
    assert settings_text(locale, "providers") in api.messages[-1][1]
    await service.handle_update(_update("/model exact-model"))
    assert service._sessions.current(42).model == "exact-model"
    assert "exact-model" in api.messages[-1][1]
    await service._select_model_token(42, "invalid-token")
    assert api.messages[-1][1] == model_text(locale, "stale")
    assert service._sessions.current(42).model == "exact-model"
    await service.handle_update(_update("/model unknown-model"))
    assert api.messages[-1][1] == model_text(locale, "unknown", model="unknown-model")
    await service.shutdown()


async def test_model_selector_labels_hermes_provider_with_icon(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=FakeRunner(),
        models=FakeModelCatalog(
            ModelProvider(id="volc-coding", models=("doubao-seed-2.0-pro",)),
            ModelProvider(id="local-llama", models=("qwen-local",)),
        ),
    )

    await service.handle_update(_update("/model"))

    labels = [button.text for row in api.keyboards[-1][2].rows for button in row]
    assert "🔥 火山引擎 ARK · volc-coding" in labels
    assert "🖥️ 本地 LLM · local-llama" in labels
    await service.shutdown()


async def test_runner_receives_bounded_tool_efficiency_policy(tmp_path: Path) -> None:
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=runner)

    await service.handle_update(_update("inspect the project"))
    await service.wait_idle()
    await service.shutdown()

    prompt = runner.system_prompts[0]
    assert prompt is not None
    assert "Prefer structured native tools" in prompt
    assert "Honor retryable=false: no repeated denied action" in prompt
    assert "Update Todo at each milestone" in prompt


async def test_model_selector_marks_and_rejects_execution_unavailable_route(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=FakeRunner(),
        models=FakeModelCatalog(
            ModelProvider(id="anthropic", models=("broken-model", "test-model")),
            health=(
                ModelRouteHealth(
                    model="broken-model",
                    availability=ModelAvailability.UNAVAILABLE,
                    detail="http_500",
                ),
                ModelRouteHealth(
                    model="test-model",
                    availability=ModelAvailability.AVAILABLE,
                    detail="execution_ok",
                ),
            ),
        ),
    )

    await service.handle_update(_update("/model anthropic"))
    markup = api.keyboards[-1][2]
    assert "🔴 broken-model" in [button.text for row in markup.rows for button in row]
    await service.handle_update(_update("/model broken-model"))
    await service.shutdown()

    current = TelegramSessionRegistry(
        _config(tmp_path).state_root / "telegram",
        default_model="test-model",
    ).current(42)
    assert current.model == "test-model"
    assert any("最小執行探測失敗" in text for _, text in api.messages)


async def test_reasoning_and_thinking_commands_persist_and_control_output(
    tmp_path: Path,
) -> None:
    class ReasoningRunner(FakeRunner):
        def run(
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
            del fallback, system_prompt, resume_context
            self.calls.append((task, session_id, cwd))
            self.models.append(model)
            self.reasoning_efforts.append(reasoning_effort)

            async def events() -> AsyncIterator[RunnerEventT]:
                yield ReasoningEvent(
                    session_id=session_id,
                    text="先分析 API_KEY=super-secret-value。",
                )
                yield FinishEvent(
                    session_id=session_id,
                    reason="completed",
                    final_text=f"answer:{task}",
                )

            return events()

    api = FakeTelegramApi()
    runner = ReasoningRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("/reasoning"))
    reasoning_button = _button(api.keyboards[-1][2], "高")
    await service.handle_update(
        _callback(reasoning_button.callback_data, callback_id="reasoning-high")
    )
    await service.handle_update(_update("/thinking"))
    thinking_button = _button(api.keyboards[-1][2], "顯示")
    await service.handle_update(_callback(thinking_button.callback_data, callback_id="thinking-on"))
    await service.handle_update(_update("reasoning task"))
    await service.wait_idle()
    await service.handle_update(_update("/thinking off"))
    await service.handle_update(_update("hidden reasoning task"))
    await service.wait_idle()
    await service.shutdown()

    assert runner.reasoning_efforts == ["high", "high"]
    assert api.answered_callbacks == ["reasoning-high", "thinking-on"]
    thinking_messages = [
        text for _, text in api.rich_messages if text.startswith("### 🧠 Thinking")
    ]
    assert len(thinking_messages) == 1
    assert "API_KEY=***" in thinking_messages[0]
    assert "super-secret-value" not in thinking_messages[0]
    assert (42, "answer:reasoning task") in api.rich_messages
    assert (42, "answer:hidden reasoning task") in api.rich_messages
    assert not any("super-secret-value" in text for _, text in api.messages)

    reloaded = TelegramSessionRegistry(
        _config(tmp_path).state_root / "telegram",
        default_model="test-model",
    )
    current = reloaded.current(42)
    assert current.reasoning_effort == "high"
    assert current.show_thinking is False


async def test_reasoning_rejects_verified_incompatible_model_route(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        models=FakeModelCatalog(
            ModelProvider(id="anthropic", models=("glm-5.1", "test-model")),
        ),
    )

    await service.handle_update(_update("/reasoning high"))
    await service.handle_update(_update("/model glm-5.1"))
    await service.handle_update(_update("/reasoning high"))
    await service.shutdown()

    current = TelegramSessionRegistry(
        _config(tmp_path).state_root / "telegram",
        default_model="test-model",
    ).current(42)
    assert current.model == "glm-5.1"
    assert current.reasoning_effort == "off"
    assert any("已重設為 off" in text for _, text in api.messages)
    assert any("不支援" in text and "/reasoning off" in text for _, text in api.messages)


async def test_reasoning_uses_user_declared_capability_for_arbitrary_model(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        models=FakeModelCatalog(
            ModelProvider(id="vendor", models=("vendor-reasoner",)),
            profiles=(ModelProfile("vendor-reasoner", reasoning=False),),
        ),
    )

    await service.handle_update(_update("/model vendor-reasoner"))
    await service.handle_update(_update("/reasoning high"))
    await service.shutdown()

    assert any("不支援" in text and "/reasoning off" in text for _, text in api.messages)


@pytest.mark.parametrize("locale", tuple(locale for locale in _LOCALES if locale != "zh-TW"))
async def test_thinking_controls_use_chat_locale_end_to_end(tmp_path: Path, locale: str) -> None:
    from xdsh.core.settings_i18n import settings_text, validate_settings_catalog

    validate_settings_catalog()
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    service._state.save_language(42, locale)
    await service.handle_update(_update("/thinking"))
    assert settings_text(locale, "thinking") in api.messages[-1][1]
    assert settings_text(locale, "show") in api.keyboards[-1][2].rows[0][0].text
    await service.handle_update(_callback("thinking.select.off"))
    assert settings_text(locale, "hide") in api.messages[-1][1]
    assert settings_text(locale, "display_note") in api.messages[-1][1]
    await service.handle_update(_update("/thinking invalid"))
    assert api.messages[-1][1] == settings_text(
        locale, "usage", command="/thinking on · /thinking off",
    )
    await service.shutdown()


@pytest.mark.parametrize("locale", _LOCALES)
async def test_reasoning_controls_use_chat_locale_end_to_end(tmp_path: Path, locale: str) -> None:
    from xdsh.core.settings_i18n import effort_label, settings_text

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    service._state.save_language(42, locale)
    await service.handle_update(_update("/reasoning"))
    assert settings_text(locale, "reasoning") in api.messages[-1][1]
    button = _button(api.keyboards[-1][2], effort_label(locale, "high"))
    assert button.callback_data == "reasoning.select.high"
    await service.handle_update(_callback(button.callback_data))
    assert service._sessions.current(42).reasoning_effort == "high"
    assert settings_text(locale, "generation") in api.messages[-1][1]
    assert effort_label(locale, "high") in api.messages[-1][1]
    await service.handle_update(_update("/reasoning invalid"))
    assert settings_text(locale, "usage", command="/reasoning") in api.messages[-1][1]
    await service.shutdown()


async def test_hitl_callback_reaches_raw_runner_not_transport_wrapper(
    tmp_path: Path,
) -> None:
    class HitlTarget:
        def __init__(self) -> None:
            self.calls: list[tuple[str, object]] = []

        def respond_hitl(self, request_id: str, value: object) -> bool:
            self.calls.append((request_id, value))
            return True

    api = FakeTelegramApi()
    target = HitlTarget()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=FakeRunner(),
        hitl_runner=target,
    )
    service._hitl_requests["req-1"] = (42, (), "approval")

    await service._handle_hitl_callback(42, 7, "hitl.req-1.allow")

    assert target.calls == [("req-1", "allowed-once")]
    assert any("Allowed once" in text for _, text in api.messages)
    await service.shutdown()


async def test_reasoning_selector_uses_declared_model_tiers(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    service = TelegramService(
        replace(_config(tmp_path), model="tiered"),
        api=api,
        runner=FakeRunner(),
        models=FakeModelCatalog(
            ModelProvider(id="vendor", models=("tiered",)),
            profiles=(
                ModelProfile(
                    "tiered",
                    reasoning=True,
                    reasoning_efforts=("low", "high"),
                ),
            ),
        ),
    )

    await service.handle_update(_update("/reasoning"))
    callbacks = {
        button.callback_data
        for row in api.keyboards[-1][2].rows
        for button in row
    }
    assert callbacks == {
        "reasoning.select.off",
        "reasoning.select.low",
        "reasoning.select.high",
    }

    await service.handle_update(_update("/reasoning medium"))
    assert any(
        "不支援" in text and "/reasoning off / low / high" in text
        for _, text in api.messages
    )
    await service.shutdown()


async def test_thinking_selector_respects_explicit_model_capability(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    service = TelegramService(
        replace(_config(tmp_path), model="text-only"),
        api=api,
        runner=FakeRunner(),
        models=FakeModelCatalog(
            ModelProvider(id="vendor", models=("text-only",)),
            profiles=(ModelProfile("text-only", thinking=False),),
        ),
    )

    await service.handle_update(_update("/thinking"))
    assert any("不支援" in text for _, text in api.messages)
    await service.handle_update(_update("/thinking on"))
    await service.shutdown()

    current = TelegramSessionRegistry(
        _config(tmp_path).state_root / "telegram",
        default_model="test-model",
    ).current(42)
    assert current.show_thinking is False
    assert any("不支援" in text for _, text in api.messages)


@pytest.mark.parametrize("memory_request", [
    "/learn add 回覆時先給結論",
    "请永久记住\uff1a回覆時先給結論",
    "請持久保存\uff1a回覆時先給結論",
    "remember permanently: 回覆時先給結論",
])
async def test_learning_candidate_requires_approval_before_future_task_injection(
    tmp_path: Path, memory_request: str,
) -> None:
    ids = iter(("a1b2c3d4",))
    learning = LearningLedger(
        _config(tmp_path).state_root / "telegram",
        id_factory=lambda: next(ids),
    )
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        learning=learning,
    )

    await service.handle_update(_update(memory_request))
    assert api.keyboards, api.messages
    candidate_button = _button(api.keyboards[-1][2], "批准")
    assert runner.calls == []
    assert learning.snapshot(42).approved == ()

    await service.handle_update(
        _callback(candidate_button.callback_data, callback_id="learn-approve")
    )
    await service.handle_update(_update("分析這個問題"))
    await service.wait_idle()
    await service.handle_update(_update("/memory"))
    await service.shutdown()

    submitted = runner.calls[0][0]
    assert "same authority as the current Telegram user" in submitted
    assert "回覆時先給結論" in submitted
    assert submitted.endswith("Current Telegram task:\n分析這個問題")
    assert api.answered_callbacks == ["learn-approve"]
    assert any("已批准知識 (1)" in text for _, text in api.messages)


@pytest.mark.parametrize("background", [False, True])
async def test_skill_selection_routes_original_intent_not_memory(
    tmp_path: Path, background: bool,
) -> None:
    config = _config(tmp_path)
    workspace = config.workspace_root / "chat-42"
    for name, description in {
        "city-transit": "city transit current user historical project notes authority",
        "model-availability": "coding model availability",
        "model-plan": "coding plan model",
    }.items():
        root = workspace / ".xdsh" / "skills" / name
        root.mkdir(parents=True)
        (root / "SKILL.md").write_text(f"---\ndescription: {description}\n---\nProcedure")
    learning = LearningLedger(config.state_root / "telegram")
    entry = learning.stage(42, "city transit rules", origin="test")
    learning.approve(42, entry.id)
    runner = FakeRunner()
    service = TelegramService(config, api=FakeTelegramApi(), runner=runner, learning=learning)
    try:
        prefix = "/background " if background else ""
        await service.handle_update(_update(prefix + "请查询 coding plan model availability"))
        await service.wait_idle()
        task = runner.calls[0][0]
        assert '<skill name="model-plan">' in task
        assert '<skill name="model-availability">' in task
        assert '<skill name="city-transit">' not in task
        assert "city transit rules" in task
    finally:
        await service.shutdown()


@pytest.mark.parametrize("locale", _LOCALES)
async def test_memory_approval_localizes_without_applying_early(
    tmp_path: Path, locale: str,
) -> None:
    from xdsh.core.approval_i18n import approval_text

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    service._state.save_language(42, locale)
    await service.handle_update(_update("/learn add user Keep this exact sample text"))
    assert service._learning.snapshot(42).approved == ()
    assert "Keep this exact sample text" in api.messages[-1][1]
    assert approval_text(locale, "pending") in api.messages[-1][1]
    button = _button(api.keyboards[-1][2], approval_text(locale, "approve"))
    await service.handle_update(_callback(button.callback_data))
    approved = service._learning.snapshot(42).approved
    assert len(approved) == 1
    assert approval_text(locale, "approved", id=approved[0].id) in api.messages[-1][1]
    await service._decide_learning(42, "missing-id", approve=True)
    assert api.messages[-1][1] == approval_text(locale, "error")
    assert len(service._learning.snapshot(42).approved) == 1
    await service.shutdown()


async def test_memory_approval_request_is_host_owned(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    await service.handle_update(_update("为会话启用审批服务。"))
    await service.wait_idle()
    await service.shutdown()
    assert not runner.calls
    assert any("/learn add user" in text for _, text in api.messages)


def test_default_answer_capacity_preserves_large_final(tmp_path: Path) -> None:
    config = _config(tmp_path)
    renderer = TurnRenderer(max_answer_chars=config.max_answer_chars)
    body = "报告内容" * 50_000
    renderer.accept(FinishEvent(session_id="session", reason="completed", final_text=body))
    assert not renderer.truncated
    assert "".join(renderer.text_parts) == body


def test_completion_caveat_cannot_block_delivery_of_the_answer(tmp_path: Path) -> None:
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=FakeRunner())
    renderer = TurnRenderer(max_answer_chars=10000, language="zh-CN")
    renderer.accept(FinishEvent(session_id="session", reason="completed", final_text=(
        "已全部完成。\nFig9未复现。"
    )))
    renderer.apply_output_contract()
    messages = service._terminal_messages(renderer, outcome="completed", error_text=None)
    assert messages[0].kind == "markdown" and "Fig9未复现" in messages[0].text
    assert messages[1].kind == "text" and "交付核验" in messages[1].text


def test_large_json_terminal_parts_fit_telegram_and_ledger(tmp_path: Path) -> None:
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=FakeRunner())
    body = json.dumps({"report": "数据" * 95_000}, ensure_ascii=False)
    renderer = TurnRenderer(max_answer_chars=200_000, show_reasoning=False,
                            original_request="只输出 JSON")
    renderer.accept(FinishEvent(session_id="session", reason="completed", final_text=body))
    messages = service._terminal_messages(renderer, outcome="completed", error_text=None)
    assert all(m.kind == "text" and len(m.text.encode('utf-16-le')) // 2 <= 3800
               for m in messages)
    assert "".join(m.text for m in messages) == body
    turn = service._delivery.begin_direct(chat_id=123, session_key="main",
                                         session_id="session", prompt="report")
    service._delivery.finish(turn.id, outcome="completed", partial_text="", messages=messages)
    assert service._delivery.health_summary().running_turns == 0


@pytest.mark.parametrize("size", [16_000, 16_001, 20_000, 30_000, 60_000, 200_000])
@pytest.mark.parametrize("reason", ["completed", "max-tokens"])
def test_long_terminal_answer_fits_durable_outbox(
    tmp_path: Path, size: int, reason: str,
) -> None:
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=FakeRunner())
    renderer = TurnRenderer(max_answer_chars=200_000, show_reasoning=False)
    answer = "长答案" * (size // 3) + "尾" * (size % 3)
    renderer.accept(TextEvent(session_id="session", text=answer))
    renderer.accept(FinishEvent(session_id="session", reason=reason))
    messages = service._terminal_messages(
        renderer, outcome="completed" if reason == "completed" else "failed", error_text=None,
    )
    assert all(len(message.text) <= 16_000 for message in messages)
    assert "".join(message.text for message in messages if message.kind == "markdown") == answer


def test_long_terminal_thinking_fits_durable_outbox(tmp_path: Path) -> None:
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=FakeRunner())
    renderer = TurnRenderer(max_answer_chars=60_000, show_reasoning=True)
    renderer.accept(ReasoningEvent(session_id="session", text="思考" * 10_000))
    renderer.accept(FinishEvent(session_id="session", reason="completed"))
    messages = service._terminal_messages(renderer, outcome="completed", error_text=None)
    assert all(len(message.text) <= 16_000 for message in messages)
    assert sum(message.text.count("思考") for message in messages) == 10_000


@pytest.mark.parametrize("broken_render", [False, True])
async def test_terminal_delivery_closes_long_turn_even_if_renderer_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken_render: bool,
) -> None:
    from xdsh.telegram.service import _TurnProgress

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    turn = service._delivery.begin_direct(
        chat_id=123, session_key="main", session_id="session", prompt="Write a report",
    )
    progress = _TurnProgress(
        session_id="session", cwd=tmp_path, model="test", effective_model="test",
        fallback_model=None, reasoning_effort="off", show_thinking=False,
        language="en", resume_context=None, started_at=0, turn_id=turn.id,
    )
    renderer = TurnRenderer(max_answer_chars=60_000, show_reasoning=False)
    answer = "research result " * 2_000
    renderer.accept(TextEvent(session_id="session", text=answer))
    renderer.accept(FinishEvent(session_id="session", reason="max-tokens"))
    if broken_render:
        def fail(*args: object, **kwargs: object) -> None:
            raise ValueError("synthetic rendering failure")
        monkeypatch.setattr(service, "_terminal_messages", fail)
        monkeypatch.setattr(service, "_durable_partial", fail)
    await service._persist_terminal_delivery(123, progress, renderer, outcome="failed")
    assert service._delivery.health_summary().running_turns == 0
    assert not service._delivery.pending_outbox(123)
    assert "".join(text for _, text in api.rich_messages) == answer.strip()
    await service.shutdown()


def test_failed_turn_does_not_append_empty_thinking_notice(tmp_path: Path) -> None:
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=FakeRunner())
    renderer = TurnRenderer(max_answer_chars=1_000, show_reasoning=True)
    renderer.accept(ErrorEvent(session_id="session", code="TIMEOUT", message="private"))
    renderer.accept(FinishEvent(session_id="session", reason="error"))
    messages = service._terminal_messages(renderer, outcome="failed", error_text=None)
    assert len(messages) == 1


async def test_conversation_recall_does_not_stage_durable_memory(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    await service.handle_update(_update("项目负责人是林工, 稍后会问你。"))
    await service.wait_idle()
    await service.shutdown()
    assert len(runner.calls) == 1
    assert not any("學習候選" in text for _, text in api.messages)


async def test_user_and_memory_layers_are_managed_and_retrieved_separately(
    tmp_path: Path,
) -> None:
    ids = iter(("a1b2c3d4", "b2c3d4e5"))
    learning = LearningLedger(
        _config(tmp_path).state_root / "telegram",
        id_factory=lambda: next(ids),
    )
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        learning=learning,
    )

    await service.handle_update(_update("/learn add user 回覆時使用繁體中文"))
    await service.handle_update(
        _callback(_button(api.keyboards[-1][2], "批准").callback_data, callback_id="u")
    )
    await service.handle_update(_update("/learn add memory XDSH 部署在 3090 伺服器"))
    await service.handle_update(
        _callback(_button(api.keyboards[-1][2], "批准").callback_data, callback_id="m")
    )
    await service.handle_update(_update("/memory user"))
    user_view = api.messages[-1][1]
    await service.handle_update(_update("/memory memory"))
    memory_view = api.messages[-1][1]
    await service.handle_update(_update("檢查 XDSH 在 3090 的部署"))
    await service.wait_idle()
    await service.shutdown()

    assert "a1b2c3d4" in user_view and "b2c3d4e5" not in user_view
    assert "b2c3d4e5" in memory_view and "a1b2c3d4" not in memory_view
    submitted = runner.calls[-1][0]
    assert "[USER preferences]" in submitted
    assert "[MEMORY relevant facts]" in submitted
    assert "回覆時使用繁體中文" in submitted
    assert "XDSH 部署在 3090 伺服器" in submitted


async def test_explicit_remember_request_is_staged_only_after_success(tmp_path: Path) -> None:
    ids = iter(("a1b2c3d4",))
    learning = LearningLedger(
        _config(tmp_path).state_root / "telegram",
        id_factory=lambda: next(ids),
    )
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        learning=learning,
    )

    await service.handle_update(_update("請記住\uff1a我偏好繁體中文"))
    await service.wait_idle()
    await service.shutdown()

    snapshot = learning.snapshot(42)
    assert runner.calls[0][0] == "請記住\uff1a我偏好繁體中文"
    assert [entry.summary for entry in snapshot.pending] == ["我偏好繁體中文"]
    assert snapshot.approved == ()
    assert any("尚未套用" in text for _, text in api.messages)


async def test_no_tools_background_reviewer_stages_candidate_on_durable_cadence(
    tmp_path: Path,
) -> None:
    class FakeLearningReviewer:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str, tuple[str, ...]]] = []

        async def review(
            self,
            *,
            user_text: str,
            final_text: str,
            tool_names: tuple[str, ...],
        ) -> LearningProposal | None:
            self.calls.append((user_text, final_text, tool_names))
            return LearningProposal("使用者偏好簡潔的進度摘要")

    ids = iter(("a1b2c3d4",))
    config = replace(_config(tmp_path), learning_review_interval=1)
    learning = LearningLedger(
        config.state_root / "telegram",
        id_factory=lambda: next(ids),
    )
    reviewer = FakeLearningReviewer()
    api = FakeTelegramApi()
    service = TelegramService(
        config,
        api=api,
        runner=FakeRunner(),
        learning=learning,
        learning_reviewer=reviewer,
    )

    await service.handle_update(_update("普通任務"))
    await service.wait_idle()
    await service.shutdown()

    snapshot = learning.snapshot(42)
    assert reviewer.calls == [("普通任務", "answer:普通任務", ("bash",))]
    assert snapshot.successful_turns == 1
    assert snapshot.last_reviewed_turn == 1
    assert [entry.origin for entry in snapshot.pending] == ["background_review"]
    assert any("學習候選" in text for _, text in api.messages)


async def test_learning_off_disables_explicit_and_background_capture(tmp_path: Path) -> None:
    class UnexpectedReviewer:
        async def review(
            self,
            *,
            user_text: str,
            final_text: str,
            tool_names: tuple[str, ...],
        ) -> LearningProposal | None:
            del user_text, final_text, tool_names
            raise AssertionError("reviewer must not run")

    config = replace(_config(tmp_path), learning_review_interval=1)
    learning = LearningLedger(config.state_root / "telegram")
    service = TelegramService(
        config,
        api=FakeTelegramApi(),
        runner=FakeRunner(),
        learning=learning,
        learning_reviewer=UnexpectedReviewer(),
    )

    await service.handle_update(_update("/learn off"))
    await service.handle_update(_update("請記住\uff1a不應建立候選"))
    await service.wait_idle()
    await service.shutdown()

    snapshot = learning.snapshot(42)
    assert snapshot.pending == ()
    assert snapshot.successful_turns == 1
    assert snapshot.last_reviewed_turn == 0


async def test_new_foreground_task_cancels_stale_background_review(tmp_path: Path) -> None:
    class CancellableReviewer:
        def __init__(self) -> None:
            self.calls = 0
            self.first_started = asyncio.Event()
            self.first_cancelled = asyncio.Event()

        async def review(
            self,
            *,
            user_text: str,
            final_text: str,
            tool_names: tuple[str, ...],
        ) -> LearningProposal | None:
            del user_text, final_text, tool_names
            self.calls += 1
            if self.calls > 1:
                return None
            self.first_started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.first_cancelled.set()
                raise
            return None

    config = replace(_config(tmp_path), learning_review_interval=1)
    reviewer = CancellableReviewer()
    service = TelegramService(
        config,
        api=FakeTelegramApi(),
        runner=FakeRunner(),
        learning_reviewer=reviewer,
    )

    await service.handle_update(_update("first task"))
    await asyncio.wait_for(reviewer.first_started.wait(), timeout=1.0)
    await service.handle_update(_update("second task"))
    await service.wait_idle()
    await service.shutdown()

    assert reviewer.first_cancelled.is_set()
    assert reviewer.calls == 2


async def test_background_skill_candidate_diff_approval_reuse_and_rollback(
    tmp_path: Path,
) -> None:
    content = (
        "---\n"
        "name: bounded-research\n"
        "description: Use for bounded research with primary-source evidence\n"
        "x-xdsh-owner: agent-approved\n"
        "---\n"
        "# Bounded research\n\n"
        "1. Read two primary sources.\n"
        "2. Compare the evidence.\n"
        "3. Report limitations and stop.\n"
    )

    class FakeSkillReviewer:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str, tuple[str, ...], tuple[ManagedSkillSource, ...]]] = []

        async def review_skill(
            self,
            *,
            user_text: str,
            final_text: str,
            tool_names: tuple[str, ...],
            existing_skills: tuple[ManagedSkillSource, ...],
        ) -> SkillProposal | None:
            self.calls.append((user_text, final_text, tool_names, existing_skills))
            if len(self.calls) > 1:
                return None
            return SkillProposal(
                "bounded-research",
                "Reuse a bounded primary-source research workflow",
                content,
            )

    ids = iter(("a1b2c3d4",))
    config = replace(
        _config(tmp_path),
        learning_review_interval=1_000,
        skill_review_interval=1,
    )
    evolution = SkillEvolutionStore(
        config.state_root / "telegram",
        id_factory=lambda: next(ids),
    )
    reviewer = FakeSkillReviewer()
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        skill_evolution=evolution,
        skill_reviewer=reviewer,
        metrics=(metrics := RunMetricsStore(tmp_path / "skill-metrics.sqlite3")),
    )

    await service.handle_update(_update("/language zh-CN"))
    await service.handle_update(_update("research task"))
    await service.wait_idle()

    candidate = evolution.snapshot(42).pending[0]
    assert candidate.id == "a1b2c3d4"
    assert reviewer.calls[0][2] == ("bash",)
    candidate_message = api.messages[-1][1]
    assert "Skill 候选 a1b2c3d4" in candidate_message
    assert "支持文件" in candidate_message
    assert "support files" not in candidate_message

    await service.handle_update(_update("/skills diff a1b2c3d4"))
    assert api.documents[-1][1] == "skill-a1b2c3d4.diff"
    assert b"+x-xdsh-owner: agent-approved" in api.documents[-1][2]

    await service.handle_update(_update("/skills approve a1b2c3d4"))
    target = (
        config.workspace_root / "chat-42" / ".xdsh" / "skills" / "bounded-research" / "SKILL.md"
    )
    assert target.read_text(encoding="utf-8") == content

    await service.handle_update(_update("bounded research evidence"))
    await service.wait_idle()
    assert '<skill name="bounded-research">' in runner.calls[-1][0]
    outcome = metrics.summary(since=0).skill_outcomes
    assert tuple((item.skill, item.runs, item.succeeded) for item in outcome) == (
        ("bounded-research", 1, 1),
    )
    await service.handle_update(_update("/skills stats"))
    assert "bounded-research · 1/1 成功 (100%)" in api.messages[-1][1]
    assert "不代表因果提升" in api.messages[-1][1]

    await service.handle_update(_update("/skills rollback a1b2c3d4"))
    assert not target.exists()
    assert evolution.snapshot(42).entries[0].status == "rolled_back"
    await service.shutdown()


async def test_session_command_creates_lists_switches_and_archives_sessions(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    config = _config(tmp_path)
    keys = iter(("research1",))
    sessions = TelegramSessionRegistry(
        config.state_root / "telegram",
        default_model=config.model,
        key_factory=lambda: next(keys),
    )
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        sessions=sessions,
    )

    await service.handle_update(_update("/session new Research"))
    await service.handle_update(_update("research task"))
    await service.wait_idle()
    await service.handle_update(_update("/session"))
    main_button = _button(api.keyboards[-1][2], "Main")
    await service.handle_update(_callback(main_button.callback_data, callback_id="s1"))
    await service.handle_update(_update("main task"))
    await service.wait_idle()
    await service.handle_update(_update("/session delete Research"))
    await service.shutdown()

    assert [call[1] for call in runner.calls] == [
        "telegram-chat-42-s-research1",
        "telegram-chat-42",
    ]
    assert api.answered_callbacks == ["s1"]
    assert [session.key for session in sessions.list_sessions(42)] == ["main"]
    assert "telegram-chat-42-s-research1" in runner.reset_sessions
    assert any("日誌保留" in text for _, text in api.messages)


async def test_session_clear_all_confirm_once_and_preserve_other_chat(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    config = _config(tmp_path)
    sessions = TelegramSessionRegistry(config.state_root / "telegram", default_model=config.model)
    for i in range(19):
        sessions.create(42, f"Test {i}")
    old = sessions.list_sessions(42)
    other = sessions.current(43)
    service = TelegramService(config, api=api, runner=FakeRunner(), sessions=sessions)
    await service.handle_update(_update("/session"))
    button = next(b for row in api.keyboards[-1][2].rows for b in row
                  if b.callback_data == "session.clear-all")
    await service.handle_update(_callback(button.callback_data))
    confirm = next(b for row in api.keyboards[-1][2].rows for b in row
                   if b.callback_data.startswith("session.clear-confirm."))
    assert sessions.list_sessions(42) == old
    await service._handle_callback(43, 7, confirm.callback_data)
    assert sessions.current(43) == other
    await service.handle_update(_callback(confirm.callback_data, callback_id="clear1"))
    fresh = sessions.current(42)
    assert len(sessions.list_sessions(42)) == 1
    assert fresh.runner_session_id not in {s.runner_session_id for s in old}
    assert fresh.model == old[-1].model
    count = len(api.messages)
    await service.handle_update(_callback(confirm.callback_data, callback_id="clear2"))
    assert sessions.current(42) == fresh
    assert len(api.messages) == count
    assert sessions.current(43) == other
    sessions.create(42, "Available again")
    await service.shutdown()


async def test_session_clear_all_rejects_changed_state_and_cancel(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    config = _config(tmp_path)
    sessions = TelegramSessionRegistry(config.state_root / "telegram", default_model=config.model)
    service = TelegramService(config, api=api, runner=FakeRunner(), sessions=sessions)
    await service.handle_update(_update("/session clear-all"))
    confirm = next(b for row in api.keyboards[-1][2].rows for b in row
                   if b.callback_data.startswith("session.clear-confirm."))
    sessions.create(42, "New since prompt")
    old = sessions.list_sessions(42)
    await service.handle_update(_callback(confirm.callback_data))
    assert sessions.list_sessions(42) == old
    await service.handle_update(_update("/session clear-all"))
    buttons = [b for row in api.keyboards[-1][2].rows for b in row]
    cancel = next(b for b in buttons if b.callback_data.startswith("session.clear-cancel."))
    confirm = next(b for b in buttons if b.callback_data.startswith("session.clear-confirm."))
    await service.handle_update(_callback(cancel.callback_data, callback_id="cancel1"))
    await service.handle_update(_callback(confirm.callback_data, callback_id="stale"))
    assert sessions.list_sessions(42) == old
    await service.shutdown()


@pytest.mark.parametrize("change", ["expired", "queued", "busy", "switched"])
async def test_session_clear_confirmation_rechecks_safety(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:
    api = FakeTelegramApi()
    config = _config(tmp_path)
    sessions = TelegramSessionRegistry(config.state_root / "telegram", default_model=config.model)
    first = sessions.current(42)
    sessions.create(42, "Second")
    now = [100.0]
    service = TelegramService(
        config, api=api, runner=FakeRunner(), sessions=sessions, clock=lambda: now[0],
    )
    await service._request_session_clear(42)
    token = service._session_clear_requests[42][0]
    if change == "expired":
        now[0] += 121
    elif change == "queued":
        service._delivery.enqueue(chat_id=42, session_key=first.key, prompt="Queued task")
    elif change == "busy":
        monkeypatch.setattr(service, "_chat_busy", lambda chat_id: True)
    else:
        sessions.switch(42, first.key)
    old = sessions.list_sessions(42)
    await service._confirm_session_clear(42, token)
    assert sessions.list_sessions(42) == old
    assert 42 not in service._session_clear_requests
    await service.shutdown()


async def test_session_checkpoint_rollback_resets_dsh_and_restores_context(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    config = _config(tmp_path)
    controls = ProductSessionControl(
        config.state_root / "telegram",
        id_factory=iter(("aaaa1111", "bbbb2222")).__next__,
    )
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        controls=controls,
    )

    await service.handle_update(_update("first stable fact"))
    await service.wait_idle()
    await service.handle_update(_update("/session checkpoint stable baseline"))
    await service.handle_update(_update("second experiment"))
    await service.wait_idle()
    await service.handle_update(_update("/session rollback aaaa1111"))
    await service.handle_update(_update("third after rollback"))
    await service.wait_idle()
    await service.handle_update(_update("/session checkpoints"))
    await service.shutdown()

    assert runner.reset_sessions == ["telegram-chat-42"]
    assert runner.resume_contexts[2] is not None
    assert "first stable fact" in runner.resume_contexts[2]
    assert "second experiment" not in runner.resume_contexts[2]
    assert any("⏪ 已回滾到 aaaa1111" in text for _, text in api.messages)
    assert any("bbbb2222" in text and "回滾前" in text for _, text in api.messages)


async def test_session_branch_gets_isolated_dsh_identity_and_source_context(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    config = _config(tmp_path)
    sessions = TelegramSessionRegistry(
        config.state_root / "telegram",
        default_model=config.model,
        key_factory=iter(("branch01",)).__next__,
    )
    service = TelegramService(config, api=api, runner=runner, sessions=sessions)

    await service.handle_update(_update("main verified fact"))
    await service.wait_idle()
    await service.handle_update(_update("/session branch Experiment"))
    await service.handle_update(_update("branch question"))
    await service.wait_idle()
    await service.shutdown()

    assert [call[1] for call in runner.calls] == [
        "telegram-chat-42",
        "telegram-chat-42-s-branch01",
    ]
    assert runner.resume_contexts[1] is not None
    assert "main verified fact" in runner.resume_contexts[1]
    assert sessions.current(42).branch_source_session_id == "telegram-chat-42"
    assert any("🌿 已建立並切換到分支" in text for _, text in api.messages)


async def test_search_defaults_to_current_session_and_all_never_runs_agent(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    keys = iter(("research1",))
    config = _config(tmp_path)
    sessions = TelegramSessionRegistry(
        config.state_root / "telegram",
        default_model=config.model,
        key_factory=lambda: next(keys),
    )
    service = TelegramService(config, api=api, runner=runner, sessions=sessions)

    await service.handle_update(_update("/session new Research"))
    await service.handle_update(_update("research marker alpha"))
    await service.wait_idle()
    await service.handle_update(_update("/session use main"))
    await service.handle_update(_update("main marker beta"))
    await service.wait_idle()
    await service.handle_update(_update("/search research marker"))
    current_search = api.messages[-1][1]
    await service.handle_update(_update("/search all research marker"))
    all_search = api.messages[-1][1]
    await service.shutdown()

    assert "0 筆" in current_search
    assert "1 筆" in all_search
    assert "Research" in all_search
    assert "research marker alpha" in all_search
    assert len(runner.calls) == 2


async def test_memory_index_reports_bounded_scoped_health_without_content(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("index this durable marker"))
    await service.wait_idle()
    await service.handle_update(_update("/memory index"))
    await service.shutdown()

    report = api.messages[-1][1]
    assert "Memory index" in report
    assert "回合 1" in report
    assert "fts5+bounded-fuzzy" in report
    assert "不使用外部向量服務" in report
    assert "index this durable marker" not in report


async def test_allowlist_is_fail_closed_and_caption_is_a_task(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    denied_service = TelegramService(
        _config(tmp_path, allowed=frozenset()),
        api=api,
        runner=runner,
    )
    await denied_service.handle_update(_update("not allowed"))

    caption_update = dict(_update("placeholder"))
    caption_update["message"] = {
        "chat": {"id": 42},
        "from": {"id": 7},
        "caption": "caption task",
    }
    allowed_service = TelegramService(_config(tmp_path), api=api, runner=runner)
    await allowed_service.handle_update(caption_update)
    await allowed_service.wait_idle()
    await allowed_service.shutdown()

    assert [call[0] for call in runner.calls] == ["caption task"]


async def test_voice_requires_consent_then_dispatches_transcript_once(tmp_path: Path) -> None:
    class Speech:
        calls = 0

        async def transcribe(self, audio: bytes, endpoint: SpeechEndpoint) -> str:
            self.calls += 1
            return "Please summarize the project"

    api = FakeTelegramApi()
    api.downloads["voice-file"] = b"OggS" + b"\x00" * 16
    speech = Speech()
    runner = FakeRunner()
    endpoint = SpeechEndpoint("http://127.0.0.1:18081/transcribe", "small", "STT_KEY",
                              "raw", local=True)
    service = TelegramService(_config(tmp_path), api=api, runner=runner,
                              speech_endpoints={"local": endpoint}, transcriber=speech)
    update = {"update_id": 20, "message": {"chat": {"id": 7}, "from": {"id": 7},
              "voice": {"file_id": "voice-file", "mime_type": "audio/ogg", "duration": 5}}}
    try:
        await service.handle_update(update)
        assert speech.calls == 0 and not runner.calls
        approve = _button(api.keyboards[-1][2], "本地").callback_data
        await service.handle_update(_callback(approve, chat_id=7, user_id=8))
        assert speech.calls == 0
        await service.handle_update(_callback(approve, chat_id=7))
        await service.handle_update(_callback(approve, chat_id=7))
        await service.wait_idle()
        assert speech.calls == 1
        assert runner.calls[0][0] == "Please summarize the project"
        assert service._state.load_speech_choice(7) == "local:" + endpoint.consent_id
        assert not list(_config(tmp_path).workspace_root.rglob("*.ogg"))
        await service.handle_update(update)
        await service.wait_idle()
        assert speech.calls == 2
    finally:
        await service.shutdown()


async def test_voice_cancellation_does_not_start_agent(tmp_path: Path) -> None:
    started = asyncio.Event()

    class Speech:
        async def transcribe(self, audio: bytes, endpoint: SpeechEndpoint) -> str:
            started.set()
            await asyncio.Event().wait()
            return "must not run"

    api = FakeTelegramApi()
    api.downloads["voice-file"] = b"OggS" + b"\x00" * 16
    runner = FakeRunner()
    endpoint = SpeechEndpoint("http://127.0.0.1:18081/transcribe", "small", "STT_KEY",
                              "raw", local=True)
    service = TelegramService(_config(tmp_path), api=api, runner=runner,
                              speech_endpoints={"local": endpoint}, transcriber=Speech())
    service._state.save_speech_choice(7, "local:" + endpoint.consent_id)
    try:
        await service.handle_update({"message": {"chat": {"id": 7}, "from": {"id": 7},
                                    "voice": {"file_id": "voice-file"}}})
        await asyncio.wait_for(started.wait(), timeout=1)
        await service.handle_update(_update("/cancel", chat_id=7))
        await service.wait_idle()
        assert not runner.calls and not service._voice_tasks
    finally:
        await service.shutdown()


async def test_document_photo_and_voice_are_downloaded_into_session_workspace(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    api.downloads.update(
        {
            "doc-file": b"document body",
            "photo-file": (
                b"\xff\xd8\xff\xc0\x00\x11\x08\x00\x02\x00\x02"
                b"\x03\x01\x11\x00\x02\x11\x00\x03\x11\x00\xff\xd9"
            ),
            "voice-file": b"OggS" + b"\x00" * 16,
        }
    )
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    payloads = (
        {
            "message_id": 21,
            "chat": {"id": 42},
            "from": {"id": 7},
            "caption": "summarize the report",
            "document": {
                "file_id": "doc-file",
                "file_name": "report.txt",
                "mime_type": "text/plain",
                "file_size": 13,
            },
        },
        {
            "message_id": 22,
            "chat": {"id": 42},
            "from": {"id": 7},
            "photo": [
                {"file_id": "small-photo", "file_size": 2, "width": 10, "height": 10},
                {"file_id": "photo-file", "file_size": 10, "width": 100, "height": 100},
            ],
        },
        {
            "message_id": 23,
            "chat": {"id": 42},
            "from": {"id": 7},
            "voice": {
                "file_id": "voice-file",
                "mime_type": "audio/ogg",
                "file_size": 9,
            },
        },
    )

    for update_id, message in enumerate(payloads, start=100):
        await service.handle_update({"update_id": update_id, "message": message})
        await service.wait_idle()
    await service.shutdown()

    assert len(runner.calls) == 2
    assert "attachments/telegram-21-report.txt" in runner.calls[0][0]
    assert "summarize the report" in runner.calls[0][0]
    assert "document body" in runner.calls[0][0]
    assert "credential-redacted text" in runner.calls[0][0]
    assert "BEGIN XDSH_ATTACHMENT_" in runner.calls[0][0]
    assert "If the current tools cannot decode" in runner.calls[1][0]
    workspace = _config(tmp_path).workspace_root / "chat-42" / "attachments"
    assert (workspace / "telegram-21-report.txt").read_bytes() == b"document body"
    assert (workspace / "telegram-22-photo.jpg").read_bytes().startswith(b"\xff\xd8\xff")
    assert not (workspace / "telegram-23-voice.ogg").exists()
    assert sum("已安全保存" in text for _, text in api.messages) == 2
    assert any("已安全擷取 13 字元文字" in text for _, text in api.messages)


async def test_explicitly_unsupported_multimodal_route_is_rejected_before_download(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    api.downloads["photo-file"] = b"should-not-be-read"
    runner = FakeRunner()
    catalog = FakeModelCatalog(
        ModelProvider("test", ("test-model",)),
        profiles=(ModelProfile(id="test-model", vision=False),),
    )
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=runner,
        models=catalog,
    )
    await service.handle_update(
        {
            "update_id": 241,
            "message": {
                "message_id": 25,
                "chat": {"id": 42},
                "from": {"id": 7},
                "photo": [
                    {
                        "file_id": "photo-file",
                        "file_size": 18,
                        "width": 2,
                        "height": 2,
                    }
                ],
            },
        }
    )
    await service.shutdown()

    assert runner.calls == []
    assert not (tmp_path / "workspaces" / "chat-42" / "attachments").exists()
    assert any("不支援 vision" in text for _, text in api.messages)


async def test_attachment_mime_spoof_is_blocked_before_runner(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    api.downloads["spoofed-photo"] = b"MZ" + b"\x00" * 32
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    update = {
        "update_id": 240,
        "message": {
            "message_id": 24,
            "chat": {"id": 42},
            "from": {"id": 7},
            "document": {
                "file_id": "spoofed-photo",
                "file_name": "photo.jpg",
                "mime_type": "image/jpeg",
                "file_size": 34,
            },
        },
    }

    await service.handle_update(update)
    await service.shutdown()

    assert runner.calls == []
    assert any("安全保存失敗" in text for _, text in api.messages)
    assert not (tmp_path / "workspaces" / "chat-42" / "attachments").exists()


async def test_authenticated_web_command_uses_audit_and_durable_outbox(tmp_path: Path) -> None:
    environment = {"WEB_GATEWAY_TOKEN": "web-secret-value"}
    transport = FakeExternalTransport(
        HttpResponse(
            status=200,
            url="https://docs.example/report",
            headers={"Content-Type": "text/plain"},
            body=b"bounded report",
        )
    )
    audit = InMemoryAuditSink()
    fetcher = SafeWebFetcher(
        UrlPolicy(
            NetworkPolicy(allowed_hosts=("docs.example",)),
            resolver=StaticHostResolver({"docs.example": ("93.184.216.34",)}),
        ),
        transport=transport,
        audit=audit,
        environment=environment,
    )
    delivery = DurableDeliveryLedger(tmp_path / "state")
    api = FakeTelegramApi()
    service = TelegramService(
        _config(tmp_path),
        api=api,
        runner=FakeRunner(),
        delivery=delivery,
        external_clients=ExternalClients(
            web=fetcher,
            web_credential=CredentialRef("WEB_GATEWAY_TOKEN"),
        ),
        external_audit=audit,
    )

    await service.handle_update(_update("/web https://docs.example/report"))
    await service.shutdown()

    assert transport.requests[0].headers["Authorization"] == "Bearer web-secret-value"
    assert any("bounded report" in text for _, text in api.messages)
    assert all("web-secret-value" not in text for _, text in api.messages)
    assert delivery.pending_outbox(42) == ()
    assert audit.events[-1].operation == "web.fetch"
    assert audit.events[-1].outcome == "completed"


def test_environment_config_requires_loopback_gateway_and_hides_token(tmp_path: Path) -> None:
    environment = {
        "XDSH_TELEGRAM_BOT_TOKEN": "secret-independent-token",
        "XDSH_TELEGRAM_ALLOWED_USERS": "7,8",
        "XDSH_LITELLM_BASE_URL": "http://127.0.0.1:4000",
        "XDSH_LITELLM_API_KEY": "placeholder",
        "XDSH_LITELLM_MODEL": "model",
        "XDSH_DEFAULT_LANGUAGE": "pt_BR",
        "XDSH_MODEL_PROVIDER_ALIASES": "volc-coding=doubao-seed-2.0-pro;local-llama=model",
        "XDSH_DSH_RUNTIME_COMMAND": "node /opt/dsh/packaged-bin.js",
        "XDSH_DSH_STREAM_IDLE_TIMEOUT_SECONDS": "720",
        "XDSH_TELEGRAM_PROXY_URL": "http://127.0.0.1:7895",
        "XDSH_TELEGRAM_PROGRESS_INTERVAL_SECONDS": "3.5",
        "XDSH_TELEGRAM_PROGRESS_HEARTBEAT_SECONDS": "20",
        "XDSH_TELEGRAM_MAX_THINKING_CHARS": "12345",
        "XDSH_MAX_PARALLEL_TOOL_CALLS": "3",
        "XDSH_AUTO_COMPACT_THRESHOLD_RATIO": "0.65",
        "XDSH_AUTO_COMPACT_WARNING_RATIO": "0.55",
        "XDSH_AUTO_COMPACT_TARGET_RATIO": "0.45",
        "XDSH_AUTO_COMPACT_RETAIN_RATIO": "0.12",
        "XDSH_AUTO_COMPACT_THRESHOLD_TOKENS": "120000",
        "XDSH_AUTO_COMPACT_MIN_TURNS": "2",
        "XDSH_AUTO_COMPACT_COOLDOWN_TURNS": "3",
        "XDSH_LEARNING_REVIEW_MODEL": "review-model",
        "XDSH_LEARNING_REVIEW_INTERVAL": "7",
        "XDSH_LEARNING_REVIEW_TIMEOUT_SECONDS": "30",
        "XDSH_TIMEZONE": "Asia/Shanghai",
        "XDSH_MAX_BACKGROUND_JOBS": "2",
        "XDSH_JOB_POLL_SECONDS": "7.5",
        "XDSH_GUARD_MAX_MODEL_STEPS": "90",
        "XDSH_GUARD_MAX_TOOL_CALLS": "130",
        "XDSH_GUARD_MAX_REPEATED_TOOL_CALLS": "7",
        "XDSH_GUARD_MAX_CONSECUTIVE_TOOL_ERRORS": "6",
        "XDSH_GUARD_MAX_RETRIES_WITHOUT_PROGRESS": "5",
        "XDSH_GUARD_MAX_TOTAL_TOKENS": "1500000",
        "XDSH_GUARD_STALL_SECONDS": "480",
        "XDSH_GUARD_MAX_RUNTIME_SECONDS": "3600",
        "XDSH_GUARD_WARNING_RATIO": "0.75",
        "XDSH_GUARD_CANCEL_TIMEOUT_SECONDS": "8",
        "XDSH_RATE_LIMIT_MAX_CONCURRENT_REQUESTS": "1",
        "XDSH_RATE_LIMIT_MIN_INTERVAL_SECONDS": "0.5",
        "XDSH_RATE_LIMIT_MAX_RETRIES": "2",
        "XDSH_RATE_LIMIT_BASE_BACKOFF_SECONDS": "2",
        "XDSH_RATE_LIMIT_MAX_BACKOFF_SECONDS": "12",
        "XDSH_RATE_LIMIT_MAX_RETRY_AFTER_SECONDS": "60",
        "XDSH_RATE_LIMIT_QUEUE_TIMEOUT_SECONDS": "90",
        "XDSH_RATE_LIMIT_JITTER_RATIO": "0",
        "XDSH_RATE_LIMIT_ALLOW_FALLBACK": "0",
        "XDSH_STATE_ROOT": str(tmp_path / "state"),
        "XDSH_WORKSPACE_ROOT": str(tmp_path / "workspaces"),
        "XDSH_DSH_HOME": str(tmp_path / "state" / "dsh-home"),
        "XDSH_SETTINGS_PATH": str(tmp_path / "config" / "settings.json"),
    }
    config = TelegramConfig.from_env(environment)
    assert config.provider == "litellm"
    legacy_provider = dict(environment, XDSH_DSH_PROVIDER="litellm-anthropic")
    assert TelegramConfig.from_env(legacy_provider).provider == "litellm"
    custom_provider = dict(environment, XDSH_DSH_PROVIDER="my-provider")
    assert TelegramConfig.from_env(custom_provider).provider == "my-provider"

    assert config.allowed_user_ids == frozenset({7, 8})
    assert config.runtime_command == ("node", "/opt/dsh/packaged-bin.js")
    assert config.litellm_base_url == "http://127.0.0.1:4000"
    assert config.default_language == "pt-BR"
    assert config.settings_path == tmp_path / "config" / "settings.json"
    assert config.model_provider_aliases == (
        ModelProvider("volc-coding", ("doubao-seed-2.0-pro",)),
        ModelProvider("local-llama", ("model",)),
    )
    assert config.proxy_url == "http://127.0.0.1:7895"
    assert config.progress_update_seconds == 3.5
    assert config.progress_heartbeat_seconds == 20.0
    assert config.dsh_cold_start_timeout_seconds == 90.0
    assert config.dsh_cold_start_retries == 1
    assert config.dsh_stream_idle_timeout_seconds == 720.0
    assert config.max_thinking_chars == 12_345
    assert config.max_parallel_tool_calls == 3
    assert config.auto_compact_threshold_ratio == 0.65
    assert config.auto_compact_warning_ratio == 0.55
    assert config.auto_compact_target_ratio == 0.45
    assert config.auto_compact_retain_ratio == 0.12
    assert config.auto_compact_threshold_tokens == 120_000
    assert config.auto_compact_min_turns == 2
    assert config.auto_compact_cooldown_turns == 3
    assert config.learning_review_model == "review-model"
    assert config.learning_review_interval == 7
    assert config.learning_review_timeout_seconds == 30.0
    assert config.scheduler_timezone == "Asia/Shanghai"
    assert config.max_background_jobs == 2
    assert config.job_poll_seconds == 7.5
    assert config.run_guard_policy == RunGuardPolicy(
        max_model_steps=90,
        max_tool_calls=130,
        max_same_tool_calls=7,
        max_consecutive_tool_errors=6,
        max_retries_without_progress=5,
        max_total_tokens=1_500_000,
        stall_timeout_seconds=480,
        max_runtime_seconds=3_600,
        warning_ratio=0.75,
        cancel_timeout_seconds=8,
    )
    assert config.rate_limit_policy.max_concurrent_requests == 1
    assert config.rate_limit_policy.min_interval_seconds == 0.5
    assert config.rate_limit_policy.max_rate_limit_retries == 2
    assert config.rate_limit_policy.base_backoff_seconds == 2
    assert config.rate_limit_policy.max_backoff_seconds == 12
    assert config.rate_limit_policy.max_retry_after_seconds == 60
    assert config.rate_limit_policy.acquire_timeout_seconds == 90
    assert config.rate_limit_policy.jitter_ratio == 0
    assert config.rate_limit_policy.allow_fallback_on_rate_limit is False
    assert "secret-independent-token" not in repr(config)

    for unlimited in ("", "0", "off", "none", "unlimited"):
        no_runtime_limit = dict(environment)
        no_runtime_limit["XDSH_GUARD_MAX_RUNTIME_SECONDS"] = unlimited
        assert (
            TelegramConfig.from_env(no_runtime_limit).run_guard_policy.max_runtime_seconds
            is None
        )

    invalid_interval = dict(environment)
    invalid_interval["XDSH_TELEGRAM_PROGRESS_INTERVAL_SECONDS"] = "0.5"
    with pytest.raises(TelegramConfigurationError, match="progress update"):
        TelegramConfig.from_env(invalid_interval)

    invalid_heartbeat = dict(environment)
    invalid_heartbeat["XDSH_TELEGRAM_PROGRESS_HEARTBEAT_SECONDS"] = "0.5"
    with pytest.raises(TelegramConfigurationError, match="progress heartbeat"):
        TelegramConfig.from_env(invalid_heartbeat)

    invalid_thinking_limit = dict(environment)
    invalid_thinking_limit["XDSH_TELEGRAM_MAX_THINKING_CHARS"] = "999"
    with pytest.raises(TelegramConfigurationError, match="max thinking"):
        TelegramConfig.from_env(invalid_thinking_limit)

    invalid_compaction = dict(environment)
    invalid_compaction["XDSH_AUTO_COMPACT_TARGET_RATIO"] = "0.8"
    with pytest.raises(TelegramConfigurationError, match="target"):
        TelegramConfig.from_env(invalid_compaction)

    invalid_learning_interval = dict(environment)
    invalid_learning_interval["XDSH_LEARNING_REVIEW_INTERVAL"] = "0"
    with pytest.raises(TelegramConfigurationError, match="learning review interval"):
        TelegramConfig.from_env(invalid_learning_interval)

    invalid_guard = dict(environment)
    invalid_guard["XDSH_GUARD_WARNING_RATIO"] = "1"
    with pytest.raises(TelegramConfigurationError, match="task-protection policy"):
        TelegramConfig.from_env(invalid_guard)

    invalid_timezone = dict(environment)
    invalid_timezone["XDSH_TIMEZONE"] = "Mars/Olympus"
    with pytest.raises(TelegramConfigurationError, match="timezone"):
        TelegramConfig.from_env(invalid_timezone)

    invalid_background_limit = dict(environment)
    invalid_background_limit["XDSH_MAX_BACKGROUND_JOBS"] = "4"
    with pytest.raises(TelegramConfigurationError, match="background"):
        TelegramConfig.from_env(invalid_background_limit)

    invalid_parallel_limit = dict(environment)
    invalid_parallel_limit["XDSH_MAX_PARALLEL_TOOL_CALLS"] = "9"
    with pytest.raises(TelegramConfigurationError, match="max_parallel_tool_calls"):
        TelegramConfig.from_env(invalid_parallel_limit)

    invalid_job_poll = dict(environment)
    invalid_job_poll["XDSH_JOB_POLL_SECONDS"] = "0.01"
    with pytest.raises(TelegramConfigurationError, match="job poll"):
        TelegramConfig.from_env(invalid_job_poll)

    invalid_provider_aliases = dict(environment)
    invalid_provider_aliases["XDSH_MODEL_PROVIDER_ALIASES"] = "volc coding=model"
    with pytest.raises(TelegramConfigurationError, match="MODEL_PROVIDER_ALIASES"):
        TelegramConfig.from_env(invalid_provider_aliases)

    invalid_language = dict(environment)
    invalid_language["XDSH_DEFAULT_LANGUAGE"] = "klingon"
    with pytest.raises(TelegramConfigurationError, match="DEFAULT_LANGUAGE"):
        TelegramConfig.from_env(invalid_language)

    environment["XDSH_LITELLM_BASE_URL"] = "http://example.com:4000"
    with pytest.raises(TelegramConfigurationError, match="loopback"):
        TelegramConfig.from_env(environment)

    for unsafe_url in (
        "http://user:secret@127.0.0.1:4000",
        "http://127.0.0.1:4000/other",
        "http://127.0.0.1:4000?target=other",
    ):
        environment["XDSH_LITELLM_BASE_URL"] = unsafe_url
        with pytest.raises(TelegramConfigurationError, match="credential-free"):
            TelegramConfig.from_env(environment)

    environment["XDSH_LITELLM_BASE_URL"] = "http://127.0.0.1:4000"
    environment["XDSH_TELEGRAM_PROXY_URL"] = "http://proxy.example:7895"
    with pytest.raises(TelegramConfigurationError, match="proxy"):
        TelegramConfig.from_env(environment)

    environment["XDSH_TELEGRAM_PROXY_URL"] = "http://127.0.0.1:7895"
    environment["XDSH_TELEGRAM_API_BASE_URL"] = "https://example.com"
    with pytest.raises(TelegramConfigurationError, match="official HTTPS"):
        TelegramConfig.from_env(environment)


@pytest.mark.parametrize("slow_method", ["ack", "menu"])
async def test_language_confirmation_does_not_wait_for_cosmetic_api(
    tmp_path: Path, slow_method: str,
) -> None:
    release = asyncio.Event()

    class SlowApi(FakeTelegramApi):
        async def answer_callback_query(self, callback_query_id: str) -> None:
            if slow_method == "ack":
                await release.wait()

        async def set_commands(
            self, commands: Sequence[TelegramBotCommand], *, chat_id: int | None = None,
        ) -> None:
            if slow_method == "menu":
                await release.wait()
            await super().set_commands(commands, chat_id=chat_id)

    api = SlowApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    task = asyncio.create_task(service.handle_update(_callback("language.select.en")))
    try:
        await asyncio.wait_for(api.message_changed.wait(), timeout=0.25)
        assert api.messages == [(42, "✅ Language changed to English.")]
        assert service._state.load_language(42) == "en"
    finally:
        release.set()
        await task
        await service.wait_idle()
        await service.shutdown()


@pytest.mark.parametrize("command", COMMAND_ORDER)
async def test_every_base_slash_command_responds_without_model_execution(
    tmp_path: Path, command: str,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)
    try:
        await asyncio.wait_for(service.handle_update(_update("/" + command)), timeout=1.0)
        assert api.messages or api.rich_messages or api.documents
        assert not runner.system_prompts
    finally:
        await service.shutdown()


@pytest.mark.parametrize("data", [
    "model.providers", "fallback.off", "reasoning.select.off",
    "thinking.select.off", "session.new", "learn.auto.off",
])
async def test_setting_callbacks_reply_while_ack_is_blocked(tmp_path: Path, data: str) -> None:
    release = asyncio.Event()

    class BlockedAckApi(FakeTelegramApi):
        async def answer_callback_query(self, callback_query_id: str) -> None:
            await release.wait()

    api = BlockedAckApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    task = asyncio.create_task(service.handle_update(_callback(data)))
    try:
        await asyncio.wait_for(api.message_changed.wait(), timeout=0.25)
        assert len(api.messages) == 1
    finally:
        release.set()
        await task
        await service.shutdown()


@pytest.mark.parametrize("command", ["model", "doctor"])
async def test_slow_command_dependency_has_a_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str,
) -> None:
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    cancelled = asyncio.Event()

    async def blocked(_self: object) -> None:
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    if command == "model":
        monkeypatch.setattr(type(service._models), "snapshot", blocked)
    else:
        monkeypatch.setattr(type(service._health_reconciler), "run_once", blocked)
    try:
        await asyncio.wait_for(service.handle_update(_update("/" + command)), timeout=3.0)
        assert api.messages
        assert cancelled.is_set()
    finally:
        await service.shutdown()


async def test_callback_ack_failure_does_not_replay_language(tmp_path: Path) -> None:
    class AckFailureApi(FakeTelegramApi):
        async def answer_callback_query(self, callback_query_id: str) -> None:
            raise TelegramApiError("callback expired")

    api = AckFailureApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    for _ in range(4):
        try:
            await service.handle_update(_callback("language.select.en"))
        except TelegramApiError:
            continue
        break  # A successful handler lets the poller commit this update.
    assert len(api.messages) == 1
    assert service._state.load_language(42) == "en"


async def test_language_menu_coalesces_without_blocking_next_selection(tmp_path: Path) -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    class SlowMenuApi(FakeTelegramApi):
        calls = 0

        async def set_commands(
            self, commands: Sequence[TelegramBotCommand], *, chat_id: int | None = None,
        ) -> None:
            self.calls += 1
            if self.calls == 1:
                started.set()
                await release.wait()
            await super().set_commands(commands, chat_id=chat_id)

    api = SlowMenuApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    try:
        await service.handle_update(_callback("language.select.en"))
        await asyncio.wait_for(started.wait(), timeout=1)
        await service.handle_update(_callback("language.select.zh-CN"))
        assert len(api.messages) == 2
        assert len(service._menu_refreshes) == 1
    finally:
        release.set()
        await service.wait_idle()
        await service.shutdown()
    assert api.calls == 2
    assert api.scoped_commands[42] == DEFAULT_COMMAND_CATALOG.telegram_commands("zh-CN")


async def test_poll_commits_callback_despite_expired_ack(tmp_path: Path) -> None:
    class ReplayApi(FakeTelegramApi):
        polls = 0

        async def answer_callback_query(self, callback_query_id: str) -> None:
            raise TelegramApiError("callback expired")

        async def get_updates(
            self, *, offset: int | None, timeout_seconds: int
        ) -> tuple[Mapping[str, object], ...]:
            self.polls += 1
            if offset == 12 or self.polls >= 4:
                service.request_stop()
                return ()
            return (_callback("language.select.en"),)

    class FastService(TelegramService):
        async def _wait_or_stop(self, seconds: float) -> None:
            await asyncio.sleep(0)

    api = ReplayApi()
    service = FastService(_config(tmp_path), api=api, runner=FakeRunner())
    await service.serve_forever()
    await service.shutdown()
    assert len(api.messages) == 1
    assert service._state.load_offset() == 12
    assert api.polls == 2


async def test_language_selector_persists_scopes_menu_and_guides_model_output(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("/language"))
    assert api.messages[-1][1].startswith("🌐 語言")
    markup = api.keyboards[-1][2]
    assert sum(len(row) for row in markup.rows) == 13
    assert _button(markup, "English").callback_data == "language.select.en"

    await service.handle_update(_callback("language.select.en"))
    assert service._state.load_language(42) == "en"
    assert api.messages[-1][1] == "✅ Language changed to English."
    assert len(api.scoped_commands[42]) == 40
    language_command = next(
        item for item in api.scoped_commands[42] if item.command == "language"
    )
    assert language_command.description == "Choose interface and response language"

    await service.handle_update(_update("/help"))
    assert api.messages[-1][1].startswith("📚 XDSH command guide")
    assert "/language" in api.messages[-1][1]

    await service.handle_update(_update("hello"))
    await service.wait_idle()
    assert runner.system_prompts
    assert "Respond in English unless the user explicitly requests" in (
        runner.system_prompts[-1] or ""
    )

    reloaded_api = FakeTelegramApi()
    reloaded = TelegramService(_config(tmp_path), api=reloaded_api, runner=FakeRunner())
    await reloaded.handle_update(_update("/start"))
    assert reloaded_api.messages[-1][1].startswith("👋 XDSH is connected")


async def test_icon_selector_persists_four_modes_and_guides_progress(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())

    await service.handle_update(_update("/icon"))
    markup = api.keyboards[-1][2]
    assert _button(markup, "激進").callback_data == "icon.select.aggressive"
    assert _button(markup, "LLM 自由注入").callback_data == "icon.select.llm"

    await service.handle_update(_callback("icon.select.aggressive"))
    assert service._state.load_icon_intensity(42) == "aggressive"
    assert "激進" in api.messages[-1][1]

    from xdsh.telegram.render import ProgressRenderer

    renderer = ProgressRenderer(icon_intensity="aggressive")
    renderer.accept(TextEvent(session_id="session", text="A useful progress excerpt."))
    rendered = renderer.render(final=False, elapsed_seconds=1) or ""
    assert "💬 A useful progress excerpt." in rendered


async def test_limits_selector_persists_per_chat_and_restores_caps(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    await service.handle_update(_update("/limits"))
    assert _button(api.keyboards[-1][2], "無資源上限").callback_data == "limits.select.off"
    await service.handle_update(_callback("limits.select.off"))
    policy = service._chat_guard_policy(42)
    assert policy.max_total_tokens is None
    assert policy.max_runtime_seconds is None
    assert policy.stall_timeout_seconds == 600
    assert service._chat_guard_policy(43).max_total_tokens == 2_000_000
    reloaded = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    assert reloaded._chat_guard_policy(42).max_total_tokens is None
    await reloaded.handle_update(_update("/limits on"))
    assert reloaded._chat_guard_policy(42).max_total_tokens == 2_000_000
    await reloaded.handle_update(_update("/limits invalid"))
    assert reloaded._state.load_resource_limits(42) == "on"


async def test_process_selector_persists_and_updates_origin_card(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    await service.handle_update(_update("/process"))
    assert _button(api.keyboards[-1][2], "全部過程").callback_data == "process.select.all"
    count = len(api.messages)
    await service.handle_update({"callback_query": {
        "id": "process-1", "from": {"id": 7},
        "message": {"message_id": api._next_message_id - 1, "chat": {"id": 42}},
        "data": "process.select.all",
    }})
    assert service._state.load_process_mode(42) == "all"
    assert len(api.messages) == count
    reloaded = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    assert reloaded._process_mode(42) == "all"
    assert reloaded._process_mode(43) == "key"


async def test_process_rotation_service_uses_new_card_and_keeps_final_path(tmp_path: Path) -> None:
    from xdsh.telegram.service import _TurnProgress

    class RotatingApi(FakeTelegramApi):
        def __init__(self) -> None:
            super().__init__()
            self.deleted: list[int] = []

        async def send_silent_message(self, chat_id: int, text: str) -> int:
            return await self.send_message(chat_id, text)

        async def delete_message(self, chat_id: int, message_id: int) -> None:
            self.deleted.append(message_id)

    api = RotatingApi()
    old = await api.send_message(42, "old progress")
    now = [100.0]
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner(),
                              clock=lambda: now[0])
    progress = _TurnProgress(session_id="s", cwd=tmp_path, model="test-model",
                            effective_model="test-model", fallback_model=None,
                            reasoning_effort="off", show_thinking=False,
                            language="en", resume_context=None, started_at=0,
                            turn_id="synthetic", message_id=old)
    # Match production ownership: never delete a prior task's final card.
    progress.process_updates.claim_card(old)
    progress.process_updates.enqueue("Confirmed a key finding.")
    progress.live.show_output_excerpts = False
    progress.live.accept(ToolStartEvent(session_id="s", call_id="a", name="read"))
    await service._refresh_progress(42, progress, force=True)
    assert api.deleted == [old]
    assert progress.message_id != old
    assert any("Confirmed a key finding" in text for _, text in api.messages)
    assert any(
        entry[1] == progress.message_id
        for entry in api.edits
    )
    before = len(api.messages)
    progress.process_updates.enqueue("Do not send after final")
    progress.live.accept(FinishEvent(session_id="s", reason="completed"))
    await service._refresh_progress(42, progress, force=True, final=True)
    assert len(api.messages) == before


@pytest.mark.parametrize("locale", _LOCALES)
async def test_session_selector_pages_without_switching_active_session(
    tmp_path: Path, locale: str,
) -> None:
    from xdsh.core.settings_i18n import settings_text

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    service._state.save_language(42, locale)
    for index in range(24):
        service._sessions.create(42, f"page-session-{index}")
    before = service._sessions.current(42)
    await service.handle_update(_update("/session"))
    assert "3/3" in api.keyboards[-1][1]
    await service.handle_update(_callback("session.page.0"))
    assert "1/3" in api.keyboards[-1][1]
    buttons = [button for row in api.keyboards[-1][2].rows for button in row]
    assert sum(button.callback_data.startswith("session.switch.") for button in buttons) == 10
    assert len(buttons) <= 14
    assert settings_text(locale, "clear_sessions") in _button(
        api.keyboards[-1][2], settings_text(locale, "clear_sessions"),
    ).text
    assert settings_text(locale, "reasoning") in api.keyboards[-1][1]
    assert service._sessions.current(42) == before
    await service.handle_update(_callback("session.page.999"))
    assert "3/3" in api.keyboards[-1][1]
    await service.shutdown()


@pytest.mark.parametrize("locale", _LOCALES)
async def test_session_clear_confirmation_uses_selected_language(
    tmp_path: Path, locale: str,
) -> None:
    from xdsh.core.session_i18n import session_text

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    service._state.save_language(42, locale)
    service._sessions.create(42, "second")
    await service.handle_update(_update("/session clear-all"))
    assert api.keyboards[-1][1] == session_text(locale, "clear_prompt", count=2)
    buttons = [b for row in api.keyboards[-1][2].rows for b in row]
    confirm = next(b for b in buttons if b.callback_data.startswith("session.clear-confirm."))
    assert len(service._sessions.list_sessions(42)) == 2
    await service.handle_update(_callback(confirm.callback_data))
    fresh = service._sessions.current(42)
    assert len(service._sessions.list_sessions(42)) == 1
    assert api.messages[-1][1] == session_text(locale, "cleared", id=fresh.key)
    count = len(api.messages)
    await service.handle_update(_callback(confirm.callback_data, callback_id="repeat"))
    assert len(api.messages) == count
    assert service._sessions.current(42) == fresh
    await service.shutdown()


@pytest.mark.parametrize("locale", _LOCALES)
async def test_new_and_switch_session_confirmations_are_localized(
    tmp_path: Path, locale: str,
) -> None:
    from xdsh.core.session_i18n import session_text, validate_session_catalog
    from xdsh.core.settings_i18n import settings_text

    validate_session_catalog()
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    service._state.save_language(42, locale)
    original = service._sessions.current(42)
    await service.handle_update(_update("/session new custom-name"))
    created = service._sessions.current(42)
    assert created.key != original.key
    assert api.messages[-1][1].startswith(session_text(
        locale, "created", name=created.name, id=created.key,
    ))
    assert "\n\n" in api.messages[-1][1]
    assert settings_text(locale, "reasoning") in api.messages[-1][1]
    await service.handle_update(_callback("session.switch." + original.key))
    assert service._sessions.current(42) == original
    assert api.messages[-1][1].startswith(session_text(
        locale, "switched", name=original.name, id=original.key,
    ))
    assert len(api.messages) == 2
    await service.shutdown()


@pytest.mark.parametrize("locale", _LOCALES)
async def test_session_input_errors_are_localized_without_state_changes(
    tmp_path: Path, locale: str,
) -> None:
    from xdsh.core.session_i18n import session_text

    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())
    service._state.save_language(42, locale)
    original = service._sessions.current(42)
    await service._handle_new(42, original.name)
    assert api.messages[-1][1] == session_text(locale, "error.duplicate")
    await service._handle_new(42, "x" * 49)
    assert api.messages[-1][1] == session_text(locale, "error.name")
    await service._switch_session(42, "unknown-session")
    assert api.messages[-1][1] == session_text(locale, "error.missing")
    service._sessions.max_sessions = 1
    await service._handle_new(42, "another")
    assert api.messages[-1][1] == session_text(locale, "error.limit", limit=1)
    assert service._sessions.current(42) == original
    assert len(service._sessions.list_sessions(42)) == 1
    await service.shutdown()


def test_language_policy_is_scoped_to_chat_and_survives_reload(tmp_path: Path) -> None:
    service = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=FakeRunner())
    service._state.save_language(42, "en")
    service._state.save_language(43, "ja")
    assert "Selected response language: en (English)" in service._system_prompt(42)
    assert "Selected response language: ja (日本語)" in service._system_prompt(43)
    service._state.save_language(42, "zh-CN")
    assert "Selected response language: zh-CN (简体中文)" in service._system_prompt(42)
    assert "Selected response language: ja (日本語)" in service._system_prompt(43)
    reloaded = TelegramService(_config(tmp_path), api=FakeTelegramApi(), runner=FakeRunner())
    assert reloaded._system_prompt(43) == service._system_prompt(43)


async def test_bot_api_uses_only_the_explicit_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    opener = FakeOpener()
    captured_proxies: list[dict[str, str]] = []

    def fake_proxy_handler(proxies: dict[str, str]) -> object:
        captured_proxies.append(proxies)
        return object()

    def fake_build_opener(*_handlers: object) -> FakeOpener:
        return opener

    monkeypatch.setattr("xdsh.telegram.api.ProxyHandler", fake_proxy_handler)
    monkeypatch.setattr("xdsh.telegram.api.build_opener", fake_build_opener)
    api = TelegramBotApi(
        "independent-token",
        proxy_url="http://127.0.0.1:7895",
    )

    await api.get_me()
    await api.set_commands(TELEGRAM_BOT_COMMANDS)
    keyboard = InlineKeyboardMarkup(
        rows=((InlineKeyboardButton(text="Select", callback_data="model.providers"),),)
    )
    message_id = await api.send_message(42, "Choose", reply_markup=keyboard)
    await api.edit_message(42, message_id, "Updated", reply_markup=keyboard)
    await api.send_markdown(42, "# Heading\n\n**bold** <unsafe>")
    await api.send_document(42, "session-export.md", b"# Export\n")
    await api.answer_callback_query("callback-1")

    assert captured_proxies[0] == {
        "http": "http://127.0.0.1:7895",
        "https": "http://127.0.0.1:7895",
    }
    assert opener.requests[0].full_url.endswith("/botindependent-token/getMe")
    assert opener.requests[3].full_url.endswith("/editMessageText")
    edit_payload_bytes = opener.requests[3].data
    assert isinstance(edit_payload_bytes, bytes)
    edit_payload = json.loads(edit_payload_bytes)
    assert edit_payload["message_id"] == message_id
    assert edit_payload["reply_markup"] == keyboard.as_payload()
    command_payload = opener.requests[1].data
    assert isinstance(command_payload, bytes)
    assert json.loads(command_payload) == {
        "commands": [
            {
                "command": command.command,
                "description": command.description,
            }
            for command in TELEGRAM_BOT_COMMANDS
        ]
    }
    message_payload = opener.requests[2].data
    edit_payload = opener.requests[3].data
    rich_payload = opener.requests[4].data
    document_payload = opener.requests[5].data
    callback_payload = opener.requests[6].data
    assert isinstance(message_payload, bytes)
    assert isinstance(edit_payload, bytes)
    assert isinstance(rich_payload, bytes)
    assert isinstance(document_payload, bytes)
    assert isinstance(callback_payload, bytes)
    assert json.loads(message_payload)["reply_markup"] == {
        "inline_keyboard": [[{"text": "Select", "callback_data": "model.providers"}]]
    }
    assert json.loads(edit_payload) == {
        "chat_id": 42,
        "message_id": 1,
        "text": "Updated",
        "link_preview_options": {"is_disabled": True},
        "reply_markup": keyboard.as_payload(),
    }
    assert json.loads(rich_payload) == {
        "chat_id": 42,
        "text": "<b>Heading</b>\n<b>bold</b> &lt;unsafe&gt;",
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }
    assert opener.requests[5].full_url.endswith("/sendDocument")
    assert b'name="chat_id"' in document_payload
    assert b'filename="session-export.md"' in document_payload
    assert b"# Export" in document_payload
    assert json.loads(callback_payload) == {"callback_query_id": "callback-1"}


async def test_bot_api_scopes_localized_commands_to_one_chat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opener = FakeOpener()

    monkeypatch.setattr("xdsh.telegram.api.ProxyHandler", lambda _proxies: object())
    monkeypatch.setattr("xdsh.telegram.api.build_opener", lambda *_handlers: opener)
    api = TelegramBotApi("independent-token")
    commands = (
        TelegramBotCommand(command="language", description="Choose language"),
    )

    await api.set_commands(commands, chat_id=-42)

    payload = opener.requests[0].data
    assert isinstance(payload, bytes)
    assert json.loads(payload) == {
        "commands": [{"command": "language", "description": "Choose language"}],
        "scope": {"type": "chat", "chat_id": -42},
    }

    with pytest.raises(ValueError, match="non-zero"):
        await api.set_commands(commands, chat_id=0)


async def test_bot_api_redacts_outbound_json_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opener = FakeOpener()
    monkeypatch.setattr("xdsh.telegram.api.ProxyHandler", lambda _proxies: object())
    monkeypatch.setattr("xdsh.telegram.api.build_opener", lambda *_handlers: opener)
    api = TelegramBotApi("independent-token")

    await api.send_message(42, '{"api_key":"json-secret"}')
    await api.edit_message(42, 1, '{"access_token":"another-secret"}')
    await api.send_markdown(42, '{"password":"third-secret"}')

    payloads = [json.loads(cast(bytes, request.data)) for request in opener.requests]
    assert payloads[0]["text"] == '{"api_key":"[REDACTED]"}'
    assert payloads[1]["text"] == '{"access_token":"[REDACTED]"}'
    assert payloads[2]["text"] == '{"password":"[REDACTED]"}'
    assert payloads[2]["parse_mode"] == "HTML"


async def test_service_outbound_seam_redacts_plain_and_markdown_messages(
    tmp_path: Path,
) -> None:
    api = FakeTelegramApi()
    service = TelegramService(_config(tmp_path), api=api, runner=FakeRunner())

    await service._send(42, '{"token":"plain-secret"}')
    await service._send_markdown(42, '{"api_key":"markdown-secret"}')

    assert api.messages == [(42, '{"token":"[REDACTED]"}')]
    assert api.rich_messages == [(42, '{"api_key":"[REDACTED]"}')]


async def test_bot_api_preserves_typed_429_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    class RateLimitedOpener(FakeOpener):
        def open(self, request: Request, timeout: float) -> FakeHttpResponse:
            del timeout
            self.requests.append(request)
            headers = Message()
            headers["Retry-After"] = "7"
            raise HTTPError(request.full_url, 429, "Too Many Requests", headers, None)

    opener = RateLimitedOpener()
    monkeypatch.setattr("xdsh.telegram.api.ProxyHandler", lambda _proxies: object())
    monkeypatch.setattr("xdsh.telegram.api.build_opener", lambda *_handlers: opener)
    api = TelegramBotApi("independent-token")

    with pytest.raises(TelegramApiError) as caught:
        await api.get_me()

    assert caught.value.status_code == 429
    assert caught.value.retry_after_seconds == 7.0


async def test_bot_api_resolves_and_bounded_downloads_an_attachment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Response(FakeHttpResponse):
        def __init__(self, payload: bytes, headers: Mapping[str, str] | None = None) -> None:
            self.payload = payload
            self.headers = headers or {}

        def read(self, size: int = -1) -> bytes:
            return self.payload if size < 0 else self.payload[:size]

    class DownloadOpener(FakeOpener):
        def open(self, request: Request, timeout: float) -> Response:
            del timeout
            self.requests.append(request)
            if request.full_url.endswith("/getFile"):
                return Response(
                    b'{"ok":true,"result":{"file_path":"documents/report.txt","file_size":4}}'
                )
            return Response(b"data", {"Content-Length": "4"})

    opener = DownloadOpener()
    captured_proxies: list[dict[str, str]] = []

    def fake_proxy_handler(proxies: dict[str, str]) -> object:
        captured_proxies.append(proxies)
        return object()

    monkeypatch.setattr("xdsh.telegram.api.ProxyHandler", fake_proxy_handler)
    monkeypatch.setattr("xdsh.telegram.api.build_opener", lambda *_handlers: opener)
    api = TelegramBotApi(
        "independent-token",
        proxy_url="http://127.0.0.1:7895",
    )

    content = await api.download_file("telegram-file-id", max_bytes=100)

    assert content == b"data"
    assert len(opener.requests) == 2
    assert opener.requests[0].full_url.endswith("/getFile")
    assert opener.requests[1].full_url.endswith("/file/botindependent-token/documents/report.txt")
    assert captured_proxies == [
        {"http": "http://127.0.0.1:7895", "https": "http://127.0.0.1:7895"},
        {"http": "http://127.0.0.1:7895", "https": "http://127.0.0.1:7895"},
    ]


async def test_rich_markdown_rejection_falls_back_to_original_plain_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opener = RejectRichOpener()

    monkeypatch.setattr("xdsh.telegram.api.ProxyHandler", lambda proxies: object())
    monkeypatch.setattr("xdsh.telegram.api.build_opener", lambda *_handlers: opener)
    api = TelegramBotApi("independent-token")

    source = "# Heading\n\n**bold** <literal>"
    await api.send_markdown(42, source)

    assert [request.full_url.rsplit("/", maxsplit=1)[-1] for request in opener.requests] == [
        "sendMessage",
        "sendMessage",
    ]
    rich_payload = opener.requests[0].data
    plain_payload = opener.requests[1].data
    assert isinstance(rich_payload, bytes)
    assert isinstance(plain_payload, bytes)
    assert json.loads(rich_payload)["text"] == "<b>Heading</b>\n<b>bold</b> &lt;literal&gt;"
    assert json.loads(plain_payload)["text"] == source


def test_telegram_bot_commands_reject_names_outside_native_menu_grammar() -> None:
    with pytest.raises(ValueError, match="lowercase"):
        TelegramBotCommand(command="dsh-command", description="invalid")


def test_offset_heartbeat_and_message_chunks_are_bounded(tmp_path: Path) -> None:
    state = TelegramState(tmp_path / "state")
    state.prepare()
    state.save_offset(123)
    state.touch_heartbeat(now=1_000.0)

    chunks = split_text("甲" * (TELEGRAM_TEXT_CHUNK + 50))
    renderer = TurnRenderer(max_answer_chars=1_000)
    renderer.accept(TextEvent(session_id="session", text="乙" * 1_200))
    renderer.accept(FinishEvent(session_id="session", reason="completed"))
    state.save_model(42, "model-with/slash")
    state.save_language(42, "zh_hant")

    assert state.load_offset() == 123
    assert state.heartbeat_age(now=1_010.0) == 10.0
    assert state.offset_path.stat().st_mode & 0o777 == 0o600
    assert state.load_model(42) == "model-with/slash"
    assert state.load_language(42) == "zh-TW"
    assert (state.models_root / "42.model").stat().st_mode & 0o777 == 0o600
    assert (state.languages_root / "42.language").stat().st_mode & 0o777 == 0o600
    assert state.heartbeat_path.stat().st_mode & 0o777 == 0o600
    assert all(len(chunk) <= TELEGRAM_TEXT_CHUNK for chunk in chunks)
    assert all(
        len(chunk) <= TELEGRAM_RICH_TEXT_CHUNK
        for chunk in renderer.answer_chunks(limit=TELEGRAM_RICH_TEXT_CHUNK)
    )
    assert "截斷" in renderer.answer_chunks()[-1]


def test_opt_in_thinking_is_separate_bounded_and_credential_redacted() -> None:
    hidden = TurnRenderer(max_answer_chars=1_000)
    hidden.accept(ReasoningEvent(session_id="session", text="private"))
    assert hidden.thinking_chunks() == ()

    visible = TurnRenderer(
        max_answer_chars=1_000,
        show_reasoning=True,
        max_reasoning_chars=40,
    )
    visible.accept(
        ReasoningEvent(
            session_id="session",
            text="API_KEY=super-secret-value " + "甲" * 100,
        )
    )

    chunks = visible.thinking_chunks(limit=80)

    assert chunks[0].startswith("### 🧠 Thinking")
    assert all(len(chunk) <= 80 for chunk in chunks)
    assert "API_KEY=***" in "".join(chunks)
    assert "super-secret-value" not in "".join(chunks)
    assert "Thinking 已在 40 字元處截斷" in "".join(chunks)


@pytest.mark.asyncio
async def test_empty_completed_answer_is_automatically_continued(
    tmp_path: Path,
) -> None:
    class EmptyThenAnswerRunner(FakeRunner):
        def run(
            self,
            task: str,
            *,
            session_id: str,
            cwd: Path,
            **kwargs: object,
        ) -> AsyncIterator[RunnerEventT]:
            self.calls.append((task, session_id, cwd))

            async def events() -> AsyncIterator[RunnerEventT]:
                if len(self.calls) == 1:
                    yield ReasoningEvent(
                        session_id=session_id,
                        text="thinking only",
                    )
                    yield FinishEvent(
                        session_id=session_id,
                        reason="completed",
                    )
                else:
                    yield TextEvent(
                        session_id=session_id,
                        text="final answer",
                    )
                    yield FinishEvent(
                        session_id=session_id,
                        reason="completed",
                        final_text="final answer",
                    )

            return events()

    api = FakeTelegramApi()
    runner = EmptyThenAnswerRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("do task"))
    await service.wait_idle()

    assert len(runner.calls) == 2
    delivered = [text for _, text in [*api.messages, *api.rich_messages]]
    assert any("final answer" in text for text in delivered)
    assert not any("未返回可顯示" in text for text in delivered)
    await service.shutdown()


@pytest.mark.asyncio
async def test_incomplete_todo_plan_is_automatically_continued(
    tmp_path: Path,
) -> None:
    class IncompletePlanRunner(FakeRunner):
        def run(
            self,
            task: str,
            *,
            session_id: str,
            cwd: Path,
            **kwargs: object,
        ) -> AsyncIterator[RunnerEventT]:
            self.calls.append((task, session_id, cwd))

            async def events() -> AsyncIterator[RunnerEventT]:
                if len(self.calls) == 1:
                    yield TodoEvent(
                        session_id=session_id,
                        items=(
                            TodoItem(content="implement", status="pending"),
                            TodoItem(content="test", status="pending"),
                        ),
                    )
                    yield TextEvent(
                        session_id=session_id,
                        text="I will implement it next.",
                    )
                    yield FinishEvent(
                        session_id=session_id,
                        reason="completed",
                    )
                else:
                    yield TodoEvent(
                        session_id=session_id,
                        items=(
                            TodoItem(content="implement", status="completed"),
                            TodoItem(content="test", status="completed"),
                        ),
                    )
                    yield TextEvent(
                        session_id=session_id,
                        text="implemented and tested",
                    )
                    yield FinishEvent(
                        session_id=session_id,
                        reason="completed",
                        final_text="implemented and tested",
                    )

            return events()

    api = FakeTelegramApi()
    runner = IncompletePlanRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("do the plan"))
    await service.wait_idle()

    assert len(runner.calls) == 2
    assert "計畫尚未完成" in runner.calls[1][0] or "计划尚未完成" in runner.calls[1][0]
    delivered = [text for _, text in [*api.messages, *api.rich_messages]]
    assert any("implemented and tested" in text for text in delivered)
    assert not any(
        "任務已結束" in text or "任务已结束" in text for text in delivered
    )
    await service.shutdown()


@pytest.mark.asyncio
async def test_incomplete_plan_continues_when_tools_make_progress(
    tmp_path: Path,
) -> None:
    class ToolProgressRunner(FakeRunner):
        def run(
            self,
            task: str,
            *,
            session_id: str,
            cwd: Path,
            **kwargs: object,
        ) -> AsyncIterator[RunnerEventT]:
            self.calls.append((task, session_id, cwd))
            call = len(self.calls)

            async def events() -> AsyncIterator[RunnerEventT]:
                if call < 3:
                    yield TodoEvent(
                        session_id=session_id,
                        items=(
                            TodoItem(content="implement", status="pending"),
                            TodoItem(content="test", status="pending"),
                        ),
                    )
                    yield ToolStartEvent(
                        session_id=session_id,
                        call_id=f"call-{call}",
                        name="bash",
                    )
                    yield TextEvent(
                        session_id=session_id,
                        text=f"working {call}",
                    )
                    yield FinishEvent(
                        session_id=session_id,
                        reason="completed",
                    )
                else:
                    yield TodoEvent(
                        session_id=session_id,
                        items=(
                            TodoItem(content="implement", status="completed"),
                            TodoItem(content="test", status="completed"),
                        ),
                    )
                    yield TextEvent(
                        session_id=session_id,
                        text="finished",
                    )
                    yield FinishEvent(
                        session_id=session_id,
                        reason="completed",
                        final_text="finished",
                    )

            return events()

    api = FakeTelegramApi()
    runner = ToolProgressRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    await service.handle_update(_update("do the plan"))
    await service.wait_idle()

    assert len(runner.calls) == 3
    delivered = [text for _, text in [*api.messages, *api.rich_messages]]
    assert any("finished" in text for text in delivered)
    await service.shutdown()


async def test_four_rapid_video_messages_become_one_batched_task(tmp_path: Path) -> None:
    api = FakeTelegramApi()
    mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
    payloads = []
    for index in range(4):
        file_id = f"video-{index}"
        api.downloads[file_id] = mp4
        payloads.append({
            "message_id": 40 + index,
            "chat": {"id": 42},
            "from": {"id": 7},
            "caption": "analyze this segment",
            "media_group_id": "group-1",
            "video": {
                "file_id": file_id,
                "mime_type": "video/mp4",
                "file_size": len(mp4),
            },
        })
    runner = FakeRunner()
    service = TelegramService(_config(tmp_path), api=api, runner=runner)

    for update_id, message in enumerate(payloads, start=500):
        await service.handle_update({"update_id": update_id, "message": message})
    await service.wait_idle()
    await service.shutdown()

    assert len(runner.calls) == 1
    prompt = runner.calls[0][0]
    assert "4 Telegram attachments in one burst" in prompt
    assert prompt.count("analyze this segment") == 4
    assert sum("合併為 1" in text for _, text in api.messages) == 1
