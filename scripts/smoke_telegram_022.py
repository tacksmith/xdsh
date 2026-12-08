#!/usr/bin/env python3
"""Telegram-service end-to-end smoke for XDSH 0.2.

Wires the real TelegramService to the real DshRunner + official DSH 0.2 runtime
and a deterministic local provider. Telegram itself is the repository's fake
API, so no Bot token or network polling is used.
"""

from __future__ import annotations

import asyncio
import dataclasses
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import smoke_dsh022 as provider  # noqa: E402

from xdsh.runners.dsh import DshRunner, DshRunnerConfig  # noqa: E402
from xdsh.telegram.service import TelegramService  # noqa: E402

REPLY = "Hello from the fake provider."


def _load_test_helpers() -> object:
    spec = importlib.util.spec_from_file_location(
        "tg_helpers", ROOT / "tests/unit/test_telegram.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load Telegram test helpers")
    module = importlib.util.module_from_spec(spec)
    sys.modules["tg_helpers"] = module
    spec.loader.exec_module(module)
    return module


async def run_smoke() -> dict[str, object]:
    helpers = _load_test_helpers()
    server, port = provider._start_provider()
    root = Path(tempfile.mkdtemp(prefix="xdsh-tg-022-"))
    config = dataclasses.replace(
        helpers._config(root),
        litellm_base_url=f"http://127.0.0.1:{port}",
        model="fake-model",
        runtime_command=(
            "node",
            str(provider._DEFAULT_BIN.resolve()),
            "--profile",
            "sdk",
        ),
    )
    os.environ["XDSH_LITELLM_BASE_URL"] = f"http://127.0.0.1:{port}"
    os.environ["XDSH_LITELLM_API_KEY"] = "synthetic-telegram-key"
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=config.dsh_home,
            model="fake-model",
            provider="litellm",
            runtime_command=config.runtime_command,
            context_window=32768,
            model_max_tokens=4096,
            hitl_enabled=True,
            hitl_timeout_seconds=60.0,
        ),
        route_verifier=provider._Allow(),
    )
    api = helpers.FakeTelegramApi()
    service = TelegramService(config, api=api, runner=runner)
    summary: dict[str, object] = {}
    try:
        await service.handle_update(helpers._update("Say hello."))
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if any(REPLY in text for _, text in api.rich_messages):
                break
            await asyncio.sleep(0.2)
        assert any(REPLY in text for _, text in api.rich_messages), api.messages
        assert api.messages, "no progress message"

        await service.handle_update(helpers._update("/help"))
        help_deadline = time.monotonic() + 30
        while time.monotonic() < help_deadline:
            if any("XDSH" in text for _, text in api.messages):
                break
            await asyncio.sleep(0.1)
        assert any("XDSH" in text for _, text in api.messages), api.messages

        await service.handle_update(helpers._update("Say it again."))
        second_deadline = time.monotonic() + 90
        while time.monotonic() < second_deadline:
            if len(api.rich_messages) >= 2:
                break
            await asyncio.sleep(0.2)
        assert len(api.rich_messages) >= 2, api.rich_messages
        assert len(server.requests) == 2, len(server.requests)

        await asyncio.sleep(2.0)
        question_keyboards = len(api.keyboards)
        await service.handle_update(helpers._update("ASK_DEMO"))
        hitl_deadline = time.monotonic() + 60
        while time.monotonic() < hitl_deadline:
            if any(
                markup.rows[0][0].callback_data.startswith("hitl.")
                for _, _, markup in api.keyboards[question_keyboards:]
            ):
                break
            await asyncio.sleep(0.1)
        candidates = [
            markup
            for _, _, markup in api.keyboards[question_keyboards:]
            if markup.rows and markup.rows[0][0].callback_data.startswith("hitl.")
        ]
        assert candidates, [m.rows[0][0].callback_data for _, _, m in api.keyboards]
        markup = candidates[-1]
        button = markup.rows[0][0]
        assert button.callback_data.startswith("hitl."), button.callback_data
        await service.handle_update(helpers._callback(button.callback_data))
        answered_deadline = time.monotonic() + 90
        while time.monotonic() < answered_deadline:
            if len(api.rich_messages) >= 3:
                break
            await asyncio.sleep(0.2)
        assert len(api.rich_messages) >= 3, api.rich_messages
        assert any("Tool output observed." in text for _, text in api.rich_messages)

        await asyncio.sleep(2.0)
        keyboards_before = len(api.keyboards)
        await service.handle_update(helpers._update("ESCALATE_DEMO"))
        approval_deadline = time.monotonic() + 60
        while time.monotonic() < approval_deadline:
            if any(
                markup.rows[0][0].callback_data.endswith(".allow")
                for _, _, markup in api.keyboards[keyboards_before:]
            ):
                break
            await asyncio.sleep(0.1)
        approvals = [
            markup
            for _, _, markup in api.keyboards[keyboards_before:]
            if markup.rows and markup.rows[0][0].callback_data.endswith(".allow")
        ]
        assert approvals, [m.rows[0][0].callback_data for _, _, m in api.keyboards]
        approval_markup = approvals[-1]
        allow = approval_markup.rows[0][0]
        assert allow.callback_data.endswith(".allow"), allow.callback_data
        await service.handle_update(helpers._callback(allow.callback_data))
        approval_done = time.monotonic() + 90
        while time.monotonic() < approval_done:
            if len(api.rich_messages) >= 4:
                break
            await asyncio.sleep(0.2)
        assert len(api.rich_messages) >= 4, api.rich_messages

        summary = {
            "ok": True,
            "progress_messages": len(api.messages),
            "edits": len(api.edits),
            "final_messages": len(api.rich_messages),
            "help_command": True,
            "hitl_question": True,
            "hitl_approval": True,
            "model_requests": len(server.requests),
            "reply": REPLY,
        }
    finally:
        shutdown = getattr(service, "shutdown", None)
        if callable(shutdown):
            await shutdown()
        await runner.close()
        server.shutdown()
        server.server_close()
        shutil.rmtree(root, ignore_errors=True)
    return summary


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_smoke()), ensure_ascii=False))
