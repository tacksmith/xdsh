from __future__ import annotations

import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPConnection
from typing import cast

import pytest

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
from xdsh.core.external_gateway import JsonRpcResponse, RestrictedMcpGateway
from xdsh.core.external_runtime import ExternalClients
from xdsh.ops.external_gateway import (
    GatewayRequestError,
    InternalGatewayConfigurationError,
    LoopbackGatewayPolicy,
    LoopbackMcpHttpServer,
    internal_gateway_config_from_env,
)


@dataclass
class _WebTransport:
    response: HttpResponse

    def __post_init__(self) -> None:
        self.requests: list[HttpRequest] = []

    def request(self, request: HttpRequest, *, timeout_seconds: float) -> HttpResponse:
        del timeout_seconds
        self.requests.append(request)
        return self.response


def _clients() -> tuple[ExternalClients, _WebTransport, InMemoryAuditSink]:
    environment = {"WEB_TARGET_TOKEN": "target-secret"}
    transport = _WebTransport(
        HttpResponse(
            status=200,
            url="https://docs.example/report",
            headers={"Content-Type": "text/plain"},
            body=b"safe report",
        )
    )
    audit = InMemoryAuditSink()
    fetcher = SafeWebFetcher(
        UrlPolicy(
            NetworkPolicy(allowed_hosts=("docs.example",)),
            resolver=StaticHostResolver({"docs.example": ("93.184.216.34",)}),
        ),
        transport=transport,
        audit=audit,
        environment=environment,
    )
    return (
        ExternalClients(
            web=fetcher,
            web_credential=CredentialRef("WEB_TARGET_TOKEN"),
        ),
        transport,
        audit,
    )


def test_restricted_gateway_advertises_only_configured_bounded_tools() -> None:
    clients, _transport, _audit = _clients()
    gateway = RestrictedMcpGateway(clients)

    initialized = asyncio.run(
        gateway.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            }
        )
    )
    listed = asyncio.run(
        gateway.dispatch({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    )

    assert initialized is not None
    initialized_result = initialized["result"]
    assert isinstance(initialized_result, dict)
    assert initialized_result["protocolVersion"] == "2025-11-25"
    server_info = initialized_result["serverInfo"]
    assert isinstance(server_info, dict)
    assert server_info["version"] == "0.2.2-rc.5"
    assert listed is not None
    listed_result = listed["result"]
    assert isinstance(listed_result, dict)
    raw_tools = listed_result["tools"]
    assert isinstance(raw_tools, list)
    tools = [cast(dict[str, object], item) for item in raw_tools if isinstance(item, dict)]
    assert len(tools) == len(raw_tools)
    assert [tool["name"] for tool in tools] == ["web_fetch"]
    schema = tools[0]["inputSchema"]
    assert isinstance(schema, dict)
    assert schema["additionalProperties"] is False


def test_restricted_gateway_validates_schema_and_returns_provenance() -> None:
    clients, transport, audit = _clients()
    gateway = RestrictedMcpGateway(clients)

    rejected = asyncio.run(
        gateway.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "web_fetch",
                    "arguments": {
                        "url": "https://docs.example/report",
                        "credential": "must-not-be-accepted",
                    },
                },
            }
        )
    )
    assert rejected is not None
    rejected_error = rejected["error"]
    assert isinstance(rejected_error, dict)
    assert rejected_error["code"] == -32602
    assert transport.requests == []

    completed = asyncio.run(
        gateway.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "web_fetch",
                    "arguments": {"url": "https://docs.example/report"},
                },
            }
        )
    )
    assert completed is not None
    result = completed["result"]
    assert isinstance(result, dict)
    assert result["isError"] is False
    content = result["content"]
    assert isinstance(content, list) and content and isinstance(content[0], dict)
    content_text = content[0]["text"]
    assert isinstance(content_text, str) and "safe report" in content_text
    structured = result["structuredContent"]
    assert isinstance(structured, dict)
    assert structured["source_url"] == "https://docs.example/report"
    assert audit.events[-1].outcome == "completed"


def test_loopback_http_gateway_requires_auth_and_bounds_requests() -> None:
    environment = {"INTERNAL_MCP_TOKEN": "internal-secret"}
    policy = LoopbackGatewayPolicy(
        port=8765,
        credential=CredentialRef("INTERNAL_MCP_TOKEN"),
        environment=environment,
        max_request_bytes=4_096,
    )

    with pytest.raises(GatewayRequestError) as unauthorized:
        policy.authorize(
            host="127.0.0.1:8765",
            origin=None,
            headers={},
        )
    assert unauthorized.value.status == 401
    assert "internal-secret" not in str(unauthorized.value)

    policy.authorize(
        host="127.0.0.1:8765",
        origin=None,
        headers={"Authorization": "Bearer internal-secret"},
    )
    assert (
        policy.content_length({"Content-Type": "application/json", "Content-Length": "4096"})
        == 4_096
    )
    with pytest.raises(GatewayRequestError) as oversized:
        policy.content_length({"Content-Type": "application/json", "Content-Length": "4097"})
    assert oversized.value.status == 413


