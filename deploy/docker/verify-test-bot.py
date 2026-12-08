"""Read-only Bot identity/menu checks, plus an explicit once-only welcome.

Never calls getUpdates: do not compete with the running poller. Only the one
configured owner may receive the optional deployment confirmation.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

from xdsh.telegram.api import TelegramApiError, TelegramBotApi
from xdsh.telegram.service import _load_service_env


async def check(send: bool) -> None:
    values = _load_service_env(Path("/run/secrets/xdsh-telegram.env"))
    owners = values["XDSH_TELEGRAM_ALLOWED_USERS"].split(",")
    if len(owners) != 1:
        raise SystemExit("Probe requires exactly one explicitly configured owner")
    owner = int(owners[0])
    api = TelegramBotApi(
        values["XDSH_TELEGRAM_BOT_TOKEN"], proxy_url=os.environ["XDSH_TELEGRAM_PROXY_URL"]
    )
    identity = await api._call("getMe", {}, network_timeout_seconds=20)
    commands = await api._call("getMyCommands", {}, network_timeout_seconds=20)
    assert isinstance(identity, dict) and isinstance(commands, list)
    names = {item.get("command") for item in commands if isinstance(item, dict)}
    assert {"doctor", "model", "session", "reasoning", "thinking"} <= names
    result: dict[str, object] = {
        "identity_ok": True,
        "username": identity.get("username"),
        "menu_commands": len(commands),
        "required_commands": True,
    }
    try:
        chat = await api._call("getChat", {"chat_id": owner}, network_timeout_seconds=20)
        assert isinstance(chat, dict) and chat.get("type") == "private"
    except TelegramApiError as error:
        result.update(owner_chat_available=False, status_code=error.status_code)
        print(json.dumps(result))
        return
    result["owner_chat_available"] = True
    if send:
        marker = Path("/state/deployment-welcome-attempted")
        try:
            descriptor = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            result["welcome"] = "already_attempted_not_replayed"
        else:
            os.close(descriptor)
            await api.send_message(
                owner,
                "✅ Ubuntu 1080 XDSH RC2 測試實例已連線。\n"
                "僅授權你的帳號; 模型為 DeepSeek v4 Flash。\n"
                "請發送 /doctor 檢查, 或直接傳送一個小任務。",
            )
            result["welcome"] = "sent"
    print(json.dumps(result))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--send-once", action="store_true")
    try:
        asyncio.run(check(parser.parse_args().send_once))
    except TelegramApiError as error:
        print(
            json.dumps(
                {"passed": False, "error": type(error).__name__, "status_code": error.status_code}
            )
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
