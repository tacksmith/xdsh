"""Live DSH rc.2 -> official MCP client -> XDSH loopback gateway smoke."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import shlex
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from xdsh.core.events import ErrorEvent, FinishEvent, ToolResultEvent, ToolStartEvent
from xdsh.core.external import (
    CredentialRef,
    HttpRequest,
    HttpResponse,
    InMemoryAuditSink,
    NetworkPolicy,
    SafeWebFetcher,
    StaticHostResolver,
    UrlPolicy,
)
from xdsh.core.external_gateway import RestrictedMcpGateway
from xdsh.core.external_runtime import ExternalClients
from xdsh.ops.external_gateway import LoopbackMcpHttpServer
from xdsh.runners.dsh import DshRunner, DshRunnerConfig


@dataclass
class _MarkerTransport:
    marker: str

    def request(self, request: HttpRequest, *, timeout_seconds: float) -> HttpResponse:
        del timeout_seconds
        return HttpResponse(
            status=200,
            url=request.url,
            headers={"Content-Type": "text/plain"},
            body=f"verified gateway marker: {self.marker}".encode(),
        )


class _RecordingGateway(RestrictedMcpGateway):
    def __init__(self, clients: ExternalClients) -> None:
        super().__init__(clients)
        self.records: list[dict[str, Any]] = []

    async def dispatch(self, payload: object) -> dict[str, Any] | None:
        response = await super().dispatch(payload)
        request = payload if isinstance(payload, dict) else {}
        params = request.get("params")
        params = params if isinstance(params, dict) else {}
        error = response.get("error") if isinstance(response, dict) else None
        self.records.append(
            {
                "method": request.get("method"),
                "protocol_version": params.get("protocolVersion"),
                "error_code": error.get("code") if isinstance(error, dict) else None,
            }
        )
        return response


async def _run() -> dict[str, object]:
    runtime = tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"]))
    model = os.environ["XDSH_LITELLM_MODEL"]
    marker = f"XDSH_MCP_{uuid.uuid4().hex[:10]}"
    target_env = "XDSH_MCP_SMOKE_TARGET_TOKEN"
    internal_env = "XDSH_MCP_SMOKE_INTERNAL_TOKEN"
    os.environ[target_env] = secrets.token_urlsafe(24)
    os.environ[internal_env] = secrets.token_urlsafe(24)
    audit = InMemoryAuditSink()
    fetcher = SafeWebFetcher(
        UrlPolicy(
            NetworkPolicy(allowed_hosts=("docs.example",)),
            resolver=StaticHostResolver({"docs.example": ("93.184.216.34",)}),
        ),
        transport=_MarkerTransport(marker),
        audit=audit,
    )
    clients = ExternalClients(
        web=fetcher,
        web_credential=CredentialRef(target_env),
    )
    gateway = _RecordingGateway(clients)
    server = LoopbackMcpHttpServer(
        gateway,
        bind_host="127.0.0.1",
        port=0,
        credential=CredentialRef(internal_env),
        audit=audit,
    )
    server.start()
    os.environ["XDSH_INTERNAL_MCP_ENABLED"] = "1"
    os.environ["XDSH_INTERNAL_MCP_PORT"] = str(server.port)
    os.environ["XDSH_INTERNAL_MCP_CREDENTIAL_ENV"] = internal_env
    state_root = Path("/state/mcp-smoke") / marker.casefold()
    workspace = Path("/workspace/mcp-smoke") / marker.casefold()
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    runner = DshRunner(
        DshRunnerConfig(
            dsh_home=state_root / "dsh-home",
            model=model,
            runtime_command=runtime,
            request_timeout_seconds=180.0,
            cold_start_timeout_seconds=60.0,
            cold_start_retries=0,
        )
    )
    events: list[object] = []
    try:
        task = (
            "Use the native MCP tool mcp__xdsh__web_fetch exactly once with URL "
            "https://docs.example/report. Read its result, then reply exactly "
            f"{marker}. Do not use Bash or filesystem tools."
        )
        async for event in runner.run(
            task,
            session_id=f"mcp-smoke-{uuid.uuid4().hex[:8]}",
            cwd=workspace,
        ):
            events.append(event)
    finally:
        await runner.close()
        await asyncio.to_thread(server.close)
        os.environ.pop(target_env, None)
        os.environ.pop(internal_env, None)
        os.environ.pop("XDSH_INTERNAL_MCP_ENABLED", None)
        os.environ.pop("XDSH_INTERNAL_MCP_PORT", None)
        os.environ.pop("XDSH_INTERNAL_MCP_CREDENTIAL_ENV", None)

    tool_starts = [event for event in events if isinstance(event, ToolStartEvent)]
    tool_results = [event for event in events if isinstance(event, ToolResultEvent)]
    finishes = [event for event in events if isinstance(event, FinishEvent)]
    errors = [event for event in events if isinstance(event, ErrorEvent)]
    event_kinds: dict[str, int] = {}
    for event in events:
        key = event.kind.value
        event_kinds[key] = event_kinds.get(key, 0) + 1
    checks = {
        "tool_start": any(event.name == "mcp__xdsh__web_fetch" for event in tool_starts),
        "tool_result": any(event.name == "mcp__xdsh__web_fetch" for event in tool_results),
        "finish": bool(finishes and finishes[-1].reason == "completed"),
        "marker": bool(finishes and marker in finishes[-1].final_text),
        "web_audit": any(
            event.operation == "web.fetch" and event.outcome == "completed"
            for event in audit.events
        ),
        "gateway_audit": any(
            event.operation == "gateway.mcp" and event.outcome == "completed"
            for event in audit.events
        ),
    }
    summary = {
        "ok": all(checks.values()),
        "checks": checks,
        "event_kinds": event_kinds,
        "tool_names": [event.name for event in tool_starts],
        "result_names": [event.name for event in tool_results],
        "finish_reasons": [event.reason for event in finishes],
        "audit_operations": [event.operation for event in audit.events],
        "audit_outcomes": [event.outcome for event in audit.events],
        "audit_reasons": [event.reason for event in audit.events],
        "gateway_records": gateway.records,
        "error_codes": [event.code for event in errors],
        "error_messages": [event.message for event in errors],
        "tool_starts": len(tool_starts),
        "tool_results": len(tool_results),
        "audit_events": len(audit.events),
    }
    if not summary["ok"]:
        raise RuntimeError(json.dumps(summary, sort_keys=True))
    return summary


def main() -> None:
    print(json.dumps(asyncio.run(_run()), sort_keys=True))


if __name__ == "__main__":
    main()
