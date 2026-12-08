from __future__ import annotations

import asyncio
import gzip
import io
import json
import tarfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from xdsh.core.external import (
    AuthenticatedBrowserClient,
    AuthenticatedMcpClient,
    BrowserAction,
    CredentialRef,
    ExternalAuthError,
    ExternalPolicyError,
    ExternalResourceLimitError,
    HttpRequest,
    HttpResponse,
    InMemoryAuditSink,
    McpToolSpec,
    NetworkPolicy,
    SafeWebFetcher,
    SchemaLimits,
    StaticHostResolver,
    UrllibHttpTransport,
    UrlPolicy,
    validate_json_value,
)
from xdsh.core.external_runtime import (
    ExternalConfigurationError,
    build_external_clients,
    external_config_from_env,
)
from xdsh.core.media import (
    MediaPolicy,
    MediaSecurityError,
    NativeSafeMediaPipeline,
)
from xdsh.core.semantic import (
    LoopbackEmbeddingConfig,
    LoopbackEmbeddingProvider,
    SemanticEmbeddingConfigurationError,
    SemanticEmbeddingError,
    semantic_provider_from_env,
)


def _policy(*hosts: str, **kwargs: object) -> UrlPolicy:
    return UrlPolicy(
        NetworkPolicy(allowed_hosts=hosts, **cast(dict[str, Any], kwargs)),
        resolver=StaticHostResolver(
            {
                host: ("93.184.216.34",)
                for host in hosts
                if host not in {"localhost", "127.0.0.1", "[::1]"}
            }
        ),
    )


def test_url_policy_blocks_ssrf_private_and_obfuscated_addresses() -> None:
    policy = UrlPolicy(
        NetworkPolicy(allowed_hosts=("example.com",)),
        resolver=StaticHostResolver(
            {
                "example.com": ("127.0.0.1",),
                "private.example": ("10.0.0.8",),
                "metadata.example": ("169.254.169.254",),
            }
        ),
    )

    for url in (
        "https://example.com/",
        "https://private.example/",
        "https://metadata.example/latest",
        "https://2130706433/",
        "https://0x7f000001/",
    ):
        with pytest.raises(ExternalPolicyError):
            policy.validate(url)


def test_url_policy_requires_allowlist_and_rejects_credentials_or_unsafe_scheme() -> None:
    policy = _policy("example.com")

    with pytest.raises(ExternalPolicyError):
        policy.validate("https://not-allowed.example/")
    with pytest.raises(ExternalPolicyError):
        policy.validate("https://user:password@example.com/")
    with pytest.raises(ExternalPolicyError):
        policy.validate("http://example.com/")
    with pytest.raises(ExternalPolicyError):
        policy.validate("file:///etc/passwd")
    with pytest.raises(ExternalPolicyError):
        policy.validate("https://example.com/?api_key=secret-value")


def test_url_policy_allows_explicit_loopback_gateway_only() -> None:
    policy = UrlPolicy(
        NetworkPolicy(
            allowed_hosts=("127.0.0.1",),
            allowed_ports=(8080,),
            allow_loopback=True,
        ),
        resolver=StaticHostResolver({"127.0.0.1": ("127.0.0.1",)}),
    )
    validated = policy.validate("http://127.0.0.1:8080/rpc")
    assert validated.hostname == "127.0.0.1"
    assert validated.port == 8080


@dataclass
class _FakeTransport:
    responses: dict[str, HttpResponse]

    def __post_init__(self) -> None:
        self.requests: list[HttpRequest] = []

    def request(self, request: HttpRequest, *, timeout_seconds: float) -> HttpResponse:
        del timeout_seconds
        self.requests.append(request)
        return self.responses[request.url]


def test_web_fetch_revalidates_redirects_bounds_body_and_records_content_free_audit() -> None:
    policy = _policy("example.com", "evil.example", max_response_bytes=32)
    transport = _FakeTransport(
        {
            "https://example.com/start": HttpResponse(
                status=302,
                url="https://example.com/start",
                headers={"Location": "https://evil.example/final"},
                body=b"",
            ),
            "https://evil.example/final": HttpResponse(
                status=200,
                url="https://evil.example/final",
                headers={"Content-Type": "text/plain"},
                body=b"should not be reached",
            ),
        }
    )
    audit = InMemoryAuditSink()
    fetcher = SafeWebFetcher(policy, transport=transport, audit=audit)

    with pytest.raises(ExternalPolicyError):
        asyncio.run(fetcher.fetch("https://example.com/start"))
    assert len(transport.requests) == 1
    assert audit.events
    assert audit.events[-1].host == "example.com"
    assert audit.events[-1].url_path == "/start"
    assert audit.events[-1].credential_ref is None


