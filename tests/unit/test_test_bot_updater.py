"""Deployment argv regression: never duplicate the image's secret-loading entry."""
import json
import runpy
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize('entrypoint,cmd', [
    (['python3'], ['/app/entrypoint.py', 'xdsh-test', 'python3', '/bot.py']),
    (['python3', '/app/entrypoint.py', 'xdsh-test'], ['python3', '/bot.py']),
])
def test_update_preserves_actual_launch_argv(
    monkeypatch: pytest.MonkeyPatch, entrypoint: list[str], cmd: list[str],
) -> None:
    calls: list[list[str]] = []
    spec = {'HostConfig': {'NetworkMode': 'test', 'Tmpfs': {}, 'ExtraHosts': []},
            'Config': {'Env': [], 'Entrypoint': entrypoint, 'Cmd': cmd},
            'Mounts': [{'Type': 'bind', 'Source': '/fake/key',
                        'Destination': '/run/secrets/xdsh-stt-token', 'RW': False}]}

    def output(args: list[str], **kwargs: object) -> str:
        return json.dumps([spec]) if args[1] == 'inspect' else '0'

    def run(args: list[str], **kwargs: object) -> None:
        calls.append(args)

    monkeypatch.setattr(subprocess, 'check_output', output)
    monkeypatch.setattr(subprocess, 'run', run)
    module = runpy.run_path(str(Path(__file__).resolve().parents[2]
                               / 'deploy/docker/update-test-bot-image.py'))
    module['main']()
    create = next(args for args in calls if args[:2] == ['docker', 'create'])
    tail = create[create.index('--entrypoint') + 1:]
    assert tail[0] == 'python3'
    assert tail[2:] == ['/app/entrypoint.py', 'xdsh-test', 'python3', '/bot.py']
    assert sum('/run/secrets/xdsh-stt-token' in arg for arg in create) == 1
