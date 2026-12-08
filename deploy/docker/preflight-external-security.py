"""Credential-free deployment preflight for Wave 5 external safety boundaries."""

from __future__ import annotations

import asyncio
import gzip
import io
import json
import os
import secrets
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from xdsh.core.external import (
    CredentialRef,
    ExternalPolicyError,
    ExternalResourceLimitError,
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
from xdsh.core.media import MediaPolicy, MediaSecurityError, NativeSafeMediaPipeline
from xdsh.ops.external_gateway import LoopbackMcpHttpServer


@dataclass
class _Transport:
    response: HttpResponse

    def __post_init__(self) -> None:
        self.requests: list[HttpRequest] = []

    def request(self, request: HttpRequest, *, timeout_seconds: float) -> HttpResponse:
        del timeout_seconds
        self.requests.append(request)
        return self.response


def _expect(error_type: type[BaseException], action: Callable[[], object]) -> None:
    try:
        action()
    except error_type:
        return
    raise AssertionError(f"expected {error_type.__name__}")


def _safe_web(
    *,
    body: bytes = b"deployment report",
    max_response_bytes: int = 1_024,
) -> tuple[ExternalClients, _Transport, InMemoryAuditSink, dict[str, str]]:
    environment = {"XDSH_PREFLIGHT_TARGET_TOKEN": secrets.token_urlsafe(24)}
    transport = _Transport(
        HttpResponse(
            status=200,
            url="https://docs.example/report",
            headers={"Content-Type": "text/plain"},
            body=body,
        )
    )
    audit = InMemoryAuditSink()
    fetcher = SafeWebFetcher(
        UrlPolicy(
            NetworkPolicy(
                allowed_hosts=("docs.example",),
                max_response_bytes=max_response_bytes,
                max_decompressed_bytes=max_response_bytes * 2,
            ),
            resolver=StaticHostResolver({"docs.example": ("93.184.216.34",)}),
        ),
        transport=transport,
        audit=audit,
        environment=environment,
    )
    return (
        ExternalClients(
            web=fetcher,
            web_credential=CredentialRef("XDSH_PREFLIGHT_TARGET_TOKEN"),
        ),
        transport,
        audit,
        environment,
    )


def main() -> None:
    results: dict[str, bool] = {}

    ssrf = UrlPolicy(
        NetworkPolicy(allowed_hosts=("rebinding.example",)),
        resolver=StaticHostResolver({"rebinding.example": ("127.0.0.1",)}),
    )
    _expect(
        ExternalPolicyError,
        lambda: ssrf.validate("https://rebinding.example/metadata"),
    )
    _expect(
        ExternalPolicyError,
        lambda: UrlPolicy(NetworkPolicy(allowed_hosts=("10.0.0.8",))).validate("https://10.0.0.8/"),
    )
    results["ssrf_private"] = True

    media = NativeSafeMediaPipeline(MediaPolicy(max_bytes=2_048, max_uncompressed_bytes=4_096))
    _expect(
        MediaSecurityError,
        lambda: media.ingest(
            b"MZ" + b"\x00" * 32,
            filename="photo.jpg",
            declared_mime="image/jpeg",
        ),
    )
    _expect(
        MediaSecurityError,
        lambda: media.ingest(
            b"MZ" + b"\x00" * 32,
            filename="payload.bin",
            declared_mime="application/octet-stream",
        ),
    )
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("../../escape.txt", "blocked")
    _expect(
        MediaSecurityError,
        lambda: media.ingest(
            archive.getvalue(),
            filename="archive.zip",
            declared_mime="application/zip",
        ),
    )
    _expect(
        MediaSecurityError,
        lambda: media.ingest(
            gzip.compress(b"x" * 10_000),
            filename="bomb.gz",
            declared_mime="application/gzip",
        ),
    )
    _expect(
        MediaSecurityError,
        lambda: media.ingest(
            gzip.compress(b"first") + gzip.compress(b"second"),
            filename="concatenated.gz",
            declared_mime="application/gzip",
        ),
    )
    with TemporaryDirectory(prefix="xdsh-media-") as temporary:
        artifact = media.ingest(
            b"safe text",
            filename="report.txt",
            declared_mime="text/plain",
            destination=Path(temporary),
        )
        assert artifact.path is not None
        assert artifact.path.stat().st_mode & 0o777 == 0o600
    results["mime_archive_bomb"] = True

    clients, transport, audit, environment = _safe_web()
    gateway = RestrictedMcpGateway(clients)
    rejected = asyncio.run(
        gateway.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "web_fetch",
                    "arguments": {
                        "url": "https://docs.example/report",
                        "secret": "not-allowed",
                    },
                },
            }
        )
    )
    assert rejected is not None and rejected["error"]["code"] == -32602
    assert not transport.requests
    results["schema"] = True

    oversized_clients, _oversized_transport, _oversized_audit, _ = _safe_web(
        body=b"x" * 1_025,
        max_response_bytes=1_024,
    )
    oversized_web = oversized_clients.web
    assert oversized_web is not None
    _expect(
        ExternalResourceLimitError,
        lambda: asyncio.run(
            oversized_web.fetch(
                "https://docs.example/report",
                credential=oversized_clients.web_credential,
            )
        ),
    )
    results["resource_limits"] = True

    internal_name = "XDSH_PREFLIGHT_INTERNAL_TOKEN"
    internal_secret = secrets.token_urlsafe(24)
    os.environ[internal_name] = internal_secret
    server = LoopbackMcpHttpServer(
        gateway,
        bind_host="127.0.0.1",
        port=0,
        credential=CredentialRef(internal_name),
        audit=audit,
        max_request_bytes=4_096,
        request_timeout_seconds=5.0,
    )
    server.start()
    try:
        opener = build_opener(ProxyHandler({}))
        endpoint = f"http://127.0.0.1:{server.port}/mcp"
        payload = json.dumps(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        ).encode()
        try:
            opener.open(
                Request(
                    endpoint,
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                ),
                timeout=3,
            )
        except HTTPError as error:
            assert error.code == 401
            assert internal_secret.encode() not in error.read()
        else:
            raise AssertionError("unauthenticated MCP request was accepted")
        with opener.open(
            Request(
                endpoint,
                data=payload,
                headers={
                    "Authorization": f"Bearer {internal_secret}",
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                },
                method="POST",
            ),
            timeout=3,
        ) as response:
            parsed = json.loads(response.read())
        assert parsed["result"]["tools"][0]["name"] == "web_fetch"
        assert all(
            internal_secret not in repr(event)
            and environment["XDSH_PREFLIGHT_TARGET_TOKEN"] not in repr(event)
            for event in audit.events
        )
    finally:
        server.close()
        os.environ.pop(internal_name, None)
    results["credential_loopback"] = True

    print(json.dumps({"ok": all(results.values()), "cases": results}, sort_keys=True))


if __name__ == "__main__":
    main()
