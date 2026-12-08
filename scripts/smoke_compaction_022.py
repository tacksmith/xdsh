#!/usr/bin/env python3
"""Deterministic automatic-pressure compaction smoke for XDSH 0.2.

DSH defaults compaction headroom to 64K, which exceeds a small context window
and silently disables automatic compaction. XDSH's overlay now ties
headroomTokens to the configured model budget; this script proves the pressure
path actually runs.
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

from xdsh.core.events import CompactionEvent
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


async def run_smoke() -> dict[str, object]:
    launcher = provider._DEFAULT_BIN.resolve()
    server, port = provider._start_provider()
    root = Path(tempfile.mkdtemp(prefix="xdsh-compact-022-"))
    workspace = root / "workspace"
    workspace.mkdir()
    home = root / "dsh-home"
    os.environ["XDSH_LITELLM_BASE_URL"] = f"http://127.0.0.1:{port}"
    os.environ["XDSH_LITELLM_API_KEY"] = "synthetic-compaction-key"
    config = DshRunnerConfig(
        dsh_home=home,
        model="fake-model",
        runtime_command=("node", str(launcher), "--profile", "sdk"),
        context_window=32768,
        model_max_tokens=4096,
        auto_compaction_threshold_tokens=3000,
    )
    runner = DshRunner(config, route_verifier=provider._Allow())
    summary: dict[str, object] = {}
    try:
        warm = await provider._collect(runner, "warm up", "compact-session", workspace)
        assert provider._finish(warm).reason == "completed"
        long_text = "word " * 6000
        long_turn = await provider._collect(
            runner, long_text, "compact-session", workspace
        )
        assert provider._finish(long_turn).reason == "completed"
        after = await provider._collect(runner, "Say hello.", "compact-session", workspace)
        compactions = [event for event in after if isinstance(event, CompactionEvent)]
        assert compactions, [type(event).__name__ for event in after]
        assert provider._finish(after).reason == "completed"
        summary = {
            "ok": True,
            "compaction_events": len(compactions),
            "finish": provider._finish(after).reason,
        }
    finally:
        await runner.close()
        server.shutdown()
        server.server_close()
        shutil.rmtree(root, ignore_errors=True)
    return summary


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_smoke()), ensure_ascii=False))
