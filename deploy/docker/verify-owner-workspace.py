"""Isolated real-runner workspace-root write acceptance; no user files read."""

import asyncio
import json
import os
import shlex
import time
import uuid
from pathlib import Path

from xdsh.runners.dsh import DshRunner, DshRunnerConfig


async def main() -> None:
    key = uuid.uuid4().hex
    target = Path('/workspace') / ('xdsh-permission-acceptance-' + key + '.txt')
    home = Path('/state') / ('permission-acceptance-' + key)
    home.mkdir(mode=0o700)
    runner = DshRunner(DshRunnerConfig(
        dsh_home=home, model=os.environ['XDSH_LITELLM_MODEL'],
        runtime_command=tuple(shlex.split(os.environ['XDSH_DSH_RUNTIME_COMMAND'])),
        request_timeout_seconds=90,
    ))
    started = time.monotonic()
    try:
        code = f"from pathlib import Path; Path({str(target)!r}).write_text({key!r})"
        prompt = ('Use bash once to run this exact harmless isolated write test: python3 -c '
                  + shlex.quote(code) + '. Do not inspect any other files. Then reply DONE.')

        async def run() -> int:
            count = 0
            async for _ in runner.run(prompt, session_id='permission-' + key,
                                      cwd=Path('/workspace')):
                count += 1
            return count

        count = await asyncio.wait_for(run(), 100)
        passed = target.is_file() and target.read_text() == key
        print(json.dumps({'workspace_root_write': passed, 'events': count,
                          'seconds': round(time.monotonic() - started, 3)}))
        if not passed:
            raise SystemExit('Root write acceptance failed')
    finally:
        await runner.close()
        if target.is_file() and target.read_text() == key:
            target.unlink()


if __name__ == '__main__':
    asyncio.run(main())
