"""Reproduce live launch settings with isolated state, no user task or Telegram sends."""
import asyncio
import dataclasses
import json
import os
import sys
import tempfile
from pathlib import Path

from xdsh.runners.dsh import DshRunner
from xdsh.telegram.config import TelegramConfig
from xdsh.telegram.service import _dsh_runner_config


async def main():
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            command = proc.joinpath('cmdline').read_bytes().split(b'\0')
            if b'xdsh-telegram' not in [Path(p.decode()).name.encode() for p in command if p]:
                continue
            entries = proc.joinpath('environ').read_bytes().split(b'\0')
        except (OSError, UnicodeError):
            continue
        env = dict(item.decode().split('=', 1) for item in entries if b'=' in item)
        if 'XDSH_LITELLM_API_KEY' in env:
            os.environ.update(env)
            break
    else:
        raise SystemExit('Live runtime environment unavailable')
    from xdsh.telegram.service import _load_service_env
    os.environ.update(_load_service_env(Path('/run/secrets/xdsh-telegram.env')))
    config = TelegramConfig.from_env()
    if '--retry-initialize' in sys.argv:
        import time

        import xdsh.runners.sdk as sdk
        original = sdk._OfficialHarnessAdapter.start
        def diagnostic_start(self):
            try:
                return original(self)
            except Exception as error:
                if 'no adapter registered for provider' not in str(error):
                    raise
                print(json.dumps({'first_initialize': type(error).__name__}))
                time.sleep(1)
                return original(self)
        sdk._OfficialHarnessAdapter.start = diagnostic_start
    if '--no-mcp' in sys.argv:
        os.environ['XDSH_INTERNAL_MCP_ENABLED'] = '0'
    print(json.dumps({'runtime_command': config.runtime_command,
                      'provider': config.provider, 'model': config.model,
                      'mcp_enabled': os.environ.get('XDSH_INTERNAL_MCP_ENABLED')}))
    root = Path(tempfile.mkdtemp(prefix='startup-probe-', dir='/state'))
    runner = DshRunner(dataclasses.replace(_dsh_runner_config(config), dsh_home=root))
    try:
        await runner._runtime_for(session_id='startup-probe', cwd=Path('/workspace'),
                                  model=config.model, reasoning_effort='medium',
                                  system_prompt='Isolated startup verification.')
        print(json.dumps({'startup': 'passed'}))
        if '--run-smoke' in sys.argv or '--web-smoke' in sys.argv:
            from xdsh.core.events import ErrorEvent, FinishEvent, ToolStartEvent
            result = ''
            tool_names = []
            web = '--web-smoke' in sys.argv
            prompt = ('Use web_search for Python official documentation, then web_fetch on '
                      'one python.org result. Reply with its URL and one fact. No other tools.'
                      if web else 'Reply exactly STARTUP_OK. Do not call any tools.')
            async for event in runner.run(
                prompt,
                session_id='startup-probe', cwd=Path('/workspace'),
                system_prompt='Isolated startup verification.',
            ):
                if isinstance(event, ErrorEvent):
                    raise RuntimeError(event.code)
                if isinstance(event, FinishEvent):
                    result = event.final_text
                if isinstance(event, ToolStartEvent):
                    tool_names.append(event.name)
            if web:
                assert 'python.org' in result and all(
                    any(name in tool for tool in tool_names)
                    for name in ('web_search', 'web_fetch'))
            else:
                assert result.strip() == 'STARTUP_OK', 'Smoke output mismatch'
            print(json.dumps({'model_task': 'passed', 'tools': tool_names}))
    except Exception as error:
        from xdsh.core.product_control import safe_exception_text
        chain = []
        while error is not None and len(chain) < 6:
            chain.append({'type': type(error).__name__, 'message': safe_exception_text(error)})
            error = error.__cause__
        print(json.dumps({'startup': 'failed', 'chain': chain}))
        raise SystemExit(1) from None
    finally:
        await runner.close()


async def bounded():
    await asyncio.wait_for(main(), 180)


asyncio.run(bounded())
