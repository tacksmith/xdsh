import ctypes
import os
import platform
import select
import shutil
import subprocess
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

from xdsh.ops import keep_awake as module
from xdsh.ops.bootstrap import initialize_xdsh


@pytest.mark.parametrize("system,ready", [("Darwin", True), ("Linux", True),
                                        ("Linux", False)])
def test_helpers_acknowledge_and_release(
    monkeypatch: pytest.MonkeyPatch, system: str, ready: bool,
) -> None:
    monkeypatch.setattr(platform, "system", lambda: system)
    monkeypatch.setattr(module, "constrained_host", lambda: False)
    monkeypatch.setattr(shutil, "which", lambda name: '/usr/bin/' + name)
    process = Mock()
    process.poll.return_value = None
    process.stdout.readline.return_value = b'READY\n' if ready else b''
    if system == 'Darwin':
        process.wait.side_effect = [subprocess.TimeoutExpired('probe', .15), None]
    spawn = Mock(return_value=process)
    monkeypatch.setattr(subprocess, 'Popen', spawn)
    monkeypatch.setattr(select, 'select', lambda *a: ([process.stdout], [], []))
    monkeypatch.setattr(threading, 'Thread', Mock())
    with module.KeepAwake('on') as guard:
        assert guard.status == ('requested' if ready else 'unavailable')
        command = spawn.call_args.args[0]
        if system == 'Darwin':
            assert command[1:] == ['-i', '-w', str(os.getpid())]
        else:
            assert '--what=idle' in command
            assert '--what=sleep' not in command
    process.stdin.close.assert_called()
    process.terminate.assert_called()
    process.stdout.close.assert_called()


def test_unexpected_helper_exit_is_visible(caplog: pytest.LogCaptureFixture) -> None:
    guard = module.KeepAwake('on')
    guard.process = Mock()
    guard._watch()
    assert guard.status == 'unavailable'
    assert 'host may sleep' in caplog.text


def test_off_never_starts_helper(monkeypatch: pytest.MonkeyPatch) -> None:
    spawn = Mock(side_effect=AssertionError("must not spawn"))
    monkeypatch.setattr(subprocess, "Popen", spawn)
    with module.KeepAwake("off") as guard:
        assert guard.status == "off"
    spawn.assert_not_called()


def test_bad_mode() -> None:
    with pytest.raises(ValueError):
        module.KeepAwake("sometimes")


def test_container_does_not_claim_host_protection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setattr(module, "constrained_host", lambda: True)
    with module.KeepAwake("on") as guard:
        assert guard.status == "unavailable"


@pytest.mark.parametrize("system", ["Darwin", "Linux", "Unknown"])
def test_missing_support_is_nonfatal(monkeypatch: pytest.MonkeyPatch, system: str) -> None:
    monkeypatch.setattr(platform, "system", lambda: system)
    monkeypatch.setattr(module, "constrained_host", lambda: False)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with module.KeepAwake("on") as guard:
        assert guard.status == "unavailable"


@pytest.mark.parametrize("success", [True, False])
def test_windows_thread_assertion_restored(
    monkeypatch: pytest.MonkeyPatch, success: bool,
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    kernel = Mock()
    kernel.SetThreadExecutionState.return_value = 0x80000000 if success else 0
    monkeypatch.setattr(ctypes, "WinDLL", lambda *a, **k: kernel, raising=False)
    with module.KeepAwake("on") as guard:
        assert guard.status == ("requested" if success else "unavailable")
    calls = [c.args[0] for c in kernel.SetThreadExecutionState.call_args_list]
    assert calls == ([0x80000001, 0x80000000] if success else [0x80000001])


@pytest.mark.parametrize("mode", ["on", "off"])
def test_installer_persists_choice_without_overwriting(tmp_path: Path, mode: str) -> None:
    root = tmp_path / 'install'
    initialize_xdsh(root, mode='telegram', write_env=True, keep_awake=mode)
    path = root / 'config' / 'telegram.env'
    before = path.read_text()
    assert f'XDSH_KEEP_AWAKE={mode}' in before
    initialize_xdsh(root, mode='telegram', write_env=True,
                    keep_awake='off' if mode == 'on' else 'on')
    assert path.read_text() == before
