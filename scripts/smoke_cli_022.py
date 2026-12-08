#!/usr/bin/env python3
"""One-shot CLI acceptance smoke for XDSH 0.2.

Runs the real product CLI (xdsh.ops.cli) against the official DSH 0.2 runtime
and a deterministic local provider. No live Bot, model credential, remote host
or production state is used.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import smoke_dsh022 as provider

from xdsh.ops.cli import main

REPLY = "Hello from the fake provider."


def run(argv: list[str]) -> tuple[int, str]:
    output = io.StringIO()
    code = 0
    try:
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            main(argv)
    except SystemExit as exc:
        code = int(exc.code or 0)
    return code, output.getvalue()


def main_smoke() -> dict[str, object]:
    server, port = provider._start_provider()
    root = Path(tempfile.mkdtemp(prefix="xdsh-cli-022-"))
    workspace = root / "workspace"
    workspace.mkdir()
    home = root / "dsh-home"
    state = root / "state"
    os.environ.update(
        {
            "XDSH_LITELLM_BASE_URL": f"http://127.0.0.1:{port}",
            "XDSH_LITELLM_API_KEY": "synthetic-cli-key",
            "XDSH_LITELLM_MODEL": "fake-model",
        }
    )
    launcher = provider._DEFAULT_BIN.resolve()
    command = f"/opt/homebrew/bin/node {launcher} --profile sdk"
    summary: dict[str, object] = {}
    try:
        code, output = run(
            [
                "--prompt",
                "Say hello.",
                "--runtime-command",
                command,
                "--dsh-home",
                str(home),
                "--workspace",
                str(workspace),
                "--state-root",
                str(state),
                "--model",
                "fake-model",
                "--provider",
                "litellm",
                "--progress",
                "never",
                "--task-timeout",
                "120",
            ]
        )
        assert code == 0, (code, output[-400:])
        assert REPLY in output, output[-400:]
        sessions = list((home / "sessions").rglob("session*.jsonl*"))
        assert sessions, "no persisted session log"
        state_files = [path for path in state.rglob("*") if path.is_file()]
        assert state_files, "no XDSH state written"
        summary = {
            "ok": True,
            "reply": REPLY,
            "session_logs": len(sessions),
            "state_files": len(state_files),
        }
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(root, ignore_errors=True)
    return summary


if __name__ == "__main__":
    print(json.dumps(main_smoke(), ensure_ascii=False))
