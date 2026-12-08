"""Read-only API timing: no update polling, message text or credential output."""

import asyncio
import json
import os
import time
from pathlib import Path

from xdsh.telegram.api import TelegramApiError, TelegramBotApi
from xdsh.telegram.service import _load_service_env


async def main() -> None:
    values = _load_service_env(Path("/run/secrets/xdsh-telegram.env"))
    api = TelegramBotApi(
        values["XDSH_TELEGRAM_BOT_TOKEN"],
        proxy_url=os.environ["XDSH_TELEGRAM_PROXY_URL"],
    )
    for method in ("getMe", "getMyCommands", "getMe"):
        start = time.monotonic()
        ok = True
        try:
            await api._call(method, {}, network_timeout_seconds=15)
        except TelegramApiError:
            ok = False
        print(json.dumps({"method": method, "ok": ok,
                          "seconds": round(time.monotonic() - start, 3)}), flush=True)
    pooled = TelegramBotApi(
        values["XDSH_TELEGRAM_BOT_TOKEN"],
        proxy_url=os.environ["XDSH_TELEGRAM_PROXY_URL"], pooled=True,
    )
    try:
        for _ in range(3):
            start = time.monotonic()
            ok = False
            try:
                await pooled.get_me()
                ok = True
            except TelegramApiError:
                pass
            print(json.dumps({"transport": "pooled", "ok": ok,
                              "seconds": round(time.monotonic() - start, 3)}), flush=True)
    finally:
        await pooled.aclose()


if __name__ == "__main__":
    asyncio.run(main())
