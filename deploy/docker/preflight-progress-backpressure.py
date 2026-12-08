"""Isolated full-service latency probe; never connects to a Telegram bot.

Default: replay 200 chunks with a virtual three-second Telegram RTT.
--model: use the real DSH/LiteLLM route and a slow, recording Telegram adapter.
Only timings, counts and marker checks are emitted, never model/tool content.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import time
from collections.abc import AsyncIterator
from pathlib import Path

from xdsh.core.events import (
    ErrorEvent,
    FinishEvent,
    RunnerEventT,
    TextEvent,
    ToolResultEvent,
    ToolStartEvent,
)
from xdsh.core.runner import ReasoningEffort
from xdsh.runners.dsh import DshRunner
from xdsh.telegram.api import InlineKeyboardMarkup
from xdsh.telegram.config import TelegramConfig
from xdsh.telegram.service import TelegramService, _dsh_runner_config


class _Clock:
    def __init__(self, *, live: bool) -> None:
        self.live = live
        self.virtual = 10.0

    def __call__(self) -> float:
        return time.monotonic() if self.live else self.virtual

    async def network(self) -> None:
        if self.live:
            await asyncio.sleep(3.0)
        else:
            self.virtual += 3.0
            await asyncio.sleep(0)


class _SlowRecordingApi:
    def __init__(self, clock: _Clock) -> None:
        self.clock = clock
        self.progress_requests = 0
        self.edits = 0
        self.first_progress_at: float | None = None
        self.answer_at: float | None = None
        self.answer_ok = False

    async def send_message(
        self, chat_id: int, text: str, *, reply_markup: InlineKeyboardMarkup | None = None,
    ) -> int:
        self.progress_requests += 1
        await self.clock.network()
        if self.first_progress_at is None:
            self.first_progress_at = self.clock()
        return self.progress_requests

    async def edit_message(self, chat_id: int, message_id: int, text: str) -> None:
        self.progress_requests += 1
        self.edits += 1
        await self.clock.network()

    async def send_markdown(self, chat_id: int, text: str) -> None:
        self.answer_at = self.clock()
        self.answer_ok = "XDSH_LATENCY_OK" in text


class _ProbeRunner:
    def __init__(self, config: TelegramConfig, *, live: bool) -> None:
        self.inner = DshRunner(_dsh_runner_config(config)) if live else None
        self.tools = 0
        self.errors = 0

    async def run(
        self, task: str, *, session_id: str, cwd: Path,
        model: str | None = None, reasoning_effort: ReasoningEffort = "off",
        fallback: str | None = None, system_prompt: str | None = None,
        resume_context: str | None = None,
    ) -> AsyncIterator[RunnerEventT]:
        if self.inner is not None:
            async for event in self.inner.run(
                task, session_id=session_id, cwd=cwd, model=model,
                reasoning_effort=reasoning_effort, fallback=fallback,
                system_prompt=system_prompt, resume_context=resume_context,
            ):
                self.tools += isinstance(event, ToolStartEvent)
                self.errors += isinstance(event, ErrorEvent)
                yield event
            return
        yield ToolStartEvent(session_id=session_id, call_id="one", name="read")
        self.tools += 1
        for i in range(200):
            yield TextEvent(session_id=session_id, text=f"chunk {i}\n")
        yield ToolResultEvent(session_id=session_id, call_id="one", name="read")
        yield FinishEvent(
            session_id=session_id, reason="completed", final_text="XDSH_LATENCY_OK",
        )

    async def cancel(self, session_id: str) -> bool:
        return await self.inner.cancel(session_id) if self.inner is not None else True

    async def reset(self, session_id: str) -> None:
        if self.inner is not None:
            await self.inner.reset(session_id)

    async def close(self) -> None:
        if self.inner is not None:
            await self.inner.close()


async def _run(root: Path, model: str | None) -> dict[str, object]:
    # Reject reuse: a probe must never touch a real conversation or workspace.
    root = root.resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    config = TelegramConfig(
        token="unused-preflight-token", allowed_user_ids=frozenset({7}),
        state_root=root / "state", workspace_root=root / "workspace",
        dsh_home=root / "state" / "dsh-home", litellm_base_url="http://127.0.0.1:4000",
        model=model or "preflight-model", progress_update_seconds=2.0,
        runtime_command=tuple(shlex.split(os.environ.get(
            "XDSH_DSH_RUNTIME_COMMAND", "unused-preflight-runtime",
        ))),
    )
    clock = _Clock(live=model is not None)
    api = _SlowRecordingApi(clock)
    runner = _ProbeRunner(config, live=model is not None)
    service = TelegramService(
        config, api=api, runner=runner, clock=clock,  # type: ignore[arg-type]
    )
    started = clock()
    try:
        await service.handle_update({
            "update_id": 1,
            "message": {
                "message_id": 1, "from": {"id": 7}, "chat": {"id": 42, "type": "private"},
                "text": (
                    "Use the bash tool once to run printf 'XDSH_LATENCY_TOOL_OK\\n' "
                    "in the current isolated directory, then reply exactly XDSH_LATENCY_OK. "
                    "Do not inspect other directories, install software, use the network "
                    "or create background tasks."
                ),
            },
        })
        await asyncio.wait_for(service.wait_idle(), timeout=240.0)
        passed = api.answer_ok and runner.errors == 0 and runner.tools > 0
        if model is None:
            passed = passed and api.edits <= 3 and clock() - started < 20.0
        metrics = service._metrics.summary(since=0.0)
        return {
            "passed": passed,
            "mode": "live_dsh_slow_fake_telegram" if model else "virtual_rtt_replay",
            "answer_marker_ok": api.answer_ok, "tools": runner.tools, "errors": runner.errors,
            "progress_requests": api.progress_requests, "progress_edits": api.edits,
            "elapsed_seconds": round(clock() - started, 3),
            "answer_seconds": round(api.answer_at - started, 3) if api.answer_at else None,
            "first_model_event_ms": metrics.first_event_p95_ms,
            "cold_start_ms": metrics.cold_start_p95_ms,
            "first_progress_seconds": (
                round(api.first_progress_at - started, 3) if api.first_progress_at else None
            ),
            "telegram_network_used": False,
        }
    finally:
        await service.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--model")
    args = parser.parse_args()
    result = asyncio.run(_run(args.root, args.model))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
