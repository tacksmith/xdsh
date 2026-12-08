"""Real RC2/model handoff acceptance with an in-memory Telegram transport.

No Bot API or user chats are contacted. Run only in the isolated test container
through rc2-test-entry.py. Reports metadata, not model text or credentials.
"""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import tempfile
import time
from collections.abc import AsyncIterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from xdsh.core.events import FinishEvent, RunnerEventT, ToolStartEvent
from xdsh.core.run_guard import RunGuardPolicy
from xdsh.runners.dsh import DshRunner, DshRunnerConfig
from xdsh.telegram.api import TelegramBotCommand
from xdsh.telegram.config import TelegramConfig
from xdsh.telegram.service import TelegramService


class Transport:
    def __init__(self) -> None:
        self.messages: list[str] = []
        self.answers: list[str] = []

    async def get_me(self) -> None:
        pass

    async def set_commands(
        self,
        commands: Sequence[TelegramBotCommand],
        *,
        chat_id: int | None = None,
    ) -> None:
        pass

    async def get_updates(
        self,
        *,
        offset: int | None,
        timeout_seconds: int,
    ) -> tuple[Mapping[str, object], ...]:
        raise AssertionError("This test must not poll Telegram")

    async def send_document(self, chat_id: int, filename: str, content: bytes) -> None:
        raise AssertionError("Unexpected file delivery in a text-only test")

    async def download_file(self, file_id: str, *, max_bytes: int) -> bytes:
        raise AssertionError("Unexpected file download")

    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> int:
        self.messages.append(text)
        return len(self.messages)

    async def edit_message(self, chat_id: int, message_id: int, text: str) -> None:
        self.messages[message_id - 1] = text

    async def send_markdown(self, chat_id: int, text: str) -> None:
        self.answers.append(text)

    async def send_chat_action(self, chat_id: int, action: str) -> None:
        pass

    async def answer_callback_query(self, callback_query_id: str) -> None:
        pass


class ObservedRunner(DshRunner):
    def __init__(self, config: DshRunnerConfig) -> None:
        super().__init__(config)
        self.first_tool = asyncio.Event()
        self.calls: list[tuple[str, str]] = []
        self.finishes: list[FinishEvent] = []

    async def run(self, task: str, **kwargs: Any) -> AsyncIterator[RunnerEventT]:
        self.calls.append((task, kwargs["session_id"]))
        async for event in super().run(task, **kwargs):
            if isinstance(event, ToolStartEvent):
                self.first_tool.set()
            if isinstance(event, FinishEvent):
                self.finishes.append(event)
            yield event


def message(text: str, identifier: int) -> dict[str, object]:
    return {
        "update_id": identifier,
        "message": {
            "message_id": identifier,
            "chat": {"id": 42},
            "from": {"id": 7},
            "text": text,
        },
    }


async def case(kind: str) -> dict[str, object]:
    root = Path(tempfile.mkdtemp(prefix=f"handoff-{kind}-", dir="/state"))
    command = tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"]))
    model = os.environ["XDSH_LITELLM_MODEL"]
    runner = ObservedRunner(
        DshRunnerConfig(
            dsh_home=root / "dsh-home",
            model=model,
            runtime_command=command,
            max_tokens=2048,
            request_timeout_seconds=100,
        )
    )
    transport = Transport()
    config = TelegramConfig(
        token="isolated-in-memory-transport",
        allowed_user_ids=frozenset({7}),
        state_root=root,
        workspace_root=root / "workspaces",
        dsh_home=root / "dsh-home",
        model=model,
        runtime_command=command,
        litellm_base_url=os.environ["XDSH_LITELLM_BASE_URL"],
        task_timeout_seconds=120,
        run_guard_policy=RunGuardPolicy(max_model_steps=12, max_tool_calls=12),
    )
    service = TelegramService(config, api=transport, runner=runner)
    started = time.monotonic()
    try:
        original = (
            "Isolated handoff test A. Use Bash to execute sleep 40 once, "
            "then answer exactly A_DONE. If this task is resumed after an interruption, "
            "do not repeat sleep; answer A_DONE immediately. No other tools or work."
        )
        amendment = (
            "Amend task A now: do not sleep again. Replace its final answer with "
            "MERGE_DONE only. Do not call any tools."
            if kind == "merge"
            else "Independent urgent task B: reply exactly B_DONE. Do not use any tools."
        )
        await service.handle_update(message(original, 1))
        await asyncio.wait_for(runner.first_tool.wait(), timeout=90)
        await service.handle_update(message(amendment, 2))
        queued = service._delivery.queued(42)
        assert len(queued) == 1, "B was not queued during A"
        before_switch = time.monotonic()
        await asyncio.wait_for(
            service.handle_update(
                {
                    "update_id": 3,
                    "callback_query": {
                        "id": f"test-{kind}",
                        "from": {"id": 7},
                        "message": {"chat": {"id": 42}},
                        "data": f"queue.{kind}.{queued[0].id}",
                    },
                }
            ),
            timeout=20,
        )
        switch_seconds = time.monotonic() - before_switch
        await asyncio.wait_for(service.wait_idle(), timeout=180)
        expected_calls = 2 if kind == "merge" else 3
        assert len(runner.calls) == expected_calls, json.dumps(
            {
                "error": "incorrect execution-segment count",
                "calls": len(runner.calls),
                "finishes": [(str(f.reason), f.cancelled) for f in runner.finishes],
                "held": [h.state for h in service._delivery.held_handoffs(42)],
            }
        )
        assert len({sid for _, sid in runner.calls}) == 1, "session changed"
        assert runner.finishes[0].cancelled, "A finished instead of being interrupted"
        successful = [f.final_text for f in runner.finishes if not f.cancelled]
        if kind == "merge":
            assert original in runner.calls[1][0] and amendment in runner.calls[1][0]
            assert successful and "MERGE_DONE" in successful[-1], "amendment not applied"
        else:
            assert len(successful) == 2 and "B_DONE" in successful[0]
            assert "A_DONE" in successful[1], "A did not resume after B"
        assert not service._delivery.held_handoffs(42), "handoff remained unresolved"
        return {
            "case": kind,
            "passed": True,
            "segments": len(runner.calls),
            "same_session": True,
            "switch_seconds": round(switch_seconds, 2),
            "elapsed_seconds": round(time.monotonic() - started, 2),
            "transport": "in-memory",
            "runtime": "real-rc2",
            "provider": "real",
        }
    finally:
        await service.shutdown()


async def main() -> None:
    for kind in ("merge", "interrupt"):
        print(json.dumps(await asyncio.wait_for(case(kind), timeout=300)), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
