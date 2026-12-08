from __future__ import annotations

import asyncio

from xdsh.channels.base import ChannelMessage
from xdsh.channels.commands import (
    ChannelCommandRouter,
    parse_channel_command,
)


def _message(text: str, *, channel: str = "wechat") -> ChannelMessage:
    return ChannelMessage(
        channel=channel,  # type: ignore[arg-type]
        sender_id="user",
        conversation_id="conversation",
        text=text,
        message_id="message",
        reply_handle="reply",
    )


def test_parse_channel_command_is_transport_neutral() -> None:
    parsed = parse_channel_command("  /status@xdsh_bot   compact  ")

    assert parsed is not None
    assert parsed.name == "status"
    assert parsed.arguments == "compact"
    assert parse_channel_command("ordinary text") is None
    assert parse_channel_command("/not-valid!") is None


def test_same_command_router_can_serve_multiple_channels() -> None:
    router = ChannelCommandRouter()
    seen: list[str] = []

    async def status(message: ChannelMessage, arguments: str) -> str:
        seen.append(f"{message.channel}:{arguments}")
        return "🟢 ready"

    router.register("status", status)

    async def run() -> tuple[str | None, str | None]:
        first = await router.dispatch(_message("/status", channel="wechat"))
        second = await router.dispatch(_message("/status live", channel="discord"))
        return first, second

    assert asyncio.run(run()) == ("🟢 ready", "🟢 ready")
    assert seen == ["wechat:", "discord:live"]
    assert router.names == ("status",)
