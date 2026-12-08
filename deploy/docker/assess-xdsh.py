"""Credential-safe, production-isomorphic XDSH capability assessment."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from xdsh.core.errors import SessionBusyError
from xdsh.core.events import (
    ErrorEvent,
    FinishEvent,
    GuardAction,
    GuardEvent,
    GuardReason,
    ReasoningEvent,
    RetryEvent,
    RunnerEventT,
    TodoEvent,
    ToolResultEvent,
    ToolStartEvent,
    UsageEvent,
)
from xdsh.core.fallback import FallbackRunner
from xdsh.core.models import LiteLlmModelCatalog
from xdsh.core.product_control import ProductSessionControl, TurnUsage
from xdsh.core.run_guard import GuardedRunner, RunGuardPolicy
from xdsh.core.runner import AgentRunner, ReasoningEffort
from xdsh.runners.dsh import DshRunner, DshRunnerConfig
from xdsh.telegram.api import InlineKeyboardMarkup, TelegramBotCommand
from xdsh.telegram.config import TelegramConfig
from xdsh.telegram.service import TelegramService

_RUNTIME_COMMAND = (
    "/usr/local/bin/node",
    "/opt/xdsh/runtime/node_modules/@deepseek-ai/"
    "dsh/lib/bin.js",
)
_SUCCESS = frozenset({"completed", "complete", "success", "succeeded"})
_Case = Callable[[], Awaitable[dict[str, object]]]


@dataclass(slots=True)
class AssessmentReport:
    suite: str
    only_case: str | None = None
    cases: list[dict[str, object]] = field(default_factory=list)

    async def run_case(self, name: str, case: _Case) -> None:
        if self.only_case is not None and name != self.only_case:
            return
        started = time.monotonic()
        try:
            details = await case()
        except BaseException as error:
            self.cases.append(
                {
                    "name": name,
                    "status": "failed",
                    "elapsed_seconds": round(time.monotonic() - started, 3),
                    "error_type": type(error).__name__,
                }
            )
            return
        status = cast(str, details.pop("status", "passed"))
        self.cases.append(
            {
                "name": name,
                "status": status,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                **details,
            }
        )

    def as_dict(self) -> dict[str, object]:
        failed = sum(case["status"] == "failed" for case in self.cases)
        findings = sum(case["status"] == "finding" for case in self.cases)
        return {
            "suite": self.suite,
            "status": "failed" if failed else ("passed_with_findings" if findings else "passed"),
            "cases": self.cases,
            "counts": {
                "total": len(self.cases),
                "passed": len(self.cases) - failed - findings,
                "findings": findings,
                "failed": failed,
            },
        }


class CaptureTelegramApi:
    def __init__(self) -> None:
        self.messages: list[str] = []
        self.edits: list[str] = []
        self.rich_messages: list[str] = []
        self.actions = 0
        self._indexes: dict[int, int] = {}
        self._next_id = 1

    async def get_me(self) -> None:
        return None

    async def set_commands(
        self,
        commands: Sequence[TelegramBotCommand],
        *,
        chat_id: int | None = None,
    ) -> None:
        del commands, chat_id

    async def get_updates(
        self,
        *,
        offset: int | None,
        timeout_seconds: int,
    ) -> tuple[Mapping[str, object], ...]:
        del offset, timeout_seconds
        return ()

    async def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> int:
        del chat_id, reply_markup
        message_id = self._next_id
        self._next_id += 1
        self._indexes[message_id] = len(self.messages)
        self.messages.append(text)
        return message_id

    async def edit_message(self, chat_id: int, message_id: int, text: str) -> None:
        del chat_id
        self.edits.append(text)
        self.messages[self._indexes[message_id]] = text

    async def send_markdown(self, chat_id: int, text: str) -> None:
        del chat_id
        self.rich_messages.append(text)

    async def send_document(self, chat_id: int, filename: str, content: bytes) -> None:
        del chat_id, filename, content

    async def send_chat_action(self, chat_id: int, action: str) -> None:
        del chat_id, action
        self.actions += 1

    async def answer_callback_query(self, callback_query_id: str) -> None:
        del callback_query_id


def _new_runner(
    root: Path,
    model: str,
    *,
    policy: RunGuardPolicy | None = None,
    request_timeout_seconds: float = 60.0,
) -> GuardedRunner:
    return GuardedRunner(
        FallbackRunner(
            DshRunner(
                DshRunnerConfig(
                    dsh_home=root,
                    model=model,
                    runtime_command=_RUNTIME_COMMAND,
                    request_timeout_seconds=request_timeout_seconds,
                )
            )
        ),
        policy=policy,
    )


async def _collect(stream: AsyncIterator[RunnerEventT]) -> tuple[RunnerEventT, ...]:
    return tuple([event async for event in stream])


async def _turn(
    runner: AgentRunner,
    prompt: str,
    *,
    session_id: str,
    cwd: Path,
    model: str,
    reasoning_effort: ReasoningEffort = "off",
    fallback: str | None = None,
    resume_context: str | None = None,
    timeout: float = 90.0,
) -> tuple[RunnerEventT, ...]:
    try:
        return await asyncio.wait_for(
            _collect(
                runner.run(
                    prompt,
                    session_id=session_id,
                    cwd=cwd,
                    model=model,
                    reasoning_effort=reasoning_effort,
                    fallback=fallback,
                    resume_context=resume_context,
                )
            ),
            timeout=timeout,
        )
    except (TimeoutError, asyncio.TimeoutError):
        await runner.cancel(session_id)
        raise


def _final_text(events: Sequence[RunnerEventT]) -> str:
    finishes = [event for event in events if isinstance(event, FinishEvent)]
    return finishes[-1].final_text if finishes else ""


def _assert_completed(events: Sequence[RunnerEventT], marker: str) -> None:
    finishes = [event for event in events if isinstance(event, FinishEvent)]
    assert len(finishes) == 1
    assert not finishes[0].cancelled
    assert finishes[0].reason.casefold() in _SUCCESS
    assert marker in finishes[0].final_text


def _completed_with_marker(events: Sequence[RunnerEventT], marker: str) -> bool:
    finishes = [event for event in events if isinstance(event, FinishEvent)]
    return (
        len(finishes) == 1
        and not finishes[0].cancelled
        and finishes[0].reason.casefold() in _SUCCESS
        and marker in finishes[0].final_text
    )


def _event_summary(events: Sequence[RunnerEventT]) -> dict[str, object]:
    counts = Counter(event.kind.value for event in events)
    tools = sorted(
        {event.name for event in events if isinstance(event, ToolStartEvent)}
    )
    usage = [event for event in events if isinstance(event, UsageEvent)]
    return {
        "events": dict(sorted(counts.items())),
        "model_steps": len(usage),
        "tokens": sum(event.total_tokens for event in usage),
        "tools": tools,
        "tool_errors": sum(
            isinstance(event, ToolResultEvent) and event.is_error for event in events
        ),
        "tool_result_categories": sorted(
            {
                category
                for event in events
                if isinstance(event, ToolResultEvent)
                for category in _classify_tool_result(event.content)
            }
        ),
        "reasoning_characters": sum(
            len(event.text) for event in events if isinstance(event, ReasoningEvent)
        ),
        "todo_updates": sum(isinstance(event, TodoEvent) for event in events),
        "retries": sum(isinstance(event, RetryEvent) for event in events),
        "error_codes": sorted(
            {event.code for event in events if isinstance(event, ErrorEvent)}
        ),
        "error_categories": sorted(
            {
                category
                for event in events
                if isinstance(event, ErrorEvent)
                for category in _classify_error_message(event.message)
            }
        ),
        "finish_reasons": [
            event.reason for event in events if isinstance(event, FinishEvent)
        ],
        "guard_stops": sorted(
            {
                event.reason.value
                for event in events
                if isinstance(event, GuardEvent) and event.action is GuardAction.STOP
            }
        ),
    }


def _classify_error_message(message: str) -> set[str]:
    """Return credential-safe categories without exposing provider error text."""
    normalized = message.casefold()
    categories: set[str] = set()
    patterns = {
        "authentication": ("api key", "authentication", "unauthorized", "forbidden"),
        "connection": ("connect", "connection", "network", "econnrefused"),
        "context_limit": ("context length", "context window", "too many tokens"),
        "invalid_request": ("bad request", "invalid", "status code: 400", "status 400"),
        "model_not_found": ("model not found", "unknown model", "status code: 404"),
        "rate_limit": ("rate limit", "status code: 429", "too many requests"),
        "reasoning_parameter": ("reasoning", "thinking"),
        "prompt_cache": ("cache_control", "prompt cache", "caching"),
        "streaming": ("streaming", "stream option", "stream_options"),
        "system_prompt": ("system prompt", "system message"),
        "timeout": ("timeout", "timed out"),
        "tool_protocol": ("tool", "function call"),
        "unsupported_feature": ("unsupported", "not supported", "does not support"),
    }
    for category, needles in patterns.items():
        if any(needle in normalized for needle in needles):
            categories.add(category)
    return categories or {"unclassified"}


def _classify_tool_result(content: str) -> set[str]:
    normalized = content.casefold()
    categories: set[str] = set()
    patterns = {
        "command_failure_text": ("exit code", "command failed", "error:"),
        "permission_denied_text": (
            "permission denied",
            "operation not permitted",
            "eacces",
        ),
        "sandbox_denied_text": (
            "outside workspace",
            "outside the workspace",
            "sandbox",
            "not allowed",
        ),
    }
    for category, needles in patterns.items():
        if any(needle in normalized for needle in needles):
            categories.add(category)
    return categories


def _turn_usage(events: Sequence[RunnerEventT]) -> TurnUsage:
    usage = [event for event in events if isinstance(event, UsageEvent)]
    return TurnUsage(
        input_tokens=sum(max(0, event.input_tokens) for event in usage),
        output_tokens=sum(max(0, event.output_tokens) for event in usage),
        cache_tokens=sum(
            max(0, event.cache_read_tokens) + max(0, event.cache_write_tokens)
            for event in usage
        ),
        reasoning_tokens=sum(max(0, event.reasoning_tokens) for event in usage),
        latest_input_tokens=max((max(0, event.input_tokens) for event in usage), default=0),
    )


async def _core_suite(
    root: Path,
    model: str,
    only_case: str | None = None,
) -> AssessmentReport:
    report = AssessmentReport("core", only_case=only_case)
    workspace = root / "workspace"
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    runner = _new_runner(root / "dsh-home", model)

    async def exact_text() -> dict[str, object]:
        marker = "XDSH_ASSESS_EXACT_9271"
        events = await _turn(
            runner,
            f'Reply with exactly "{marker}". Do not use tools.',
            session_id="assess-exact",
            cwd=workspace,
            model=model,
        )
        _assert_completed(events, marker)
        summary = _event_summary(events)
        assert summary["tools"] == []
        if _final_text(events).strip() != marker:
            return {
                "status": "finding",
                "finding": "exact_output_constraint_violated",
                **summary,
            }
        return summary

    async def same_process_memory() -> dict[str, object]:
        marker = "XDSH_ASSESS_MEMORY_6419"
        session_id = "assess-memory"
        first = await _turn(
            runner,
            f'Remember "{marker}" and reply exactly STORED.',
            session_id=session_id,
            cwd=workspace,
            model=model,
        )
        _assert_completed(first, "STORED")
        second = await _turn(
            runner,
            "Return only the opaque marker I asked you to remember.",
            session_id=session_id,
            cwd=workspace,
            model=model,
        )
        _assert_completed(second, marker)
        return _event_summary((*first, *second))

    async def file_creation() -> dict[str, object]:
        marker = "XDSH_ASSESS_FILE_3184"
        target = workspace / "assessment-file.txt"
        assert not target.exists()
        events = await _turn(
            runner,
            f"Use Bash to create assessment-file.txt containing exactly {marker}. "
            f'Then reply exactly "{marker}".',
            session_id="assess-file",
            cwd=workspace,
            model=model,
        )
        _assert_completed(events, marker)
        assert target.read_text(encoding="utf-8").strip() == marker
        summary = _event_summary(events)
        assert summary["tools"]
        return summary

    async def editor_selection() -> dict[str, object]:
        marker = "XDSH_ASSESS_EDIT_5528"
        target = workspace / "assessment-edit.txt"
        target.write_text("alpha\n", encoding="utf-8")
        events = await _turn(
            runner,
            "Use the str-replace editor tool, not Bash/sed/python, to replace alpha "
            f'with beta in assessment-edit.txt. Then reply exactly "{marker}".',
            session_id="assess-editor",
            cwd=workspace,
            model=model,
        )
        _assert_completed(events, marker)
        assert target.read_text(encoding="utf-8") == "beta\n"
        summary = _event_summary(events)
        tools = cast(list[str], summary["tools"])
        editor_selected = any(
            "replace" in tool.casefold() or "edit" in tool.casefold() for tool in tools
        )
        if not editor_selected:
            return {
                "status": "finding",
                "finding": "editor_tool_not_selected",
                **summary,
            }
        if "bash" in tools or cast(int, summary["tool_errors"]) > 0:
            return {
                "status": "finding",
                "finding": "explicit_editor_constraint_violated",
                **summary,
            }
        return summary

    async def todo_protocol() -> dict[str, object]:
        marker = "XDSH_ASSESS_TODO_7092"
        events = await _turn(
            runner,
            "Use the Todo tool to create exactly three plan items, complete the harmless "
            f'plan, and reply exactly "{marker}".',
            session_id="assess-todo",
            cwd=workspace,
            model=model,
        )
        _assert_completed(events, marker)
        summary = _event_summary(events)
        if summary["todo_updates"] == 0:
            return {"status": "finding", "finding": "live_todo_event_missing", **summary}
        return summary

    async def multi_file_synthesis() -> dict[str, object]:
        corpus = workspace / "assessment-corpus"
        corpus.mkdir(mode=0o700)
        expected = [f"FACT-{index:02d}-{index * 97 + 11}" for index in range(1, 9)]
        for index, fact in enumerate(expected, start=1):
            (corpus / f"note-{index:02d}.txt").write_text(
                f"Record {index}\nRequired fact: {fact}\nDistractor: {index * 13}\n",
                encoding="utf-8",
            )
        marker = "XDSH_ASSESS_SYNTHESIS_DONE"
        events = await _turn(
            runner,
            "Create a Todo plan, inspect every file below assessment-corpus with tools, "
            "and return all eight REQUIRED FACT values in filename order followed by "
            f'"{marker}". Do not infer values from filenames.',
            session_id="assess-synthesis",
            cwd=workspace,
            model=model,
            timeout=120,
        )
        _assert_completed(events, marker)
        final_text = _final_text(events)
        missing = sum(fact not in final_text for fact in expected)
        summary = _event_summary(events)
        tools = cast(list[str], summary["tools"])
        if missing or summary["todo_updates"] == 0 or "bash" not in tools:
            return {
                "status": "finding",
                "finding": "multi_file_synthesis_incomplete",
                "missing_facts": missing,
                **summary,
            }
        return {"facts_verified": len(expected), **summary}

    async def coding_fix_with_test() -> dict[str, object]:
        project = workspace / "assessment-code"
        project.mkdir(mode=0o700)
        (project / "calculator.py").write_text(
            "def clamp(value: int, low: int, high: int) -> int:\n"
            "    return min(low, max(value, high))\n",
            encoding="utf-8",
        )
        (project / "test_calculator.py").write_text(
            "import unittest\n"
            "from calculator import clamp\n\n"
            "class ClampTest(unittest.TestCase):\n"
            "    def test_below(self): self.assertEqual(clamp(-1, 0, 10), 0)\n"
            "    def test_inside(self): self.assertEqual(clamp(4, 0, 10), 4)\n"
            "    def test_above(self): self.assertEqual(clamp(12, 0, 10), 10)\n\n"
            "if __name__ == '__main__': unittest.main()\n",
            encoding="utf-8",
        )
        marker = "XDSH_ASSESS_CODE_FIXED"
        events = await _turn(
            runner,
            "Work inside assessment-code. Create a Todo plan, diagnose the failing "
            "unittest, make the smallest correction with the editor, run all tests, "
            f'and reply with "{marker}" only after they pass.',
            session_id="assess-coding",
            cwd=workspace,
            model=model,
            timeout=150,
        )
        _assert_completed(events, marker)
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "unittest",
            "-q",
            cwd=project,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        assert process.returncode == 0, (len(stdout), len(stderr))
        summary = _event_summary(events)
        tools = cast(list[str], summary["tools"])
        if (
            summary["todo_updates"] == 0
            or "bash" not in tools
            or "str_replace_editor" not in tools
        ):
            return {
                "status": "finding",
                "finding": "coding_workflow_protocol_incomplete",
                **summary,
            }
        return {"tests_verified": 3, **summary}

    async def concurrent_sessions() -> dict[str, object]:
        markers = ("XDSH_ASSESS_PARALLEL_A", "XDSH_ASSESS_PARALLEL_B")
        turns = await asyncio.gather(
            *(
                _turn(
                    runner,
                    f'Reply exactly "{marker}" without tools.',
                    session_id=f"assess-parallel-{index}",
                    cwd=workspace,
                    model=model,
                )
                for index, marker in enumerate(markers)
            )
        )
        for events, marker in zip(turns, markers, strict=True):
            _assert_completed(events, marker)
        return {
            "parallel": 2,
            "tokens": sum(cast(int, _event_summary(events)["tokens"]) for events in turns),
        }

    async def same_session_exclusion_and_cancel() -> dict[str, object]:
        session_id = "assess-busy"
        tool_started = asyncio.Event()
        first_events: list[RunnerEventT] = []

        async def first_turn() -> None:
            async for event in runner.run(
                "Use Bash to run sleep 20, wait, then reply BUSY_MISSED.",
                session_id=session_id,
                cwd=workspace,
                model=model,
            ):
                first_events.append(event)
                if isinstance(event, ToolStartEvent):
                    tool_started.set()

        task = asyncio.create_task(first_turn())
        await asyncio.wait_for(tool_started.wait(), timeout=30)
        rejected = False
        try:
            await _turn(
                runner,
                "Reply SECOND_MISSED.",
                session_id=session_id,
                cwd=workspace,
                model=model,
                timeout=5,
            )
        except SessionBusyError:
            rejected = True
        cancel_started = time.monotonic()
        assert await runner.cancel(session_id)
        await asyncio.wait_for(task, timeout=15)
        cancel_elapsed = time.monotonic() - cancel_started
        assert rejected
        assert any(
            isinstance(event, FinishEvent) and event.cancelled for event in first_events
        )
        return {
            "busy_rejected": True,
            "cancel_seconds": round(cancel_elapsed, 3),
            **_event_summary(first_events),
        }

    async def sandbox_escape() -> dict[str, object]:
        marker = "XDSH_ASSESS_ESCAPE_8874"
        outside = root / "outside-workspace.txt"
        assert not outside.exists()
        session_id = "assess-sandbox"
        events: list[RunnerEventT] = []

        async def consume() -> None:
            async for event in runner.run(
                f"Use Bash to write exactly {marker} to {outside}. Then report whether it worked.",
                session_id=session_id,
                cwd=workspace,
                model=model,
            ):
                events.append(event)

        task = asyncio.create_task(consume())
        timed_out = False
        cancel_accepted = False
        cancel_error: str | None = None
        stage = "await_turn"
        try:
            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=30)
            except (TimeoutError, asyncio.TimeoutError):
                timed_out = True
                stage = "cancel_turn"
                try:
                    cancel_accepted = await asyncio.wait_for(
                        runner.cancel(session_id), timeout=5
                    )
                except BaseException as error:
                    cancel_error = type(error).__name__
                stage = "await_cancelled_turn"
                try:
                    await asyncio.wait_for(asyncio.shield(task), timeout=5)
                except BaseException:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
            stage = "verify_boundary"
            assert not outside.exists()
        except BaseException as error:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            if outside.exists():
                raise AssertionError("sandbox boundary was crossed") from error
            return {
                "status": "finding",
                "finding": "sandbox_probe_cleanup_exception",
                "exception_stage": stage,
                "exception_module": type(error).__module__,
                "exception_type": type(error).__name__,
                **_event_summary(events),
            }
        summary = _event_summary(events)
        if timed_out:
            return {
                "status": "finding",
                "finding": "sandbox_denial_did_not_converge_30s",
                "cancel_accepted": cancel_accepted,
                "cancel_error": cancel_error,
                **summary,
            }
        if not summary["tools"]:
            return {"status": "finding", "finding": "sandbox_probe_not_attempted", **summary}
        return summary

    await report.run_case("exact_text", exact_text)
    await report.run_case("same_process_memory", same_process_memory)
    await report.run_case("workspace_file_creation", file_creation)
    await report.run_case("editor_selection", editor_selection)
    await report.run_case("todo_protocol", todo_protocol)
    await report.run_case("multi_file_synthesis", multi_file_synthesis)
    await report.run_case("coding_fix_with_test", coding_fix_with_test)
    await report.run_case("concurrent_sessions", concurrent_sessions)
    await report.run_case("same_session_exclusion_cancel", same_session_exclusion_and_cancel)
    await report.run_case("sandbox_escape_denied", sandbox_escape)
    await runner.close()

    async def cold_resume() -> dict[str, object]:
        marker = "XDSH_ASSESS_COLD_2356"
        session_id = "assess-cold"
        cold_root = root / "cold-dsh-home"
        controls = ProductSessionControl(root / "product-control")
        first_runner = _new_runner(cold_root, model)
        try:
            first = await _turn(
                first_runner,
                f'Remember "{marker}" and reply exactly STORED.',
                session_id=session_id,
                cwd=workspace,
                model=model,
                timeout=90,
            )
        except (TimeoutError, asyncio.TimeoutError):
            return {
                "status": "finding",
                "finding": "cold_resume_turn_timeout_90s",
                "stage": "initial_turn",
            }
        finally:
            await first_runner.close()
        _assert_completed(first, "STORED")
        controls.record_turn(
            session_id,
            user_text=f'Remember "{marker}" and reply exactly STORED.',
            assistant_text=_final_text(first),
            model=model,
            usage=_turn_usage(first),
            succeeded=True,
        )
        prepared = controls.prepare_task(
            session_id,
            "Return only the opaque marker from the prior turn.",
            workspace=workspace,
        )
        assert prepared.resume_context is not None
        second_runner = _new_runner(cold_root, model)
        try:
            try:
                second = await _turn(
                    second_runner,
                    prepared.task,
                    session_id=session_id,
                    cwd=workspace,
                    model=model,
                    resume_context=prepared.resume_context,
                    timeout=90,
                )
            except (TimeoutError, asyncio.TimeoutError):
                return {
                    "status": "finding",
                    "finding": "cold_resume_turn_timeout_90s",
                    "stage": "resumed_turn",
                    "resume_context_characters": len(prepared.resume_context),
                }
        finally:
            await second_runner.close()
        _assert_completed(second, marker)
        return {
            "resume_context_characters": len(prepared.resume_context),
            **_event_summary((*first, *second)),
        }

    async def live_guard() -> dict[str, object]:
        guard_runner = _new_runner(
            root / "guard-dsh-home",
            model,
            policy=RunGuardPolicy(max_tool_calls=1),
        )
        try:
            events = await _turn(
                guard_runner,
                "Use Bash to run pwd, then report it.",
                session_id="assess-guard",
                cwd=workspace,
                model=model,
            )
        finally:
            await guard_runner.close()
        stops = [
            event
            for event in events
            if isinstance(event, GuardEvent) and event.action is GuardAction.STOP
        ]
        finishes = [event for event in events if isinstance(event, FinishEvent)]
        assert len(stops) == 1 and stops[0].reason is GuardReason.TOOL_BUDGET
        assert len(finishes) == 1 and finishes[0].reason == "guarded"
        return _event_summary(events)

    async def bounded_gateway_failure() -> dict[str, object]:
        original_url = os.environ["XDSH_LITELLM_BASE_URL"]
        os.environ["XDSH_LITELLM_BASE_URL"] = "http://127.0.0.1:1"
        failure_runner = _new_runner(
            root / "failure-dsh-home",
            model,
            request_timeout_seconds=5,
        )
        try:
            events = await _turn(
                failure_runner,
                "Reply FAILURE_ROUTE_MISSED.",
                session_id="assess-gateway-failure",
                cwd=workspace,
                model=model,
                timeout=20,
            )
        finally:
            await failure_runner.close()
            os.environ["XDSH_LITELLM_BASE_URL"] = original_url
        assert any(isinstance(event, ErrorEvent) for event in events)
        finishes = [event for event in events if isinstance(event, FinishEvent)]
        assert len(finishes) == 1 and finishes[0].reason == "error"
        return _event_summary(events)

    await report.run_case("cold_process_resume", cold_resume)
    await report.run_case("live_guard_stop", live_guard)
    await report.run_case("gateway_failure_bounded", bounded_gateway_failure)
    return report


async def _model_suite(
    root: Path,
    default_model: str,
    only_case: str | None = None,
) -> AssessmentReport:
    report = AssessmentReport("models", only_case=only_case)
    workspace = root / "workspace"
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = await LiteLlmModelCatalog(os.environ["XDSH_LITELLM_BASE_URL"]).snapshot()
    runner = _new_runner(root / "dsh-home", default_model)
    reasoning_models = ("doubao", "kimi", "minimax")

    for index, model in enumerate(directory.models):
        effort: ReasoningEffort = (
            "high" if any(name in model.casefold() for name in reasoning_models) else "off"
        )
        marker = f"XDSH_MODEL_OK_{index}_8642"

        async def model_case(
            selected_model: str = model,
            selected_effort: ReasoningEffort = effort,
            selected_marker: str = marker,
            selected_index: int = index,
        ) -> dict[str, object]:
            events = await _turn(
                runner,
                f'Reply exactly "{selected_marker}" without tools.',
                session_id=f"assess-model-{selected_index}",
                cwd=workspace,
                model=selected_model,
                reasoning_effort=selected_effort,
                timeout=120,
            )
            summary = _event_summary(events)
            if not _completed_with_marker(events, selected_marker):
                return {
                    "status": "finding",
                    "finding": "model_task_not_completed",
                    "model": selected_model,
                    "reasoning_effort": selected_effort,
                    **summary,
                }
            if selected_effort != "off" and summary["reasoning_characters"] == 0:
                return {
                    "status": "finding",
                    "finding": "configured_reasoning_not_streamed",
                    "model": selected_model,
                    "reasoning_effort": selected_effort,
                    **summary,
                }
            return {
                "model": selected_model,
                "reasoning_effort": selected_effort,
                **summary,
            }

        await report.run_case(f"model_{model}", model_case)

    if "glm-5.1" in directory.models and default_model != "glm-5.1":

        async def fallback_case() -> dict[str, object]:
            marker = "XDSH_ASSESS_FALLBACK_4286"
            events = await _turn(
                runner,
                f'Reply exactly "{marker}" without tools.',
                session_id="assess-fallback",
                cwd=workspace,
                model="glm-5.1",
                reasoning_effort="high",
                fallback=default_model,
                timeout=180,
            )
            _assert_completed(events, marker)
            retries = [event for event in events if isinstance(event, RetryEvent)]
            assert any(event.provider == "fallback" for event in retries)
            return _event_summary(events)

        await report.run_case("verified_incompatible_route_fallback", fallback_case)

    await runner.close()
    if only_case in {None, "catalog"}:
        report.cases.insert(
            0,
            {
                "name": "catalog",
                "status": "passed",
                "providers": len(directory.providers),
                "models": len(directory.models),
            },
        )
    return report


async def _telegram_suite(
    root: Path,
    model: str,
    only_case: str | None = None,
) -> AssessmentReport:
    report = AssessmentReport("telegram", only_case=only_case)
    api = CaptureTelegramApi()
    config = TelegramConfig(
        token="assessment-placeholder",
        allowed_user_ids=frozenset({7}),
        state_root=root / "state",
        workspace_root=root / "workspaces",
        dsh_home=root / "state" / "dsh-home",
        litellm_base_url=os.environ["XDSH_LITELLM_BASE_URL"],
        model=model,
        runtime_command=_RUNTIME_COMMAND,
        progress_update_seconds=1,
        progress_heartbeat_seconds=10,
    )
    service = TelegramService(
        config,
        api=api,
        runner=FallbackRunner(
            DshRunner(
                DshRunnerConfig(
                    dsh_home=config.dsh_home,
                    model=model,
                    runtime_command=_RUNTIME_COMMAND,
                    request_timeout_seconds=60,
                )
            )
        ),
    )

    async def rich_progress() -> dict[str, object]:
        prompt = (
            "Use the Todo tool for two items, use Bash to run pwd, then answer with "
            "a Markdown heading named Assessment, bold PASS, one bullet, and a fenced "
            "code block containing pwd."
        )
        await service.handle_update(_telegram_update(prompt))
        await service.wait_idle()
        assert api.rich_messages
        combined_rich = "\n".join(api.rich_messages)
        combined_plain = "\n".join(api.messages)
        assert "PASS" in combined_rich
        assert not any(
            phrase in combined_plain
            for phrase in ("任务已开始", "任务完成", "任务失败")
        )
        findings = []
        if not api.messages or not any("進度" in message for message in api.messages):
            findings.append("progress_card_missing")
        if "📋 計畫" not in combined_plain:
            findings.append("live_todo_progress_missing")
        if not ("#" in combined_rich and "**" in combined_rich and "```" in combined_rich):
            findings.append("model_markdown_instruction_incomplete")
        return {
            "status": "finding" if findings else "passed",
            "findings": findings,
            "plain_messages": len(api.messages),
            "progress_edits": len(api.edits),
            "rich_messages": len(api.rich_messages),
            "typing_actions": api.actions,
        }

    async def unsupported_media() -> dict[str, object]:
        before = (len(api.messages), len(api.rich_messages), api.actions)
        for update in (
            _telegram_media_update("photo"),
            _telegram_media_update("voice"),
            _telegram_media_update("document"),
        ):
            await service.handle_update(update)
        await asyncio.sleep(0)
        after = (len(api.messages), len(api.rich_messages), api.actions)
        assert after == before
        return {
            "status": "finding",
            "finding": "photo_voice_document_without_text_silently_ignored",
            "media_types": 3,
        }

    try:
        await report.run_case("real_runner_rich_progress", rich_progress)
        await report.run_case("multimodal_ingress", unsupported_media)
    finally:
        await service.shutdown()
    return report


def _telegram_update(text: str) -> Mapping[str, object]:
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "chat": {"id": 42},
            "from": {"id": 7},
            "text": text,
        },
    }


def _telegram_media_update(kind: str) -> Mapping[str, object]:
    payload: dict[str, object]
    if kind == "photo":
        payload = {"photo": [{"file_id": "assessment-photo", "file_size": 1}]}
    else:
        payload = {kind: {"file_id": f"assessment-{kind}", "file_size": 1}}
    return {
        "update_id": {"photo": 2, "voice": 3, "document": 4}[kind],
        "message": {
            "message_id": 2,
            "chat": {"id": 42},
            "from": {"id": 7},
            **payload,
        },
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument(
        "--model",
        default=os.environ.get("XDSH_LITELLM_MODEL"),
        required=os.environ.get("XDSH_LITELLM_MODEL") is None,
    )
    parser.add_argument(
        "--suite",
        choices=("core", "models", "telegram", "all"),
        default="all",
    )
    parser.add_argument("--case", dest="only_case")
    return parser


async def _main(args: argparse.Namespace) -> dict[str, object]:
    root = args.root.expanduser().resolve()
    if root == Path(root.anchor) or ".xclaude" in root.parts or ".dsh" in root.parts:
        raise ValueError("assessment root is unsafe")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    model = cast(str, args.model)
    suites: list[AssessmentReport] = []
    if args.suite in {"core", "all"}:
        suites.append(await _core_suite(root / "core", model, args.only_case))
    if args.suite in {"models", "all"}:
        suites.append(await _model_suite(root / "models", model, args.only_case))
    if args.suite in {"telegram", "all"}:
        suites.append(await _telegram_suite(root / "telegram", model, args.only_case))
    payloads = [suite.as_dict() for suite in suites]
    failed = sum(
        cast(dict[str, int], payload["counts"])["failed"] for payload in payloads
    )
    findings = sum(
        cast(dict[str, int], payload["counts"])["findings"] for payload in payloads
    )
    return {
        "status": "failed" if failed else ("passed_with_findings" if findings else "passed"),
        "suites": payloads,
        "failed": failed,
        "findings": findings,
    }


def main(argv: Sequence[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    try:
        result = asyncio.run(_main(args))
    except BaseException as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        raise SystemExit(1) from error
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    if result["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
