"""Real DSH/JSON-RPC with a synthetic timed-out upstream; no external API or Bot."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import tempfile
import threading
from collections.abc import Iterator, Mapping
from pathlib import Path

from xdsh.core.events import ErrorEvent, FinishEvent, TextEvent
from xdsh.core.providers import ProviderConnection, ProviderRegistry
from xdsh.ops.model_gateway import ModelGatewayServer
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


class TimeoutBackend:
    calls = 0

    def __init__(self, early_eof: bool = False) -> None:
        self.early_eof = early_eof

    def create(self, route: ProviderConnection, payload: Mapping[str, object], key: str) -> object:
        self.calls += 1

        def events() -> Iterator[object]:
            yield {"type": "message_start", "message": {
                "id": "synthetic", "type": "message", "role": "assistant", "model": route.model,
                "content": [], "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 0}}}
            yield {"type": "content_block_start", "index": 0,
                   "content_block": {"type": "text", "text": ""}}
            yield {"type": "content_block_delta", "index": 0,
                   "delta": {"type": "text_delta", "text": "PARTIAL"}}
            if not self.early_eof:
                raise TimeoutError("synthetic upstream stall")

        return events()


async def main(early_eof: bool = False) -> None:
    root = Path(tempfile.mkdtemp(prefix="timeout-delivery-", dir="/state"))
    workspace = root / "workspace"
    workspace.mkdir()
    registry = ProviderRegistry(root / "providers")
    registry.add(ProviderConnection("timeout-probe", "test", "openai", "https://example.com",
                                    "SYNTHETIC_KEY"), approved=True, credential="synthetic-key")
    backend = TimeoutBackend(early_eof)
    server = ModelGatewayServer(registry, token="g" * 32, port=0, backend=backend)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    os.environ["XDSH_LITELLM_BASE_URL"] = f"http://127.0.0.1:{server.port}"
    os.environ["XDSH_LITELLM_API_KEY"] = "g" * 32
    runner = DshRunner(DshRunnerConfig(
        dsh_home=root / "dsh-home", model="timeout-probe",
        runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
    ))
    text: list[str] = []
    errors: list[str] = []
    finish = None
    try:
        async def collect() -> None:
            nonlocal finish
            async for event in runner.run("Reply READY only", session_id="timeout", cwd=workspace):
                if isinstance(event, TextEvent):
                    text.append(event.text)
                if isinstance(event, ErrorEvent):
                    errors.append(event.code)
                if isinstance(event, FinishEvent):
                    finish = event.reason

        await asyncio.wait_for(collect(), 30)
        expected = "UPSTREAM_STREAM_INCOMPLETE" if early_eof else "TIMEOUT"
        passed = "PARTIAL" in "".join(text) and errors == [expected] and finish == "error"
        passed &= backend.calls == 1
        print(json.dumps({"passed": passed, "partial_retained": "PARTIAL" in "".join(text),
                          "errors": errors, "finish": finish, "calls": backend.calls}), flush=True)
        if not passed:
            raise SystemExit(1)
    finally:
        await runner.close()
        server.close()
        worker.join(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--early-eof", action="store_true")
    asyncio.run(main(parser.parse_args().early_eof))
