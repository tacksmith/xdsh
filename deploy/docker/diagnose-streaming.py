"""Isolated DSH streaming regression probe; emits metadata, never model content.

Run only in a disposable container with a fresh /state root. The caller passes
the gateway credential by environment; this script never uses Telegram.
"""

from __future__ import annotations

import argparse
import asyncio
import http.client
import json
import os
import shlex
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from xdsh.core.events import ActivityEvent, ErrorEvent, FinishEvent, TextEvent, ToolStartEvent
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


class WireProbe:
    """Pass bytes unchanged; keep only bounded, content-free wire metadata."""

    def __init__(self, upstream: str) -> None:
        self.upstream = upstream.rstrip("/")
        self.records: list[dict[str, object]] = []
        probe = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                pass

            def do_POST(self) -> None:
                length = int(self.headers.get("content-length", "0"))
                if length <= 0 or length > 512_000 or len(probe.records) >= 6:
                    self.send_error(413)
                    return
                body = self.rfile.read(length)
                payload = json.loads(body)
                record: dict[str, object] = {
                    "request_bytes": length, "stream": payload.get("stream"),
                    "max_tokens": payload.get("max_tokens"),
                    "message_count": len(payload.get("messages", [])),
                    "thinking": payload.get("thinking"),
                    "events": {}, "first_events": [],
                }
                probe.records.append(record)
                started = time.monotonic()
                counts: Counter[str] = Counter()
                first: list[dict[str, object]] = []
                last = started
                longest_gap = 0.0
                pending = b""
                headers = {k: v for k, v in self.headers.items()
                           if k.lower() not in {"host", "content-length", "connection"}}
                headers["accept-encoding"] = "identity"
                upstream = urlsplit(probe.upstream)
                connection = http.client.HTTPConnection(
                    upstream.hostname or "127.0.0.1", upstream.port, timeout=45,
                )
                try:
                    connection.request(
                        "POST", upstream.path + self.path, body=body, headers=headers,
                    )
                    with connection.getresponse() as response:
                        record["status"] = response.status
                        record["headers_s"] = round(time.monotonic() - started, 3)
                        self.send_response(response.status)
                        self.send_header("Content-Type", response.headers.get(
                            "content-type", "application/octet-stream"))
                        self.send_header("Connection", "close")
                        self.end_headers()
                        while chunk := response.read1(64 * 1024):
                            now = time.monotonic()
                            longest_gap = max(longest_gap, now - last)
                            last = now
                            self.wfile.write(chunk)
                            self.wfile.flush()
                            pending += chunk
                            while b"\n" in pending:
                                line, pending = pending.split(b"\n", 1)
                                if not line.startswith(b"data: "):
                                    continue
                                try:
                                    event = json.loads(line[6:])
                                except ValueError:
                                    continue
                                kind = event.get("type", "unknown")
                                delta = event.get("delta") or {}
                                suffix = delta.get("type")
                                if suffix:
                                    kind += ":" + suffix
                                counts[kind] += 1
                                if len(first) < 12:
                                    first.append({"type": kind, "at_s": round(now - started, 3)})
                                record["events"] = dict(counts)
                                record["first_events"] = first
                                record["max_wire_gap_s"] = round(longest_gap, 3)
                            if len(pending) > 1_000_000:
                                raise ValueError("bounded SSE diagnostic line exceeded")
                except Exception as error:
                    record["wire_error"] = type(error).__name__
                finally:
                    connection.close()
                    record["elapsed_s"] = round(time.monotonic() - started, 3)
                    print(json.dumps({"wire_probe": record}, sort_keys=True), flush=True)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self) -> str:
        self.thread.start()
        return f"http://127.0.0.1:{self.server.server_port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


async def run(model: str, root: Path, effort: str, scenario: str, wire: bool) -> dict[str, object]:
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    cwd = root / "workspace"
    cwd.mkdir(mode=0o700)
    probe = WireProbe(os.environ["XDSH_LITELLM_BASE_URL"]) if wire else None
    if probe is not None:
        os.environ["XDSH_LITELLM_BASE_URL"] = probe.start()
    config = DshRunnerConfig(
        dsh_home=root / "dsh-home", model=model,
        runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
        stream_idle_timeout_seconds=30, max_tokens=8192,
    )
    runner = DshRunner(config)
    started = time.monotonic()
    counts: Counter[str] = Counter()
    text_times: list[float] = []
    text_chars = 0
    errors: list[str] = []
    argument_activity_times: list[float] = []
    tools = 0
    completed = False
    try:
        async def collect() -> None:
            nonlocal completed, text_chars, tools
            prompt = (
                "Do not use tools or inspect files. Directly produce 100 numbered lines. "
                "Each line must be: <number>. Streaming progress remains visible to the user. "
                "Produce every line from 1 through 100, without any other text."
            )
            if scenario == "tool":
                prompt = (
                    "In this isolated empty workspace, use the write tool exactly once to "
                    "create streaming.txt. Its content must contain 160 numbered original "
                    "sentences about software testing, each 15 to 20 English words long. "
                    "Pass the complete literal content directly as the write tool argument. "
                    "Do not use a shell, loops, scripts, shortcuts or ellipses, and do not "
                    "inspect other directories. After writing, reply exactly STREAM_TOOL_OK."
                )
            async for event in runner.run(
                prompt,
                session_id="stream-probe", cwd=cwd,
                reasoning_effort=effort,  # type: ignore[arg-type]
            ):
                counts[event.kind.value] += 1
                if isinstance(event, ActivityEvent):
                    argument_activity_times.append(time.monotonic() - started)
                if isinstance(event, ToolStartEvent):
                    tools += 1
                if isinstance(event, TextEvent):
                    text_times.append(time.monotonic() - started)
                    text_chars += len(event.text)
                if isinstance(event, ErrorEvent):
                    errors.append(event.code)
                if isinstance(event, FinishEvent):
                    completed = event.reason == "completed"

        try:
            await asyncio.wait_for(collect(), 75)
        except asyncio.TimeoutError:
            errors.append("PROBE_DEADLINE")
            await runner.cancel("stream-probe")
        streamed = len(argument_activity_times) >= 3 if scenario == "tool" else len(text_times) >= 3
        return {
            "passed": completed and not errors and streamed,
            "scenario": scenario, "tools": tools,
            "wire_records": probe.records if probe is not None else [],
            "argument_activity_events": len(argument_activity_times),
            "first_argument_activity_s": (
                round(argument_activity_times[0], 3) if argument_activity_times else None
            ),
            "completed": completed, "model": model, "effort": effort,
            "elapsed_s": round(time.monotonic() - started, 3),
            "first_text_s": round(text_times[0], 3) if text_times else None,
            "last_text_s": round(text_times[-1], 3) if text_times else None,
            "text_events": len(text_times), "text_chars": text_chars,
            "events": dict(counts), "errors": errors,
        }
    finally:
        await runner.close()
        if probe is not None:
            await asyncio.to_thread(probe.close)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="deepseek-v4-flash")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--effort", choices=("off", "medium"), default="medium")
    parser.add_argument("--scenario", choices=("text", "tool"), default="text")
    parser.add_argument("--wire", action="store_true")
    args = parser.parse_args()
    result = asyncio.run(run(args.model, args.root, args.effort, args.scenario, args.wire))
    print(json.dumps(result, sort_keys=True))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
