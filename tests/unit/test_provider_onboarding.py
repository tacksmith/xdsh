from __future__ import annotations

import json
import threading
from collections.abc import Iterator, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import pytest

from xdsh.core.i18n import language_codes
from xdsh.core.provider_ui_i18n import provider_ui, validate_provider_ui
from xdsh.core.providers import ProviderConnection, ProviderError, ProviderRegistry
from xdsh.ops.model_gateway import (
    LiteLlmMessagesBackend,
    ModelGatewayServer,
    ProviderRequestError,
    _chunk,
    validate_message,
)
from xdsh.ops.providers import run_wizard
from xdsh.telegram.provider_setup import TelegramProviderSetup


def _route(model: str = "test-model") -> ProviderConnection:
    return ProviderConnection(model, "test", "anthropic", "https://example.com", "TEST_KEY")


def test_tui_confirm_and_cancel_share_the_real_registry(tmp_path: Path) -> None:
    registry = ProviderRegistry(tmp_path / "providers")
    answers = iter(["test", "anthropic", "https://example.com", "test-model", "n"])
    output: list[str] = []
    assert not run_wizard(
        registry,
        read=lambda _: next(answers),
        read_secret=lambda _: "synthetic-key",
        write=output.append,
    )
    assert registry.connections() == ()
    answers = iter(["test", "anthropic", "https://example.com", "test-model", "y"])
    assert run_wizard(
        registry,
        read=lambda _: next(answers),
        read_secret=lambda _: "synthetic-key",
        write=output.append,
    )
    assert registry.connections()[0].model == "test-model"
    assert "synthetic-key" not in "\n".join(output)


@pytest.mark.parametrize("locale", language_codes())
def test_telegram_approval_is_private_owner_bound_once_and_secret_free(
    tmp_path: Path, locale: str,
) -> None:
    validate_provider_ui()
    registry = ProviderRegistry(tmp_path / "providers")
    setup = TelegramProviderSetup(registry, language=lambda chat: locale)
    assert provider_ui(locale, "catalog") in setup.catalog(chat_id=7).text
    assert provider_ui(locale, "private") in setup.start(-1, 7).text
    assert provider_ui(locale, "step0") in setup.start(7, 7).text
    for index, text in enumerate(["test", "openai", "http://127.0.0.1:8080/v1", "test-model"]):
        step = setup.consume(7, 7, text)
        assert step is not None and provider_ui(locale, f"step{index+1}") in step.text
    confirmation = setup.consume(7, 7, "synthetic-key")
    assert confirmation is not None and confirmation.markup is not None
    assert provider_ui(locale, "confirm") in confirmation.text
    assert "synthetic-key" not in confirmation.text
    assert "synthetic-key" not in repr(confirmation.markup)
    callback = confirmation.markup.rows[0][0].callback_data
    assert registry.connections() == ()
    assert setup.decide(7, 8, callback) is None
    saved = setup.decide(7, 7, callback)
    assert saved is not None and provider_ui(locale, "saved") in saved.text
    assert setup.decide(7, 7, callback) is None
    assert len(registry.connections()) == 1


def test_telegram_expired_input_is_consumed_not_sent_to_agent(tmp_path: Path) -> None:
    now = [0.0]
    setup = TelegramProviderSetup(ProviderRegistry(tmp_path / "providers"), clock=lambda: now[0])
    setup.start(7, 7)
    now[0] = 601
    reply = setup.consume(7, 7, "synthetic-key")
    assert reply is not None and "expired" in reply.text
    assert "synthetic-key" not in reply.text


def test_slash_prefixed_credential_cannot_escape_the_setup_flow(tmp_path: Path) -> None:
    setup = TelegramProviderSetup(ProviderRegistry(tmp_path / "providers"))
    setup.start(7, 7)
    for text in ["test", "openai", "http://127.0.0.1:8080/v1", "test-model"]:
        setup.consume(7, 7, text)
    reply = setup.consume(7, 7, "/opaque-synthetic-credential")
    assert reply is not None and reply.markup is not None
    assert "opaque-synthetic-credential" not in reply.text


@pytest.mark.parametrize("field", ["api_key", "api_base", "fallbacks", "custom_llm_provider"])
def test_request_cannot_override_an_operator_route(field: str) -> None:
    with pytest.raises(ProviderError, match="overrides"):
        validate_message(
            {
                "model": "test-model",
                "max_tokens": 16,
                "messages": [{"role": "user", "content": "test"}],
                field: "untrusted",
            },
            [_route()],
        )


def test_unknown_model_never_uses_any_other_route() -> None:
    with pytest.raises(ProviderError, match="No explicit route"):
        validate_message(
            {
                "model": "not-registered",
                "max_tokens": 16,
                "messages": [{"role": "user", "content": "test"}],
            },
            [_route()],
        )


class _Backend:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def create(
        self,
        route: ProviderConnection,
        payload: Mapping[str, object],
        key: str,
    ) -> object:
        assert key == "synthetic-key"
        self.calls.append(route.model)
        if payload.get("stream"):
            return iter(
                [
                    {"type": "message_start", "message": {"model": route.model}},
                    {
                        "type": "content_block_delta",
                        "delta": {
                            "type": "input_json_delta",
                            "partial_json": '{"value":',
                        },
                    },
                    {"type": "message_stop"},
                ]
            )
        return {"model": route.model, "content": [{"type": "text", "text": "OK"}]}