def test_web_fetch_requires_credential_reference_and_never_audits_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XDSH_TEST_WEB_TOKEN", "secret-token-value")
    policy = _policy("example.com")
    transport = _FakeTransport(
        {
            "https://example.com/": HttpResponse(
                status=200,
                url="https://example.com/",
                headers={"Content-Type": "text/plain"},
                body=b"hello",
            )
        }
    )
    audit = InMemoryAuditSink()
    fetcher = SafeWebFetcher(policy, transport=transport, audit=audit)
    document = asyncio.run(
        fetcher.fetch(
            "https://example.com/",
            credential=CredentialRef("XDSH_TEST_WEB_TOKEN"),
        )
    )
    assert document.text == "hello"
    assert transport.requests[0].headers["Authorization"] == "Bearer secret-token-value"
    assert all("secret-token-value" not in repr(event) for event in audit.events)


def test_web_auth_failure_is_audited_without_materializing_a_credential() -> None:
    policy = _policy("example.com")
    audit = InMemoryAuditSink()
    fetcher = SafeWebFetcher(
        policy,
        transport=_FakeTransport({}),
        audit=audit,
        environment={},
    )

    with pytest.raises(ExternalAuthError, match="credential"):
        asyncio.run(
            fetcher.fetch(
                "https://example.com/",
                credential=CredentialRef("MISSING_TOKEN"),
            )
        )
    assert audit.events[-1].operation == "web.fetch"
    assert audit.events[-1].outcome == "failed"
    assert audit.events[-1].credential_ref == "MISSING_TOKEN"


def test_credential_header_rejects_whitespace_and_tool_descriptions_are_redacted() -> None:
    with pytest.raises(ExternalAuthError):
        CredentialRef("XDSH_TEST_TOKEN").header({"XDSH_TEST_TOKEN": "secret value"})
    tool = McpToolSpec(
        name="search",
        input_schema={"type": "object", "additionalProperties": False},
        description="Call with token=secret-value and return a result.",
    )
    assert "secret-value" not in tool.description
    assert "\n" not in tool.description


def test_web_transport_timeout_is_bounded() -> None:
    class SlowTransport:
        def request(self, request: HttpRequest, *, timeout_seconds: float) -> HttpResponse:
            del request, timeout_seconds
            time.sleep(0.25)
            return HttpResponse(
                status=200,
                url="https://example.com/",
                headers={"Content-Type": "text/plain"},
                body=b"late",
            )

    policy = _policy("example.com", timeout_seconds=0.1)
    fetcher = SafeWebFetcher(policy, transport=SlowTransport())
    with pytest.raises(ExternalResourceLimitError, match="timed out"):
        asyncio.run(fetcher.fetch("https://example.com/"))


def test_urllib_transport_ignores_ambient_proxy_configuration() -> None:
    transport = UrllibHttpTransport()
    handlers = getattr(transport._opener, "handlers", ())
    assert not any(handler.__class__.__name__ == "ProxyHandler" for handler in handlers)


def test_mcp_schema_allowlist_and_credential_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XDSH_TEST_MCP_TOKEN", "mcp-secret")
    policy = _policy("mcp.example")
    response = {
        "jsonrpc": "2.0",
        "id": "mcp-1",
        "result": {
            "tools": [
                {
                    "name": "search",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"query": {"type": "string", "maxLength": 100}},
                        "required": ["query"],
                        "additionalProperties": False,
                    },
                }
            ]
        },
    }
    transport = _FakeTransport(
        {
            "https://mcp.example/rpc": HttpResponse(
                status=200,
                url="https://mcp.example/rpc",
                headers={"Content-Type": "application/json"},
                body=json.dumps(response).encode(),
            )
        }
    )
    client = AuthenticatedMcpClient(
        "https://mcp.example/rpc",
        policy=policy,
        transport=transport,
        credential=CredentialRef("XDSH_TEST_MCP_TOKEN"),
        allowed_tools=("search",),
    )
    tools = asyncio.run(client.list_tools())
    assert [item.name for item in tools] == ["search"]
    with pytest.raises(ExternalPolicyError):
        asyncio.run(client.call_tool("unknown", {"query": "x"}))
    with pytest.raises(ExternalPolicyError):
        asyncio.run(client.call_tool("search", {"query": "TOKEN=secret-value"}))


