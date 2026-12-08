#!/usr/bin/env python3
"""Run one real DSH turn through XDSH's durable background-job path."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
from collections.abc import Mapping, Sequence
from pathlib import Path

from xdsh.core.fallback import FallbackRunner
from xdsh.core.jobs import DurableJobBoard
from xdsh.core.metrics import RunMetricsStore
from xdsh.runners.dsh import DshRunner, DshRunnerConfig
from xdsh.telegram.api import (
    InlineKeyboardMarkup,
    TelegramBotCommand,
)
from xdsh.telegram.config import TelegramConfig
from xdsh.telegram.service import TelegramService


class _OfflineTelegramApi:
    """Capture product output without contacting Telegram or using a Bot token."""

    def __init__(self) -> None:
        self.messages: list[str] = []
        self.markdown: list[str] = []
        self._next_message_id = 1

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
        message_id = self._next_message_id
        self._next_message_id += 1
        self.messages.append(text)
        return message_id

    async def edit_message(self, chat_id: int, message_id: int, text: str) -> None:
        del chat_id, message_id
        self.messages.append(text)

    async def send_markdown(self, chat_id: int, text: str) -> None:
        del chat_id
        self.markdown.append(text)

    async def send_document(self, chat_id: int, filename: str, content: bytes) -> None:
        del chat_id, filename, content

    async def download_file(self, file_id: str, *, max_bytes: int) -> bytes:
        del file_id, max_bytes
        raise RuntimeError("offline smoke does not accept attachments")

    async def send_chat_action(self, chat_id: int, action: str) -> None:
        del chat_id, action

    async def answer_callback_query(self, callback_query_id: str) -> None:
        del callback_query_id


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--model", default=os.environ.get("XDSH_LITELLM_MODEL", ""))
    parser.add_argument(
        "--runtime-command",
        default=os.environ.get("XDSH_DSH_RUNTIME_COMMAND", ""),
    )
    parser.add_argument("--timeout", type=float, default=180.0)
    return parser


async def _run(args: argparse.Namespace) -> dict[str, object]:
    root = Path(args.root).expanduser().resolve()
    if root.exists():
        raise RuntimeError("smoke root must not already exist")
    if root == Path(root.anchor) or ".xclaude" in root.parts or ".dsh" in root.parts:
        raise RuntimeError("smoke root is unsafe")
    runtime_command = tuple(shlex.split(args.runtime_command))
    if not args.model.strip() or not runtime_command:
        raise RuntimeError("model and explicit rc.2 runtime command are required")
    base_url = os.environ.get("XDSH_LITELLM_BASE_URL", "").strip()
    if not base_url:
        raise RuntimeError("XDSH_LITELLM_BASE_URL is required")

    state_root = root / "state"
    workspace_root = root / "workspaces"
    config = TelegramConfig(
        token="offline-wave4-smoke-token",
        allowed_user_ids=frozenset({7}),
        state_root=state_root,
        workspace_root=workspace_root,
        dsh_home=state_root / "dsh-home",
        litellm_base_url=base_url,
        model=args.model,
        runtime_command=runtime_command,
        task_timeout_seconds=args.timeout,
        max_background_jobs=1,
    )
    board = DurableJobBoard(state_root / "telegram", max_parallel_jobs=1)
    metrics = RunMetricsStore(state_root / "telegram" / "background-smoke-metrics.sqlite3")
    api = _OfflineTelegramApi()
    runner = FallbackRunner(
        DshRunner(
            DshRunnerConfig(
                dsh_home=config.dsh_home,
                model=config.model,
                runtime_command=config.runtime_command,
                request_timeout_seconds=args.timeout,
            )
        )
    )
    service = TelegramService(
        config,
        api=api,
        runner=runner,
        jobs=board,
        metrics=metrics,
    )
    marker = "XDSH-WAVE4-BACKGROUND-SMOKE"
    update: Mapping[str, object] = {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "chat": {"id": 42},
            "from": {"id": 7},
            "text": (
                f'/background Reply with exactly "{marker}". '
                "Do not use a tool."
            ),
        },
    }
    try:
        await service.handle_update(update)
        await asyncio.wait_for(service.wait_idle(), timeout=args.timeout)
    finally:
        await service.shutdown()

    snapshot = board.snapshot(7, 42)
    summary = metrics.summary(since=0)
    if len(snapshot.jobs) != 1 or snapshot.jobs[0].status != "completed":
        raise RuntimeError("durable background job did not complete")
    job = snapshot.jobs[0]
    if marker not in job.result_text or marker not in "\n".join(api.markdown):
        raise RuntimeError("durable result or product delivery lost the marker")
    if not job.result_enqueued or (summary.total, summary.succeeded) != (1, 1):
        raise RuntimeError("durable result acknowledgement or metrics are incomplete")
    return {
        "passed": True,
        "job_status": job.status,
        "attempts": job.attempts,
        "result_enqueued": job.result_enqueued,
        "metrics": {"runs": summary.total, "succeeded": summary.succeeded},
        "job_database_mode": oct(board.path.stat().st_mode & 0o777),
        "telegram_network_calls": 0,
    }


def main() -> None:
    args = _parser().parse_args()
    if args.timeout <= 0:
        raise SystemExit("timeout must be positive")
    print(json.dumps(asyncio.run(_run(args)), sort_keys=True))


if __name__ == "__main__":
    main()
