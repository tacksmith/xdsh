"""Credential-free preflight for ordered Telegram terminal delivery recovery."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

from xdsh.core.delivery import DeliveryMessage, DurableDeliveryLedger
from xdsh.core.events import FinishEvent, RunnerEventT
from xdsh.telegram.api import InlineKeyboardMarkup
from xdsh.telegram.config import TelegramConfig
from xdsh.telegram.render import TurnRenderer
from xdsh.telegram.service import TelegramService


class _IdFactory:
    def __init__(self, *values: str) -> None:
        self._values = iter(values)

    def __call__(self) -> str:
        return next(self._values)


class _UnusedRunner:
    def run(
        self,
        task: str,
        *,
        session_id: str,
        cwd: Path,
        model: str | None = None,
        reasoning_effort: str = "off",
        fallback: str | None = None,
        system_prompt: str | None = None,
        resume_context: str | None = None,
    ) -> AsyncIterator[RunnerEventT]:
        del (
            task,
            session_id,
            cwd,
            model,
            reasoning_effort,
            fallback,
            system_prompt,
            resume_context,
        )
        raise AssertionError("preflight must not start a runner")

    async def cancel(self, session_id: str) -> bool:
        del session_id
        return False

    async def reset(self, session_id: str) -> None:
        del session_id

    async def close(self) -> None:
        return None


class _RecordingApi:
    def __init__(self) -> None:
        self.messages: list[str] = []

    async def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        reply_markup: InlineKeyboardMarkup | None = None,
    ) -> int:
        del chat_id, reply_markup
        self.messages.append(text)
        return len(self.messages)

    async def send_markdown(self, chat_id: int, text: str) -> None:
        del chat_id
        self.messages.append(text)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    return parser


async def _run(root: Path) -> dict[str, object]:
    state_root = root.resolve() / "state"
    workspace_root = root.resolve() / "workspace"
    dsh_home = state_root / "dsh-home"
    for path in (state_root, workspace_root, dsh_home):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)

    api = _RecordingApi()
    ledger = DurableDeliveryLedger(
        state_root / "telegram",
        id_factory=_IdFactory("a1b2c3d4", "b2c3d4e5", "c3d4e5f6"),
    )
    service = TelegramService(
        TelegramConfig(
            token="unused-preflight-token",
            allowed_user_ids=frozenset({7}),
            state_root=state_root,
            workspace_root=workspace_root,
            dsh_home=dsh_home,
            litellm_base_url="http://127.0.0.1:4000",
            model="preflight-model",
            runtime_command=("dsh-runtime",),
        ),
        api=api,  # type: ignore[arg-type]
        runner=_UnusedRunner(),  # type: ignore[arg-type]
        delivery=ledger,
    )

    renderer = TurnRenderer(max_answer_chars=1_000, show_reasoning=True)
    renderer.accept(
        FinishEvent(session_id="preflight", reason="completed", final_text="answer")
    )
    terminal = service._terminal_messages(
        renderer,
        outcome="completed",
        error_text=None,
    )
    assert terminal[0] == DeliveryMessage("markdown", "answer")
    assert terminal[1].kind == "text"

    turn = ledger.begin_direct(
        chat_id=42,
        session_key="main",
        session_id="preflight",
        prompt="task",
    )
    answer = ledger.finish(
        turn.id,
        outcome="completed",
        partial_text="answer",
        messages=(DeliveryMessage("markdown", "answer"),),
    )[0]
    ledger.claim_delivery(42, answer.id)
    ledger.abandon_delivery(42, answer.id)
    await service._deliver_pending_chats()

    assert len(ledger.unknown_outbox(42)) == 1
    assert ledger.pending_outbox(42) == ()
    assert len(api.messages) == 1
    return {
        "status": "passed",
        "answer_first": True,
        "poll_recovery_flush": True,
        "unknown_original_replayed": False,
    }


def main(argv: Sequence[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    print(json.dumps(asyncio.run(_run(args.root)), sort_keys=True))


if __name__ == "__main__":
    main()