def test_schema_limits_reject_unsupported_or_non_finite_provider_shapes() -> None:
    with pytest.raises(ValueError):
        SchemaLimits(max_depth=33)
    with pytest.raises(ExternalPolicyError):
        validate_json_value(
            {"query": "ok"},
            {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
                "oneOf": [],
            },
            limits=SchemaLimits(),
        )
    with pytest.raises(ExternalPolicyError):
        validate_json_value(
            {"value": float("nan")},
            {
                "type": "object",
                "properties": {"value": {"type": "number"}},
                "required": ["value"],
                "additionalProperties": False,
            },
            limits=SchemaLimits(),
        )


def test_browser_validates_actions_target_urls_and_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XDSH_TEST_BROWSER_TOKEN", "browser-secret")
    policy = _policy("browser.example", "target.example")
    response = {
        "jsonrpc": "2.0",
        "id": "browser-1",
        "result": {"ok": True, "url": "https://target.example/", "text": "page"},
    }
    transport = _FakeTransport(
        {
            "https://browser.example/rpc": HttpResponse(
                status=200,
                url="https://browser.example/rpc",
                headers={"Content-Type": "application/json"},
                body=json.dumps(response).encode(),
            )
        }
    )
    client = AuthenticatedBrowserClient(
        "https://browser.example/rpc",
        endpoint_policy=policy,
        target_policy=policy,
        transport=transport,
        credential=CredentialRef("XDSH_TEST_BROWSER_TOKEN"),
    )
    result = asyncio.run(
        client.run(
            (
                BrowserAction(action="open", url="https://target.example/"),
                BrowserAction(action="snapshot"),
            )
        )
    )
    assert result.text == "page"
    with pytest.raises(ExternalPolicyError):
        asyncio.run(client.run((BrowserAction(action="javascript", text="alert(1)"),)))


def test_media_pipeline_rejects_mime_spoof_and_zip_path_traversal(tmp_path: Path) -> None:
    pipeline = NativeSafeMediaPipeline(
        MediaPolicy(max_bytes=1024, max_uncompressed_bytes=2048),
    )
    with pytest.raises(MediaSecurityError):
        pipeline.ingest(b"MZ" + b"\x00" * 20, filename="photo.jpg", declared_mime="image/jpeg")
    with pytest.raises(MediaSecurityError):
        pipeline.ingest(
            b"MZ" + b"\x00" * 20,
            filename="payload.bin",
            declared_mime="application/octet-stream",
        )

    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("../../escape.txt", "no")
    with pytest.raises(MediaSecurityError):
        pipeline.ingest(payload.getvalue(), filename="archive.zip", declared_mime="application/zip")

    device_payload = io.BytesIO()
    with zipfile.ZipFile(device_payload, "w") as archive:
        info = zipfile.ZipInfo("device")
        info.external_attr = (0o020000 << 16)  # character-device mode
        archive.writestr(info, b"")
    with pytest.raises(MediaSecurityError):
        pipeline.ingest(
            device_payload.getvalue(),
            filename="device.zip",
            declared_mime="application/zip",
        )


def test_media_pipeline_bounds_compression_dimensions_and_safe_storage(tmp_path: Path) -> None:
    pipeline = NativeSafeMediaPipeline(
        MediaPolicy(
            max_bytes=128,
            max_uncompressed_bytes=256,
            max_image_pixels=10,
            max_archive_entries=2,
        )
    )
    # A valid PNG header advertising more pixels than the policy allows.
    png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + (4).to_bytes(4, "big") * 2
    with pytest.raises(MediaSecurityError):
        pipeline.ingest(png, filename="image.png", declared_mime="image/png")

    text = pipeline.ingest(
        b"hello world",
        filename="note.txt",
        declared_mime="text/plain",
        destination=tmp_path,
    )
    assert text.detected_mime == "text/plain"
    assert text.text == "hello world"
    assert text.path is not None and text.path.is_relative_to(tmp_path)
    assert (text.path.stat().st_mode & 0o777) == 0o600


