"""The native launcher exposes installed commands without shell activation."""

import os
import runpy
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("command", ["cli", "telegram", "gateway"])
def test_mac_launcher_puts_own_console_scripts_on_child_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str,
) -> None:
    source_root = Path(__file__).resolve().parents[2]
    launcher = source_root / "xdsh-mac/run.py"
    if not launcher.is_file():
        # The live deployment stays at the repository root, outside the
        # versioned source tree.
        launcher = source_root.parent / "xdsh-mac/run.py"
    launch = runpy.run_path(str(launcher))
    launch["main"].__globals__.update(ROOT=tmp_path, parse_env_file=lambda path: {
        "XDSH_LITELLM_API_KEY": "synthetic-local-access-key",
        "XDSH_LITELLM_MODEL": "synthetic-model",
        "XDSH_TELEGRAM_BOT_TOKEN": "synthetic-bot",
        "XDSH_TELEGRAM_ALLOWED_USERS": "7",
    })
    captured: list[str] = []

    def exec_stub(executable: str, argv: list[str], env: dict[str, str]) -> None:
        captured.append(env["PATH"])
        raise RuntimeError("exec intercepted")

    monkeypatch.setattr(sys, "argv", ["run.py", command])
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setattr(os, "execve", exec_stub)
    with pytest.raises(RuntimeError, match="exec intercepted"):
        launch["main"]()
    assert captured == [str(tmp_path / ".venv/bin") + os.pathsep + "/usr/bin:/bin"]
