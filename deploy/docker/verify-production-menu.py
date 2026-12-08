"""Read-only production Bot API and command-menu verification."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping, Sequence
from typing import cast

from xdsh.telegram.api import TelegramBotApi
from xdsh.telegram.commands import DEFAULT_COMMAND_CATALOG
from xdsh.telegram.config import TelegramConfig
from xdsh.telegram.service import TELEGRAM_BOT_COMMANDS


async def _verify() -> dict[str, object]:
    config = TelegramConfig.from_env()
    api = TelegramBotApi(
        config.token,
        base_url=config.api_base_url,
        proxy_url=config.proxy_url,
    )
    await api.get_me()
    # Release-only probe: read the Bot's registered state without changing it.
    raw = await api._call(
        "getMyCommands",
        {},
        network_timeout_seconds=15.0,
    )
    if not isinstance(raw, list):
        raise RuntimeError("getMyCommands returned a non-list result")
    items = tuple(_mapping(item) for item in cast(list[object], raw))
    if any(item is None for item in items):
        raise RuntimeError("getMyCommands returned an invalid command")
    commands = tuple(cast(Mapping[str, object], item) for item in items)
    names = tuple(item.get("command") for item in commands)
    expected_names = tuple(command.command for command in TELEGRAM_BOT_COMMANDS)
    if names != expected_names:
        raise RuntimeError("production command order differs from the packaged catalog")
    descriptions = {
        cast(str, item["command"]): cast(str, item.get("description"))
        for item in commands
    }
    compatibility_names = tuple(
        command.name
        for command in DEFAULT_COMMAND_CATALOG.commands
        if command.compatibility
    )
    if any("XDSH 相容" not in descriptions[name] for name in compatibility_names):
        raise RuntimeError("production compatibility labels are incomplete")
    return {
        "status": "passed",
        "get_me": True,
        "commands": len(commands),
        "command_names": names,
        "compatibility_labels": len(compatibility_names),
    }


def _mapping(value: object) -> Mapping[str, object] | None:
    if not isinstance(value, dict):
        return None
    raw = cast(dict[object, object], value)
    if not all(isinstance(key, str) for key in raw):
        return None
    return cast(Mapping[str, object], raw)


def main(argv: Sequence[str] | None = None) -> None:
    if argv:
        raise SystemExit("this verification accepts no arguments")
    print(json.dumps(asyncio.run(_verify()), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