@pytest.mark.parametrize(
    ("mime", "required_name", "text_name", "text_xml", "document_format"),
    (
        (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "word/document.xml",
            "word/document.xml",
            '<w:document xmlns:w="urn:w"><w:body><w:p><w:r><w:t>Quarterly report</w:t>'
            "</w:r></w:p></w:body></w:document>",
            "docx",
        ),
        (
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "ppt/presentation.xml",
            "ppt/slides/slide1.xml",
            '<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><a:p><a:r><a:t>Launch plan</a:t>'
            "</a:r></a:p></p:sld>",
            "pptx",
        ),
        (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "xl/workbook.xml",
            "xl/sharedStrings.xml",
            '<sst xmlns="urn:x"><si><t>Revenue</t></si><si><t>Cost</t></si></sst>',
            "xlsx",
        ),
    ),
)
def test_media_pipeline_recognizes_and_extracts_bounded_ooxml_text(
    mime: str,
    required_name: str,
    text_name: str,
    text_xml: str,
    document_format: str,
) -> None:
    payload = io.BytesIO()
    manifest = f'<Types><Override PartName="/{required_name}" ContentType="{mime}"/></Types>'
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", manifest)
        if text_name == required_name:
            archive.writestr(required_name, text_xml)
        else:
            archive.writestr(required_name, "<root/>")
            archive.writestr(text_name, text_xml)

    artifact = NativeSafeMediaPipeline().ingest(
        payload.getvalue(),
        filename=f"report.{document_format}",
        declared_mime=mime,
    )

    assert artifact.detected_mime == mime
    assert artifact.kind == "document"
    assert artifact.metadata["format"] == document_format
    assert artifact.metadata["extracted_text_chars"] == len(artifact.text)
    assert any(value in artifact.text for value in ("Quarterly report", "Launch plan", "Revenue"))


def test_media_pipeline_rejects_ooxml_entities_and_duplicate_names() -> None:
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            f'<Types><Override PartName="/word/document.xml" ContentType="{mime}"/></Types>',
        )
        archive.writestr(
            "word/document.xml",
            '<!DOCTYPE x [<!ENTITY boom "unsafe">]><w:document xmlns:w="urn:w">'
            "<w:t>&boom;</w:t></w:document>",
        )
    with pytest.raises(MediaSecurityError, match="declarations"):
        NativeSafeMediaPipeline().ingest(
            payload.getvalue(),
            filename="unsafe.docx",
            declared_mime=mime,
        )

    duplicate = io.BytesIO()
    with zipfile.ZipFile(duplicate, "w") as archive:
        archive.writestr("readme.txt", "first")
        archive.writestr("README.TXT", "second")
    with pytest.raises(MediaSecurityError, match="duplicate"):
        NativeSafeMediaPipeline().ingest(
            duplicate.getvalue(),
            filename="ambiguous.zip",
            declared_mime="application/zip",
        )


def test_external_runtime_configuration_requires_complete_authenticated_capabilities() -> None:
    incomplete = (
        {"XDSH_WEB_ALLOWED_HOSTS": "example.com"},
        {"XDSH_WEB_ALLOWED_PORTS": "443"},
        {"XDSH_WEB_MAX_BYTES": "1000"},
        {"XDSH_WEB_CREDENTIAL_ENV": "WEB_TOKEN"},
        {"XDSH_MCP_ENDPOINT": "https://mcp.example/rpc"},
        {"XDSH_MCP_ALLOWED_TOOLS": "search"},
        {"XDSH_BROWSER_ENDPOINT": "https://browser.example/rpc"},
        {"XDSH_BROWSER_ALLOWED_HOSTS": "target.example"},
    )

    for environment in incomplete:
        with pytest.raises(ExternalConfigurationError):
            external_config_from_env(environment)


