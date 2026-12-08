"""Isolated real DSH/MCP search acceptance; no Telegram sends or user file reads."""

import asyncio
import json
import os
import secrets
import shlex
import time
import uuid
from pathlib import Path

from xdsh.core.events import FinishEvent, ToolStartEvent
from xdsh.core.external import CredentialRef
from xdsh.core.external_gateway import RestrictedMcpGateway
from xdsh.core.external_runtime import ExternalClients
from xdsh.core.public_web import PublicWebClient
from xdsh.ops.external_gateway import LoopbackMcpHttpServer
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


async def main() -> None:
    os.environ['XDSH_INTERNAL_MCP_ENABLED'] = '1'
    os.environ['XDSH_INTERNAL_MCP_CREDENTIAL_ENV'] = 'XDSH_WEB_PROBE_TOKEN'
    os.environ['XDSH_WEB_PROBE_TOKEN'] = secrets.token_urlsafe(32)
    public = PublicWebClient(proxy=os.environ.get('XDSH_TELEGRAM_PROXY_URL'))
    gateway = LoopbackMcpHttpServer(
        RestrictedMcpGateway(ExternalClients(public_web=public)), bind_host='127.0.0.1',
        port=0, credential=CredentialRef('XDSH_WEB_PROBE_TOKEN'), request_timeout_seconds=60,
    )
    os.environ['XDSH_INTERNAL_MCP_PORT'] = str(gateway.port)
    gateway.start()
    key = uuid.uuid4().hex[:12]
    root = Path('/workspace') / ('web-agent-probe-' + key)
    root.mkdir(mode=0o700)
    home = Path('/state') / ('web-agent-probe-' + key)
    home.mkdir(mode=0o700)
    runner = DshRunner(DshRunnerConfig(
        dsh_home=home, model=os.environ['XDSH_LITELLM_MODEL'],
        runtime_command=tuple(shlex.split(os.environ['XDSH_DSH_RUNTIME_COMMAND'])),
        request_timeout_seconds=180,
    ))
    started = time.monotonic()
    tools: list[str] = []
    answer = ''

    async def task() -> None:
        nonlocal answer
        async for event in runner.run(
            'Use the available web_search MCP tool to search for Python official documentation. '
            'Then use web_fetch to read one python.org official result. Do not use bash, files '
            'or Skills. Reply briefly with the official URL and one fact from the fetched page.',
            session_id='web-probe-' + key, cwd=root,
        ):
            if isinstance(event, ToolStartEvent):
                tools.append(event.name)
            if isinstance(event, FinishEvent):
                answer = event.final_text

    try:
        await asyncio.wait_for(task(), 180)
        passed = (any('web_search' in tool for tool in tools)
                  and any('web_fetch' in tool for tool in tools) and 'python.org' in answer)
        print(json.dumps({'passed': passed, 'tools': tools,
                          'seconds': round(time.monotonic() - started, 3),
                          'answer_characters': len(answer)}))
        if not passed:
            raise SystemExit('DSH tool search/read acceptance failed')
    finally:
        await runner.close()
        gateway.close()


if __name__ == '__main__':
    asyncio.run(main())
