"""One explicitly labelled test reply; no historic reply or task is replayed."""

import asyncio
import json
import os
import time
from pathlib import Path

from xdsh.ops.bootstrap import parse_env_file
from xdsh.telegram.api import TelegramBotApi


async def main() -> None:
    environment = dict(os.environ)
    environment.update(parse_env_file(Path('/run/secrets/xdsh-telegram.env')))
    # Use the temporary loopback proxy created for this probe, not persisted config.
    environment['XDSH_TELEGRAM_PROXY_URL'] = os.environ['XDSH_TELEGRAM_PROXY_URL']
    owners = environment['XDSH_TELEGRAM_ALLOWED_USERS'].split(',')
    if len(owners) != 1:
        raise SystemExit('Probe requires exactly one authorized test owner')
    api = TelegramBotApi(environment['XDSH_TELEGRAM_BOT_TOKEN'],
                         proxy_url=environment['XDSH_TELEGRAM_PROXY_URL'], pooled=True)
    try:
        started = time.monotonic()
        await api.send_markdown(int(owners[0]),
                                '**XDSH 发送链路验证**\n这是一条测试消息, 无需操作。')
        print(json.dumps({'rich_reply': 'acknowledged',
                          'seconds': round(time.monotonic() - started, 3)}))
    finally:
        await api.aclose()


if __name__ == '__main__':
    asyncio.run(main())