def test_public_web_requires_explicit_opt_in_and_never_forwards_credentials() -> None:
    config = external_config_from_env({
        "XDSH_WEB_ALLOWED_HOSTS": "example.com", "XDSH_WEB_PUBLIC": "1",
    })
    clients = build_external_clients(config)
    assert clients.web is not None
    assert clients.web_credential is None
    for env in (
        {"XDSH_WEB_PUBLIC": "1"},
        {"XDSH_WEB_PUBLIC": "yes", "XDSH_WEB_ALLOWED_HOSTS": "example.com"},
        {"XDSH_WEB_PUBLIC": "1", "XDSH_WEB_ALLOWED_HOSTS": "example.com",
         "XDSH_WEB_CREDENTIAL_ENV": "WEB_TOKEN"},
    ):
        with pytest.raises(ExternalConfigurationError):
            external_config_from_env(env)


def test_external_runtime_keeps_secret_values_out_of_configuration_and_audit() -> None:
    environment = {
        "XDSH_WEB_ALLOWED_HOSTS": "example.com",
        "XDSH_WEB_CREDENTIAL_ENV": "WEB_TOKEN",
        "WEB_TOKEN": "runtime-secret-value",
    }

    config = external_config_from_env(environment)
    audit = InMemoryAuditSink()
    clients = build_external_clients(config, audit=audit, environment=environment)

    assert clients.web is not None
    assert clients.web_credential is not None
    assert clients.web_credential.env_name == "WEB_TOKEN"
    assert "runtime-secret-value" not in repr(config)
    assert "runtime-secret-value" not in repr(clients)


def test_loopback_embedding_provider_is_authenticated_bounded_and_audited() -> None:
    endpoint = "http://127.0.0.1:8766/v1/embeddings"
    transport = _FakeTransport(
        {
            endpoint: HttpResponse(
                status=200,
                url=endpoint,
                headers={"Content-Type": "application/json"},
                body=json.dumps(
                    {
                        "data": [
                            {"index": 1, "embedding": [0.0, 2.0, 0.0]},
                            {"index": 0, "embedding": [3.0, 0.0, 0.0]},
                        ]
                    }
                ).encode(),
            )
        }
    )
    credential = "embedding-test-value"
    audit = InMemoryAuditSink()
    provider = LoopbackEmbeddingProvider(
        LoopbackEmbeddingConfig(
            endpoint=endpoint,
            model="local-embedding-v1",
            dimensions=3,
            credential=CredentialRef("EMBEDDING_KEY"),
        ),
        transport=transport,
        environment={"EMBEDDING_KEY": credential},
        audit=audit,
    )

    vectors = provider.embed(("car TOKEN=top-secret-value", "invoice"))

    assert vectors == ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    request = transport.requests[0]
    assert request.headers["Authorization"] == f"Bearer {credential}"
    assert b"top-secret-value" not in (request.body or b"")
    assert [event.outcome for event in audit.events] == ["allowed", "completed"]
    assert credential not in repr(audit.events)


def test_embedding_configuration_and_response_fail_closed() -> None:
    environment = {
        "XDSH_EMBEDDING_ENDPOINT": "http://10.0.0.4:8766/v1/embeddings",
        "XDSH_EMBEDDING_MODEL": "local-embedding-v1",
        "XDSH_EMBEDDING_DIMENSIONS": "3",
        "XDSH_EMBEDDING_CREDENTIAL_ENV": "EMBEDDING_KEY",
        "EMBEDDING_KEY": "embedding-test-value",
    }
    with pytest.raises(SemanticEmbeddingConfigurationError, match="loopback"):
        semantic_provider_from_env(environment)
    with pytest.raises(SemanticEmbeddingConfigurationError, match="incomplete"):
        semantic_provider_from_env({"XDSH_EMBEDDING_MODEL": "local-embedding-v1"})
    assert semantic_provider_from_env({}) is None

    endpoint = "http://127.0.0.1:8766/v1/embeddings"
    transport = _FakeTransport(
        {
            endpoint: HttpResponse(
                status=200,
                url=endpoint,
                headers={"Content-Type": "application/json"},
                body=b'{"data":[{"index":0,"embedding":[1,NaN,0]}]}',
            )
        }
    )
    provider = LoopbackEmbeddingProvider(
        LoopbackEmbeddingConfig(
            endpoint=endpoint,
            model="local-embedding-v1",
            dimensions=3,
            credential=CredentialRef("EMBEDDING_KEY"),
        ),
        transport=transport,
        environment={"EMBEDDING_KEY": "embedding-test-value"},
    )
    with pytest.raises(SemanticEmbeddingError, match="invalid JSON"):
        provider.embed(("bounded query",))