def test_loopback_gateway_hot_loads_exact_routes_and_preserves_tool_stream(tmp_path: Path) -> None:
    registry = ProviderRegistry(tmp_path / "providers")
    registry.add(_route(), approved=True, credential="synthetic-key")
    backend = _Backend()
    try:
        server = ModelGatewayServer(registry, token="g" * 32, port=0, backend=backend)
    except PermissionError:
        pytest.skip("loopback binding is not permitted in this sandbox")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    opener = build_opener(ProxyHandler({}))
    base = f"http://127.0.0.1:{server.port}"
    try:
        with pytest.raises(HTTPError) as unauthorized:
            opener.open(base + "/model/info", timeout=2)
        assert unauthorized.value.code == 401
        registry.add(_route("second"), approved=True)
        with opener.open(
            Request(
                base + "/model/info",
                headers={
                    "Authorization": "Bearer " + "g" * 32,
                },
            ),
            timeout=2,
        ) as response:
            data = json.load(response)
            assert len(data["data"]) == 2
            assert "synthetic-key" not in json.dumps(data)
        request = Request(
            base + "/v1/messages",
            data=json.dumps(
                {
                    "model": "second",
                    "max_tokens": 16,
                    "stream": True,
                    "messages": [{"role": "user", "content": "test"}],
                }
            ).encode(),
            headers={"Content-Type": "application/json", "x-api-key": "g" * 32},
        )
        with opener.open(request, timeout=2) as response:
            wire = response.read().decode()
            assert "input_json_delta" in wire
            assert response.headers["x-litellm-model-id"] == _route("second").route_id
        assert backend.calls == ["second"]
    finally:
        server.close()
        thread.join(2)


@pytest.mark.parametrize("engine", ["anthropic", "openai", "azure", "gemini"])
def test_real_sdk_uses_messages_or_chat_completions_and_refuses_redirects(engine: str) -> None:
    pytest.importorskip("litellm")
    requests: list[str] = []
    redirect = [False]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_POST(self) -> None:
            requests.append(self.path)
            incoming = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if redirect[0]:
                self.send_response(307)
                self.send_header("Location", "/credential-must-not-reach-here")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if incoming.get("stream") and engine == "anthropic":
                events = [
                    {
                        "type": "message_start",
                        "message": {
                            "id": "msg_test",
                            "type": "message",
                            "role": "assistant",
                            "model": "test-model",
                            "content": [],
                            "stop_reason": None,
                            "usage": {"input_tokens": 1, "output_tokens": 0},
                        },
                    },
                    {
                        "type": "content_block_start",
                        "index": 0,
                        "content_block": {
                            "type": "tool_use",
                            "id": "tool_test",
                            "name": "probe",
                            "input": {},
                        },
                    },
                    {
                        "type": "content_block_delta",
                        "index": 0,
                        "delta": {
                            "type": "input_json_delta",
                            "partial_json": '{"value":"OK"}',
                        },
                    },
                    {"type": "content_block_stop", "index": 0},
                    {
                        "type": "message_delta",
                        "delta": {"stop_reason": "tool_use"},
                        "usage": {"output_tokens": 1},
                    },
                    {"type": "message_stop"},
                ]
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                for event in events:
                    self.wfile.write(_chunk(event))
                    self.wfile.flush()
                self.close_connection = True
                return
            body: dict[str, object]
            if engine == "anthropic":
                body = {
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "model": "test-model",
                    "content": [{"type": "text", "text": "OK"}],
                    "stop_reason": "end_turn",
                    "usage": {"input_tokens": 1, "output_tokens": 1},
                }
            elif engine == "gemini":
                body = {
                    "candidates": [{
                        "content": {"role": "model", "parts": [{"text": "OK"}]},
                        "finishReason": "STOP", "index": 0,
                    }],
                    "usageMetadata": {
                        "promptTokenCount": 1, "candidatesTokenCount": 1,
                        "totalTokenCount": 2,
                    },
                    "modelVersion": "test-model",
                }
            else:
                body = {
                    "id": "test",
                    "object": "chat.completion",
                    "created": 1,
                    "model": "test-model",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "OK"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                }
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    try:
        upstream = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    except PermissionError:
        pytest.skip("loopback binding is not permitted in this sandbox")
    thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{upstream.server_port}"
        if engine == "openai":
            base += "/v1"
        route = ProviderConnection(
            "test-model", "test", engine, base, "TEST_KEY",
            "2025-01-01-preview" if engine == "azure" else None,
        )
        backend = LiteLlmMessagesBackend()
        payload = {
            "model": "test-model",
            "max_tokens": 16,
            "stream": False,
            "messages": [{"role": "user", "content": "test"}],
        }
        result = backend.create(route, payload, "synthetic-test-key")
        assert result is not None
        assert len(requests) == 1
        if engine == "anthropic":
            assert requests[0] == "/v1/messages"
        elif engine == "openai":
            assert requests[0] == "/v1/chat/completions"
        elif engine == "azure":
            assert requests[0] == (
                "/openai/deployments/test-model/chat/completions?api-version=2025-01-01-preview"
            )
        else:
            assert "test-model:generateContent" in requests[0]
        if engine == "anthropic":
            streamed = backend.create(route, {**payload, "stream": True}, "synthetic-test-key")
            wire = b"".join(_chunk(item) for item in cast(Iterator[object], streamed))
            assert b"input_json_delta" in wire and b"message_stop" in wire
        redirect[0] = True
        with pytest.raises(ProviderRequestError):
            backend.create(route, payload, "synthetic-test-key")
        assert "/credential-must-not-reach-here" not in requests
        backend.close()
    finally:
        upstream.shutdown()
        upstream.server_close()
        thread.join(2)
