#!/usr/bin/env python3
"""Cross-runner resume smoke for XDSH 0.2.

Proves that a second DshRunner process can continue the same product session
after the first runner closes, using XDSH's bounded resume context and a fresh
DSH session generation (no DSH session-ID collision).
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import smoke_dsh022 as provider

from xdsh.runners.dsh import DshRunner, DshRunnerConfig

REPLY = "Hello from the fake provider."


async def _runner(home: Path) -> DshRunner:
    return DshRunner(
        DshRunnerConfig(
            dsh_home=home,
            model="fake-model",
            provider="litellm",
            runtime_command=(
                "node",
                str(provider._DEFAULT_BIN.resolve()),
                "--profile",
                "sdk",
            ),
            context_window=32768,
            model_max_tokens=4096,
        ),
        route_verifier=provider._Allow(),
    )


async def run_smoke() -> dict[str, object]:
    server, port = provider._start_provider()
    root = Path(tempfile.mkdtemp(prefix="xdsh-resume-022-"))
    workspace = root / "workspace"
    workspace.mkdir()
    home = root / "dsh-home"
    os.environ["XDSH_LITELLM_BASE_URL"] = f"http://127.0.0.1:{port}"
    os.environ["XDSH_LITELLM_API_KEY"] = "synthetic-resume-key"
    summary: dict[str, object] = {}
    try:
        first = await _runner(home)
        try:
            events = await provider._collect(
                first, "Say hello.", "resume-session", workspace
            )
            assert provider._finish(events).reason == "completed"
        finally:
            await first.close()

        second = await _runner(home)
        try:
            resumed = await provider._collect(
                second,
                "Continue.",
                "resume-session",
                workspace,
                resume_context=f"Earlier assistant reply: {REPLY}",
            )
            assert provider._finish(resumed).reason == "completed"
        finally:
            await second.close()

        assert len(server.requests) == 2, len(server.requests)
        assert REPLY.encode() in server.requests[1], "resume context not delivered"
        summary = {
            "ok": True,
            "model_requests": len(server.requests),
            "resume_context_delivered": True,
            "finish": provider._finish(resumed).reason,
        }
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(root, ignore_errors=True)
    return summary


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_smoke()), ensure_ascii=False))