def test_external_runtime_allows_only_explicit_loopback_gateway_ports() -> None:
    environment = {
        "XDSH_MCP_ENDPOINT": "http://127.0.0.1:8765/mcp",
        "XDSH_MCP_ALLOWED_HOSTS": "127.0.0.1",
        "XDSH_MCP_ALLOWED_PORTS": "8765",
        "XDSH_MCP_CREDENTIAL_ENV": "MCP_TOKEN",
        "XDSH_MCP_ALLOWED_TOOLS": "web_fetch",
        "MCP_TOKEN": "local-gateway-secret",
    }

    clients = build_external_clients(
        external_config_from_env(environment),
        environment=environment,
    )

    assert clients.mcp is not None
    validated = clients.mcp.policy.validate("http://127.0.0.1:8765/mcp")
    assert validated.hostname == "127.0.0.1"
    with pytest.raises(ExternalPolicyError):
        clients.mcp.policy.validate("http://127.0.0.1:8766/mcp")


def test_external_runtime_still_blocks_private_non_loopback_gateways() -> None:
    environment = {
        "XDSH_MCP_ENDPOINT": "https://10.20.30.40/mcp",
        "XDSH_MCP_ALLOWED_HOSTS": "10.20.30.40",
        "XDSH_MCP_CREDENTIAL_ENV": "MCP_TOKEN",
        "XDSH_MCP_ALLOWED_TOOLS": "web_fetch",
        "MCP_TOKEN": "private-gateway-secret",
    }

    clients = build_external_clients(
        external_config_from_env(environment),
        environment=environment,
    )

    assert clients.mcp is not None
    with pytest.raises(ExternalPolicyError):
        clients.mcp.policy.validate("https://10.20.30.40/mcp")


def test_media_pipeline_bounds_gzip_and_inspects_decompressed_tar() -> None:
    pipeline = NativeSafeMediaPipeline(
        MediaPolicy(max_bytes=512, max_uncompressed_bytes=1_024),
    )
    text = pipeline.ingest(
        gzip.compress(b"bounded preview"),
        filename="notes.txt.gz",
        declared_mime="application/gzip",
    )
    assert text.text == "bounded preview"
    assert text.metadata["uncompressed_bytes"] == len(b"bounded preview")

    tar_payload = io.BytesIO()
    with tarfile.open(fileobj=tar_payload, mode="w") as archive:
        info = tarfile.TarInfo("../../escape.txt")
        info.size = 2
        archive.addfile(info, io.BytesIO(b"no"))
    compressed_tar = gzip.compress(tar_payload.getvalue())
    with pytest.raises(MediaSecurityError):
        pipeline.ingest(
            compressed_tar,
            filename="unsafe.tar.gz",
            declared_mime="application/gzip",
        )

    bomb = gzip.compress(b"x" * 2_000)
    with pytest.raises(MediaSecurityError):
        pipeline.ingest(
            bomb,
            filename="bomb.gz",
            declared_mime="application/gzip",
        )
    with pytest.raises(MediaSecurityError):
        pipeline.ingest(
            gzip.compress(b"first") + gzip.compress(b"second"),
            filename="concatenated.gz",
            declared_mime="application/gzip",
        )


def test_media_pipeline_rejects_dangling_destination_symlink(tmp_path: Path) -> None:
    target = tmp_path / "outside"
    destination = tmp_path / "attachments"
    destination.symlink_to(target, target_is_directory=True)
    pipeline = NativeSafeMediaPipeline()
    with pytest.raises(MediaSecurityError):
        pipeline.ingest(
            b"safe text",
            filename="note.txt",
            declared_mime="text/plain",
            destination=destination,
        )
    assert not target.exists()


def test_media_pipeline_turns_deeply_nested_json_into_a_bounded_failure() -> None:
    pipeline = NativeSafeMediaPipeline(MediaPolicy(max_bytes=10_000, max_text_chars=1_000))
    with pytest.raises(MediaSecurityError):
        pipeline.ingest(
            b"{" * 2_000,
            filename="nested.json",
            declared_mime="application/json",
        )
