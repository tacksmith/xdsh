#!/usr/bin/env python3
"""Isolated acceptance smoke for the XDSH 0.2 DSH seam.

Runs a real official DSH 0.2 runtime (npm launcher or the SDK bundled runtime)
against a deterministic local Anthropic-Messages provider. No live Bot, model
credential, remote host or production state is used.

Cases:
  1. native command (/goal) without any model call;
  2. one prompt turn: text + usage + completed finish;
  3. second turn on the same session: provider receives two requests;
  4. one bash tool call: tool_start + tool_result + final text;
  5. cancellation while the provider stream is open.

Usage:
  cd 0.2
  .venv/bin/python scripts/smoke_dsh022.py
  .venv/bin/python scripts/smoke_dsh022.py --dsh-bin /path/to/dsh/lib/bin.js
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from xdsh.core.events import (
    ArtifactEvent,
    CompactionEvent,
    FinishEvent,
    SubagentAction,
    SubagentEvent,
    TextEvent,
    TodoEvent,
    ToolResultEvent,
    ToolStartEvent,
    UsageEvent,
)
from xdsh.runners.dsh import DshRunner, DshRunnerConfig

REPLY = "Hello from the fake provider."
TOOL_REPLY = "Tool output observed."
_DEFAULT_BIN = (
    Path(__file__).resolve().parents[1]
    / "runtime/0.2.2-rc.5/node_modules/@deepseek-ai/dsh/lib/bin.js"
)


_MARKERS = (
    "SLOW_DEMO",
    "COMPACT_DEMO",
    "DELEGATE_DEMO",
    "ASK_DEMO",
    "ARTIFACT_DEMO",
    "ESCALATE_DEMO",
    "TODO_DEMO",
    "TOOL_DEMO",
)


def _active_marker(messages: list[object]) -> str:
    """Return the marker on the most recent real user prompt, if any."""

    for message in reversed(messages):
        if not isinstance(message, dict) or message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, list) and any(
            isinstance(part, dict) and part.get("type") == "tool_result"
            for part in content
        ):
            continue
        text = ""
        if isinstance(content, str):
            text = content
        elif isinstance(content, list):
            text = " ".join(
                str(part.get("text", ""))
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            )
        stripped = text.lstrip()
        if stripped.startswith("<system-reminder>") or stripped.startswith(
            "Time sampled while preparing"
        ):
            continue
        for marker in _MARKERS:
            if marker in text:
                return marker
        return ""
    return ""


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args: object) -> None:
        return None

    def do_POST(self) -> None:  # stdlib handler name
        length = int(self.headers.get("content-length", "0"))
        body = self.rfile.read(length)
        if not urlsplit(self.path).path.rstrip("/").endswith("messages"):
            self.send_error(404)
            return
        self.server.requests.append(body)  # type: ignore[attr-defined]
        try:
            request = json.loads(body) if body else {}
        except json.JSONDecodeError:
            request = {}
        messages = request.get("messages") or []
        flat = json.dumps(messages)
        last_message = messages[-1] if messages else None
        last_is_tool_result = False
        if isinstance(last_message, dict):
            content = last_message.get("content")
            if isinstance(content, list):
                last_is_tool_result = any(
                    isinstance(part, dict) and part.get("type") == "tool_result"
                    for part in content
                )
        active = _active_marker(messages)
        if (
            active == "ARTIFACT_DEMO"
            and last_is_tool_result
            and '"name": "present"' not in flat
        ):
            # First tool result returns to the model; ask it to present.
            mode = "artifact_present"
        elif last_is_tool_result:
            mode = "final"
        elif active == "SLOW_DEMO":
            mode = "slow"
        elif active == "COMPACT_DEMO":
            mode = "compact_demo"
        elif active == "DELEGATE_DEMO":
            mode = "subagent"
        elif active == "ASK_DEMO":
            mode = "ask"
        elif active == "ARTIFACT_DEMO":
            mode = "artifact_write"
        elif active == "ESCALATE_DEMO":
            mode = "escalate"
        elif active == "TODO_DEMO":
            mode = "todo"
        elif active == "TOOL_DEMO":
            mode = "tool"
        else:
            mode = "text"
        self._respond(mode)

    def _write_event(self, name: str, payload: dict[str, object]) -> None:
        self.wfile.write(
            f"event: {name}\ndata: {json.dumps(payload)}\n\n".encode()
        )
        self.wfile.flush()

    def _respond(self, mode: str) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close")
        self.send_header("cache-control", "no-cache")
        self.end_headers()
        self.close_connection = True
        output_tokens = 5 if mode == "tool" else 6
        input_tokens = 30000 if mode == "compact_demo" else 7
        try:
            self._write_event(
                "message_start",
                {
                    "type": "message_start",
                    "message": {
                        "id": "msg_fake",
                        "type": "message",
                        "role": "assistant",
                        "model": "fake-model",
                        "content": [],
                        "stop_reason": None,
                        "stop_sequence": None,
                        "usage": {"input_tokens": input_tokens, "output_tokens": 0},
                    },
                },
            )
            if mode == "slow":
                # Keep the stream open long enough for the cancellation case.
                time.sleep(20.0)
            if mode in {
                "tool",
                "subagent",
                "ask",
                "todo",
                "escalate",
                "artifact_write",
                "artifact_present",
            }:
                if mode == "subagent":
                    tool_name = "subagent"
                    tool_arguments = (
                        '{"description": "Child probe", '
                        '"prompt": "SUBAGENT_DEMO: reply briefly"}'
                    )
                elif mode == "artifact_write":
                    tool_name = "bash"
                    tool_arguments = (
                        '{"command": "printf artifact-body > artifact.txt", '
                        '"description": "Create a smoke artifact"}'
                    )
                elif mode == "artifact_present":
                    tool_name = "present"
                    tool_arguments = (
                        '{"files": [{"path": "artifact.txt", '
                        '"description": "Smoke artifact"}]}'
                    )
                elif mode == "escalate":
                    tool_name = "bash"
                    tool_arguments = (
                        '{"command": "printf escalated-ok", '
                        '"description": "Escalation probe", '
                        '"sandbox_permissions": "danger-full-access", '
                        '"justification": "Probe the native approval path"}'
                    )
                elif mode == "todo":
                    tool_name = "todo_write"
                    tool_arguments = (
                        '{"todos": [{"content": "step one", "status": "pending"}, '
                        '{"content": "step two", "status": "in_progress"}]}'
                    )
                elif mode == "ask":
                    tool_name = "ask_user_question"
                    tool_arguments = (
                        '{"questions": [{"id": "q1", "question": "Pick one", '
                        '"options": [{"label": "A"}, {"label": "B"}]}]}'
                    )
                else:
                    tool_name = "bash"
                    tool_arguments = (
                        '{"command": "printf tool-ok", '
                        '"description": "Print a smoke marker"}'
                    )
                self._write_event(
                    "content_block_start",
                    {
                        "type": "content_block_start",
                        "index": 0,
                        "content_block": {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": tool_name,
                            "input": {},
                        },
                    },
                )
                self._write_event(
                    "content_block_delta",
                    {
                        "type": "content_block_delta",
                        "index": 0,
                        "delta": {
                            "type": "input_json_delta",
                            "partial_json": tool_arguments,
                        },
                    },
                )
                self._write_event(
                    "content_block_stop",
                    {"type": "content_block_stop", "index": 0},
                )
                self._write_event(
                    "message_delta",
                    {
                        "type": "message_delta",
                        "delta": {"stop_reason": "tool_use", "stop_sequence": None},
                        "usage": {"output_tokens": output_tokens},
                    },
                )
            else:
                text = TOOL_REPLY if mode == "final" else REPLY
                self._write_event(
                    "content_block_start",
                    {
                        "type": "content_block_start",
                        "index": 0,
                        "content_block": {"type": "text", "text": ""},
                    },
                )
                self._write_event(
                    "content_block_delta",
                    {
                        "type": "content_block_delta",
                        "index": 0,
                        "delta": {"type": "text_delta", "text": text},
                    },
                )
                self._write_event(
                    "content_block_stop",
                    {"type": "content_block_stop", "index": 0},
                )
                self._write_event(
                    "message_delta",
                    {
                        "type": "message_delta",
                        "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                        "usage": {"output_tokens": output_tokens},
                    },
                )
            self._write_event("message_stop", {"type": "message_stop"})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            return


class _Allow:
    async def check(self, _model: str) -> None:
        return None


def _start_provider() -> tuple[ThreadingHTTPServer, int]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.requests = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


async def _collect(
    runner: DshRunner,
    task: str,
    session_id: str,
    cwd: Path,
    *,
    resume_context: str | None = None,
) -> list[object]:
    events: list[object] = []
    async for event in runner.run(
        task,
        session_id=session_id,
        cwd=cwd,
        resume_context=resume_context,
    ):
        events.append(event)
    return events


def _text(events: list[object]) -> str:
    return "".join(
        event.text for event in events if isinstance(event, TextEvent)
    )


def _finish(events: list[object]) -> FinishEvent:
    finishes = [event for event in events if isinstance(event, FinishEvent)]
    if not finishes:
        raise AssertionError("no FinishEvent produced")
    return finishes[-1]


async def _run(args: argparse.Namespace) -> dict[str, object]:
    launcher = Path(args.dsh_bin).expanduser().resolve()
    if not launcher.is_file():
        raise SystemExit(f"DSH launcher not found: {launcher}")

    server, port = _start_provider()
    root = Path(tempfile.mkdtemp(prefix="xdsh-smoke-022-"))
    workspace = root / "workspace"
    workspace.mkdir()
    home = root / "dsh-home"
    os.environ["XDSH_LITELLM_BASE_URL"] = f"http://127.0.0.1:{port}"
    os.environ["XDSH_LITELLM_API_KEY"] = "synthetic-smoke-key"

    config = DshRunnerConfig(
        dsh_home=home,
        model=args.model,
        runtime_command=(
            ("node", str(launcher), "--profile", "sdk")
            if launcher.suffix in {".js", ".mjs", ".cjs"}
            else (str(launcher),)
        ),
        context_window=32768,
        model_max_tokens=4096,
    )
    runner = DshRunner(config, route_verifier=_Allow())
    summary: dict[str, object] = {"dsh_bin": str(launcher), "cases": {}}
    try:
        command_events = await _collect(runner, "/goal", "smoke-session", workspace)
        command_text = _text(command_events)
        command_finish = _finish(command_events)
        assert "No goal is currently set" in command_text, command_text
        assert command_finish.reason == "completed", command_finish.reason

        prompt_events = await _collect(runner, "Say hello.", "smoke-session", workspace)
        prompt_text = _text(prompt_events)
        prompt_finish = _finish(prompt_events)
        usage = [event for event in prompt_events if isinstance(event, UsageEvent)]
        assert prompt_text == REPLY, prompt_text
        assert prompt_finish.final_text == REPLY, prompt_finish.final_text
        assert prompt_finish.reason == "completed", prompt_finish.reason
        assert usage, "no UsageEvent produced"
        assert usage[-1].input_tokens == 7
        assert usage[-1].output_tokens == 6

        second_events = await _collect(
            runner,
            "Say it again.",
            "smoke-session",
            workspace,
            resume_context=f"Earlier assistant reply: {REPLY}",
        )
        second_finish = _finish(second_events)
        assert second_finish.reason == "completed", second_finish.reason
        bodies = server.requests  # type: ignore[attr-defined]
        assert len(bodies) >= 2, len(bodies)
        assert REPLY.encode() in bodies[-1], "second turn did not carry prior context"

        compact_events = await _collect(
            runner, "/compact", "smoke-session", workspace
        )
        compactions = [
            event for event in compact_events if isinstance(event, CompactionEvent)
        ]
        assert compactions, [type(event).__name__ for event in compact_events]
        assert _finish(compact_events).reason == "completed"

        todo_events = await _collect(runner, "TODO_DEMO", "todo-session", workspace)
        todos = [event for event in todo_events if isinstance(event, TodoEvent)]
        assert todos, [type(event).__name__ for event in todo_events]
        assert len(todos[-1].items) == 2
        assert todos[-1].items[1].status == "in_progress"
        assert _finish(todo_events).reason == "completed"

        tool_events = await _collect(runner, "TOOL_DEMO", "tool-session", workspace)
        tool_starts = [event for event in tool_events if isinstance(event, ToolStartEvent)]
        tool_results = [event for event in tool_events if isinstance(event, ToolResultEvent)]
        assert tool_starts, [type(event).__name__ for event in tool_events]
        assert tool_results, [type(event).__name__ for event in tool_events]
        assert tool_starts[0].name == "bash", tool_starts[0].name
        assert tool_results[-1].is_error is False, tool_results[-1]
        assert "tool-ok" in tool_results[-1].content, tool_results[-1].content
        assert TOOL_REPLY in _text(tool_events)
        assert _finish(tool_events).reason == "completed"

        sub_events = await _collect(
            runner, "DELEGATE_DEMO", "subagent-session", workspace
        )
        sub_started = [
            event
            for event in sub_events
            if isinstance(event, SubagentEvent)
            and event.action is SubagentAction.STARTED
        ]
        sub_finished = [
            event
            for event in sub_events
            if isinstance(event, SubagentEvent)
            and event.action is SubagentAction.FINISHED
        ]
        assert sub_started, [type(event).__name__ for event in sub_events]
        # DSH 0.2 delegates asynchronously: the child may finish after the
        # parent turn returns, so completion is observed through the deferred
        # notification path rather than this turn stream.
        assert _finish(sub_events).reason == "completed"

        artifact_events = await _collect(
            runner, "ARTIFACT_DEMO", "artifact-session", workspace
        )
        artifacts = [
            event for event in artifact_events if isinstance(event, ArtifactEvent)
        ]
        assert artifacts, [type(event).__name__ for event in artifact_events]
        assert _finish(artifact_events).reason == "completed"

        ask_events = await _collect(runner, "ASK_DEMO", "ask-session", workspace)
        ask_results = [event for event in ask_events if isinstance(event, ToolResultEvent)]
        assert ask_results, [type(event).__name__ for event in ask_events]
        assert ask_results[-1].is_error is False, ask_results[-1]
        assert _finish(ask_events).reason == "completed"

        cancel_task = asyncio.create_task(
            _collect(runner, "SLOW_DEMO", "cancel-session", workspace)
        )
        for _ in range(120):
            if "cancel-session" in runner._runtimes:
                break
            await asyncio.sleep(0.25)
        assert await runner.cancel("cancel-session"), "runtime was not cancellable"
        cancel_events = await asyncio.wait_for(cancel_task, timeout=30)
        cancel_finish = _finish(cancel_events)
        assert cancel_finish.cancelled or cancel_finish.reason == "aborted", cancel_finish

        summary["cases"] = {
            "command": {"text": command_text.splitlines()[0], "finish": command_finish.reason},
            "prompt": {
                "text": prompt_text,
                "usage": {"input": usage[-1].input_tokens, "output": usage[-1].output_tokens},
                "finish": prompt_finish.reason,
            },
            "multi_turn": {"turns": 2, "finish": second_finish.reason},
            "compaction": {"events": len(compactions)},
            "todo": {"items": len(todos[-1].items)},
            "tool": {
                "tool": tool_starts[0].name,
                "result_ok": not tool_results[-1].is_error,
                "finish": _finish(tool_events).reason,
            },
            "subagent": {
                "started": len(sub_started),
                "finished_during_turn": len(sub_finished),
                "finish": _finish(sub_events).reason,
            },
            "artifact": {
                "count": len(artifacts),
                "finish": _finish(artifact_events).reason,
            },
            "user_question": {
                "skipped_without_hang": True,
                "finish": _finish(ask_events).reason,
            },
            "cancel": {
                "cancelled": cancel_finish.cancelled,
                "reason": cancel_finish.reason,
            },
        }
        summary["ok"] = True
    finally:
        await runner.close()
        server.shutdown()
        server.server_close()
        if not args.keep:
            shutil.rmtree(root, ignore_errors=True)
        else:
            summary["kept"] = str(root)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dsh-bin",
        default=os.environ.get("XDSH_TEST_DSH_BIN", str(_DEFAULT_BIN)),
        help="official dsh/lib/bin.js or the bundled runtime executable",
    )
    parser.add_argument("--model", default="fake-model")
    parser.add_argument("--keep", action="store_true", help="keep the temporary DSH home")
    parser.add_argument("--json", action="store_true", help="print only the JSON summary")
    args = parser.parse_args()

    summary = asyncio.run(_run(args))
    print(json.dumps(summary, ensure_ascii=False, indent=2 if not args.json else None))
    return 0 if summary.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