def test_loopback_policy_normalizes_host_but_binds_origin_to_gateway_port() -> None:
    environment = {"INTERNAL_MCP_TOKEN": "internal-secret"}
    policy = LoopbackGatewayPolicy(
        port=8765,
        credential=CredentialRef("INTERNAL_MCP_TOKEN"),
        environment=environment,
    )
    policy.authorize(
        host="LOCALHOST:8765.",
        origin="http://LOCALHOST:8765/",
        headers={"Authorization": "Bearer internal-secret"},
    )
    with pytest.raises(GatewayRequestError) as foreign_origin:
        policy.authorize(
            host="127.0.0.1:8765",
            origin="http://localhost:8766/",
            headers={"Authorization": "Bearer internal-secret"},
        )
    assert foreign_origin.value.status == 403
    with pytest.raises(GatewayRequestError) as missing_port:
        policy.authorize(
            host="localhost",
            origin=None,
            headers={"Authorization": "Bearer internal-secret"},
        )
    assert missing_port.value.status == 403


def test_http_gateway_refuses_non_loopback_binding() -> None:
    clients, _transport, _audit = _clients()
    with pytest.raises(ValueError, match="loopback"):
        LoopbackMcpHttpServer(
            RestrictedMcpGateway(clients),
            bind_host="0.0.0.0",
            port=8765,
            credential=CredentialRef("INTERNAL_MCP_TOKEN"),
            environment={"INTERNAL_MCP_TOKEN": "secret"},
        )


def test_http_burst_queues_instead_of_immediately_rejecting_second_request() -> None:
    entered = threading.Event()

    class SlowGateway(RestrictedMcpGateway):
        active = 0
        peak = 0

        async def dispatch(self, payload: object) -> JsonRpcResponse | None:
            self.active += 1
            self.peak = max(self.peak, self.active)
            entered.set()
            try:
                await asyncio.sleep(0.15)
                return await super().dispatch(payload)
            finally:
                self.active -= 1

    clients, _, _ = _clients()
    gateway = SlowGateway(clients)
    try:
        server = LoopbackMcpHttpServer(
            gateway, bind_host="127.0.0.1", port=0,
            credential=CredentialRef("INTERNAL_MCP_TOKEN"),
            environment={"INTERNAL_MCP_TOKEN": "test-burst"}, request_timeout_seconds=2,
        )
    except PermissionError:
        pytest.skip("loopback listener unavailable in this sandbox")
    server.start()

    def post() -> int:
        connection = HTTPConnection("127.0.0.1", server.port, timeout=2)
        try:
            connection.request("POST", "/mcp", json.dumps({
                "jsonrpc": "2.0", "id": 1, "method": "ping",
            }), headers={"Authorization": "Bearer test-burst", "Content-Type": "application/json"})
            response = connection.getresponse()
            response.read(10_000)
            return response.status
        finally:
            connection.close()

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(post)
            assert entered.wait(1)
            second = pool.submit(post)
            assert first.result(2) == second.result(2) == 200
        assert gateway.peak == 1
    finally:
        server.close()


def test_http_gateway_rejects_unbounded_timeout_configuration() -> None:
    clients, _transport, _audit = _clients()
    with pytest.raises(ValueError, match="timeout"):
        LoopbackMcpHttpServer(
            RestrictedMcpGateway(clients),
            bind_host="127.0.0.1",
            port=0,
            credential=CredentialRef("INTERNAL_MCP_TOKEN"),
            environment={"INTERNAL_MCP_TOKEN": "secret"},
            request_timeout_seconds=0.1,
        )


def test_internal_gateway_configuration_is_secret_free_and_fail_closed() -> None:
    disabled = internal_gateway_config_from_env({})
    assert not disabled.enabled

    with pytest.raises(InternalGatewayConfigurationError):
        internal_gateway_config_from_env({"XDSH_INTERNAL_MCP_ENABLED": "1"})

    environment = {
        "XDSH_INTERNAL_MCP_ENABLED": "1",
        "XDSH_INTERNAL_MCP_PORT": "8765",
        "XDSH_INTERNAL_MCP_CREDENTIAL_ENV": "INTERNAL_MCP_TOKEN",
        "INTERNAL_MCP_TOKEN": "internal-secret-value",
    }
    configured = internal_gateway_config_from_env(environment)

    assert configured.enabled
    assert configured.port == 8765
    assert configured.credential is not None
    assert configured.credential.env_name == "INTERNAL_MCP_TOKEN"
    assert configured.request_timeout_seconds == 30.0
    assert "internal-secret-value" not in repr(configured)

    with pytest.raises(InternalGatewayConfigurationError):
        internal_gateway_config_from_env(
            {
                "XDSH_INTERNAL_MCP_REQUEST_TIMEOUT_SECONDS": "0.1",
            }
        )
