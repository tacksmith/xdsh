"""Offline RC2 regression: completed tool -> partial model stream -> recovery.

Uses a synthetic provider and a disposable workspace, never a Bot or live API.
The failure must retry only the current model step; earlier effects occur once.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import threading
from collections.abc import Iterator, Mapping
from pathlib import Path

from xdsh.core.events import ErrorEvent, FinishEvent, RetryEvent, ToolStartEvent
from xdsh.core.providers import ProviderConnection, ProviderRegistry
from xdsh.core.rate_limit import RateLimitPolicy
from xdsh.core.run_guard import GuardedRunner
from xdsh.ops.model_gateway import ModelGatewayServer
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


async def probe(root: Path, runtime: str, fault: str, scenario: str) -> None:
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    work = root / "work"
    work.mkdir(mode=0o700)
    requests: list[dict[str, object]] = []

    class Backend:
        def create(self, route: ProviderConnection, payload: Mapping[str, object],
                   key: str) -> Iterator[object]:
            requests.append(dict(payload))
            attempt = len(requests)
            limit = 4 if scenario == "exhaust" else 3
            assert attempt <= limit, "Unexpected task replay or retry storm"
            yield {"type": "message_start", "message": {
                "id": f"synthetic-{attempt}", "type": "message", "role": "assistant",
                "model": "fixture", "content": [], "stop_reason": None,
                "usage": {"input_tokens": 10, "output_tokens": 0},
            }}
            if attempt == 1:
                yield {"type": "content_block_start", "index": 0, "content_block": {
                    "type": "tool_use", "id": "write_once", "name": "bash", "input": {}}}
                yield {"type": "content_block_delta", "index": 0, "delta": {
                    "type": "input_json_delta", "partial_json": json.dumps({
                        "command": "printf 'one\\n' >> count.txt", "workdir": str(work),
                        "description": "Synthetic once-only append",
                    })}}
            elif attempt == 2 and fault == "tool-timeout":
                yield {"type": "content_block_start", "index": 0, "content_block": {
                    "type": "tool_use", "id": "must_not_execute", "name": "bash", "input": {}}}
                yield {"type": "content_block_delta", "index": 0, "delta": {
                    "type": "input_json_delta", "partial_json": json.dumps({
                        "command": "printf 'bad\\n' >> count.txt", "workdir": str(work),
                        "description": "This failed model attempt must never execute",
                    })}}
            else:
                yield {"type": "content_block_start", "index": 0,
                       "content_block": {"type": "text", "text": ""}}
                yield {"type": "content_block_delta", "index": 0, "delta": {
                    "type": "text_delta", "text": "Unfinished reasoning. " * 8
                    if attempt == 2 else "RECOVERED"}}
            if attempt >= 2 and (attempt == 2 or scenario == "exhaust"):
                if fault in {"timeout", "tool-timeout"}:
                    raise TimeoutError("synthetic midstream idle")
                if fault in {"auth", "invalid"}:
                    from xdsh.ops.model_gateway import ProviderRequestError

                    raise ProviderRequestError(401 if fault == "auth" else 400)
                return
            yield {"type": "content_block_stop", "index": 0}
            yield {"type": "message_delta", "delta": {
                "stop_reason": "tool_use" if attempt == 1 else "end_turn",
                "stop_sequence": None}, "usage": {"output_tokens": 10}}
            yield {"type": "message_stop"}

    registry = ProviderRegistry(root / "providers")
    registry.add(ProviderConnection("fixture", "fixture", "openai",
                                    "https://example.com", "FIXTURE_KEY"),
                 approved=True, credential="synthetic-key")
    server = ModelGatewayServer(registry, token="g" * 32, port=0, backend=Backend())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    os.environ.update(XDSH_LITELLM_BASE_URL=f"http://127.0.0.1:{server.port}",
                      XDSH_LITELLM_API_KEY="g" * 32)
    delegate = DshRunner(DshRunnerConfig(
        dsh_home=root / "home", model="fixture", runtime_command=tuple(shlex.split(runtime)),
        rate_limit_policy=RateLimitPolicy(base_backoff_seconds=0.1, jitter_ratio=0),
    ))
    runner = GuardedRunner(delegate)
    events = []

    async def consume() -> None:
        async for event in runner.run(
            "Append one line to count.txt once, then reply RECOVERED.",
            session_id="step-recovery", cwd=work, reasoning_effort="off",
        ):
            events.append(event)
            if scenario == "cancel" and isinstance(event, RetryEvent):
                await runner.cancel("step-recovery")

    try:
        await asyncio.wait_for(consume(), timeout=35)
        finishes = [event for event in events if isinstance(event, FinishEvent)]
        errors = [event.code for event in events if isinstance(event, ErrorEvent)]
        calls = [event for event in events if isinstance(event, ToolStartEvent)]
        retries = [event for event in events if isinstance(event, RetryEvent)]
        effect_count = len((work / "count.txt").read_text().splitlines())
        print(json.dumps({"fault": fault, "requests": len(requests),
                          "finish": finishes[-1].reason if finishes else None,
                          "errors": errors, "tools": len(calls), "effects": effect_count,
                          "retry_events": len(retries)}, ensure_ascii=False), flush=True)
        assert len(calls) == effect_count == 1, "Repeated a completed tool effect"
        if fault in {"auth", "invalid"}:
            assert len(requests) == 2 and finishes[-1].reason == "error" and not retries
            return
        if scenario in {"exhaust", "cancel"}:
            assert finishes[-1].reason != "completed"
            assert len(requests) == (4 if scenario == "exhaust" else 2)
            return
        assert finishes and finishes[-1].reason == "completed", "Model failure killed the task"
        assert len(requests) == 3 and requests[1] == requests[2], "Not same-step recovery"
        assert not errors and finishes[-1].final_text.strip() == "RECOVERED"
    finally:
        await runner.close()
        server.close()
        thread.join(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--fault", choices=("timeout", "eof", "tool-timeout", "auth", "invalid"),
                        default="timeout")
    parser.add_argument("--scenario", choices=("once", "exhaust", "cancel"), default="once")
    args = parser.parse_args()
    asyncio.run(probe(args.root.resolve(), args.runtime, args.fault, args.scenario))
