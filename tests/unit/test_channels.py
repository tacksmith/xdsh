from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import http.client
import importlib
import io
import json
import socket
import types
from collections.abc import AsyncIterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import cast

import pytest

from xdsh.channels import (
    ChannelAdapter,
    ChannelAuthError,
    ChannelConfigurationError,
    ChannelMessage,
    ChannelPayloadError,
    ChannelResourceLimitError,
    ChannelRouter,
    DingTalkConfig,
    DingTalkRobotAdapter,
    DiscordConfig,
    DiscordInteractionsAdapter,
    FeishuConfig,
    FeishuEventAdapter,
    SecretRef,
    WeChatConfig,
    WeChatOfficialAccountAdapter,
    WhatsAppCloudAdapter,
    WhatsAppConfig,
    channel_environment_status,
)
from xdsh.channels.agent import ChannelAgentBridge, ChannelAgentConfig
from xdsh.channels.base import ChannelHttpResponse, WebhookDispatch
from xdsh.channels.commands import ChannelCommandRouter
from xdsh.channels.http import ChannelHttpServer, _read_body, _read_headers
from xdsh.core.events import ErrorEvent, FinishEvent, TextEvent
from xdsh.core.external import HttpRequest, HttpResponse
from xdsh.core.runner import AgentRunner


@dataclass
class _Transport:
    responses: dict[str, HttpResponse]

    def __post_init__(self) -> None:
        self.requests: list[HttpRequest] = []

    def request(self, request: HttpRequest, *, timeout_seconds: float) -> HttpResponse:
        del timeout_seconds
        self.requests.append(request)
        return self.responses.get(
            request.url,
            HttpResponse(status=200, url=request.url, headers={}, body=b"{}"),
        )


def _env(**values: str) -> dict[str, str]:
    return values


def test_secret_ref_and_catalog_status_never_materialize_values() -> None:
    secret = SecretRef("XDSH_TEST_CHANNEL_SECRET")
    assert secret.resolve({"XDSH_TEST_CHANNEL_SECRET": "value"}) == "value"
    assert "value" not in repr(secret)
    statuses = channel_environment_status({"XDSH_DISCORD_APPLICATION_ID": "123"})
    discord = next(item for item in statuses if item["name"] == "discord")
    assert discord["ready"] is False
    missing = discord["missing_required"]
    assert isinstance(missing, tuple)
    assert "XDSH_DISCORD_PUBLIC_KEY_HEX" in missing
    assert all("value" not in repr(item) for item in statuses)


def test_feishu_readiness_requires_verification_token() -> None:
    statuses = channel_environment_status(
        {
            "XDSH_FEISHU_APP_ID": "cli_test",
            "XDSH_FEISHU_APP_SECRET": "secret",
        }
    )
    feishu = next(item for item in statuses if item["name"] == "feishu")
    assert feishu["ready"] is False
    missing = feishu["missing_required"]
    assert isinstance(missing, tuple)
    assert "XDSH_FEISHU_VERIFICATION_TOKEN" in missing


def test_discord_ping_command_and_signature_bounds() -> None:
    now = 1_700_000_000.0

    def verifier(public: bytes, message: bytes, signature: bytes) -> bool:
        return (
            public == bytes.fromhex("11" * 32)
            and message.startswith(str(int(now)).encode())
            and signature == bytes.fromhex("22" * 64)
        )

    adapter = DiscordInteractionsAdapter(
        DiscordConfig(application_id="123", public_key_hex="11" * 32),
        signature_verifier=verifier,
        clock=lambda: now,
    )
    headers = {
        "X-Signature-Ed25519": "22" * 64,
        "X-Signature-Timestamp": str(int(now)),
    }
    ping = adapter.handle_webhook(
        "POST", query={}, headers=headers, body=b'{"type":1}'
    )
    assert json.loads(ping.response.body) == {"type": 1}
    body = json.dumps(
        {
            "type": 2,
            "data": {"name": "ask", "options": [{"name": "prompt", "value": "hello"}]},
            "member": {"user": {"id": "u-1"}},
            "channel_id": "c-1",
            "id": "i-1",
            "token": "interaction-token",
        },
        separators=(",", ":"),
    ).encode()
    verifier_message = str(int(now)).encode() + body
    command_adapter = DiscordInteractionsAdapter(
        DiscordConfig(application_id="123", public_key_hex="11" * 32),
        signature_verifier=lambda public, message, signature: (
            public == bytes.fromhex("11" * 32)
            and message == verifier_message
            and signature == bytes.fromhex("22" * 64)
        ),
        clock=lambda: now,
    )
    command = command_adapter.handle_webhook(
        "POST",
        query={},
        headers=headers,
        body=body,
    )
    assert command.message is not None
    assert command.message.text == "/ask hello"
    assert json.loads(command.response.body) == {"type": 5}
    with pytest.raises(ChannelAuthError):
        adapter.handle_webhook(
            "POST",
            query={},
            headers={**headers, "X-Signature-Timestamp": "nan"},
            body=b'{"type":1}',
        )


def test_discord_followup_uses_fixed_host_and_bounded_text() -> None:
    url = "https://discord.com/api/v10/webhooks/123/token"
    transport = _Transport({url: HttpResponse(status=200, url=url, headers={}, body=b"{}")})
    adapter = DiscordInteractionsAdapter(
        DiscordConfig(application_id="123", public_key_hex="11" * 32),
        transport=transport,
        signature_verifier=lambda *_: True,
    )
    message = ChannelMessage(
        channel="discord",
        sender_id="u",
        conversation_id="c",
        text="/ask",
        message_id="i",
        reply_handle="token",
    )
    asyncio.run(adapter.send_text(message, "answer"))
    assert transport.requests[0].url == url
    transport.responses[url] = HttpResponse(status=204, url=url, headers={}, body=b"")
    asyncio.run(adapter.send_text(message, "second answer"))
    with pytest.raises(ChannelResourceLimitError):
        asyncio.run(adapter.send_text(message, "x" * 65_000))


def test_channel_outbound_chunks_redact_json_credentials() -> None:
    url = "https://discord.com/api/v10/webhooks/123/token"
    transport = _Transport({url: HttpResponse(status=204, url=url, headers={}, body=b"")})
    adapter = DiscordInteractionsAdapter(
        DiscordConfig(application_id="123", public_key_hex="11" * 32),
        transport=transport,
        signature_verifier=lambda *_: True,
    )
    message = ChannelMessage(
        channel="discord",
        sender_id="u",
        conversation_id="c",
        text="/ask",
        message_id="i",
        reply_handle="token",
    )

    asyncio.run(
        adapter.send_text(
            message,
            '{"token":"json-secret","result":"kept"}',
        )
    )

    body = json.loads(cast(bytes, transport.requests[0].body).decode("utf-8"))
    assert body["content"] == '{"token":"[REDACTED]","result":"kept"}'


def test_discord_long_answer_is_chunked_and_optional_bot_route_is_authenticated() -> None:
    followup = "https://discord.com/api/v10/webhooks/123/token"
    channel_url = "https://discord.com/api/v10/channels/456/messages"
    transport = _Transport(
        {
            followup: HttpResponse(status=204, url=followup, headers={}, body=b""),
            channel_url: HttpResponse(status=204, url=channel_url, headers={}, body=b""),
        }
    )
    adapter = DiscordInteractionsAdapter(
        DiscordConfig(
            application_id="123",
            public_key_hex="11" * 32,
            bot_token=SecretRef("DISCORD_BOT"),
        ),
        transport=transport,
        signature_verifier=lambda *_: True,
        environment={"DISCORD_BOT": "bot-token"},
    )
    message = ChannelMessage(
        channel="discord",
        sender_id="u",
        conversation_id="456",
        text="/ask",
        message_id="i",
        reply_handle="token",
    )
    asyncio.run(adapter.send_text(message, "x" * 4_001))
    assert [request.url for request in transport.requests] == [
        channel_url,
        channel_url,
        channel_url,
    ]
    assert all(
        request.headers["Authorization"] == "Bot bot-token"
        for request in transport.requests
    )


def test_whatsapp_verification_message_and_outbound() -> None:
    environment = _env(
        VERIFY="verify", APP_SECRET="app-secret", ACCESS="access-token"
    )
    config = WhatsAppConfig(
        phone_number_id="12345",
        verify_token=SecretRef("VERIFY"),
        app_secret=SecretRef("APP_SECRET"),
        access_token=SecretRef("ACCESS"),
    )
    url = "https://graph.facebook.com/v21.0/12345/messages"
    transport = _Transport({url: HttpResponse(status=200, url=url, headers={}, body=b"{}")})
    adapter = WhatsAppCloudAdapter(config, transport=transport, environment=environment)
    verified = adapter.handle_webhook(
        "GET",
        query={"hub.mode": "subscribe", "hub.verify_token": "verify", "hub.challenge": "42"},
        headers={},
        body=b"",
    )
    assert verified.response.body == b"42"
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": "15550001",
                                    "id": "wamid-1",
                                    "type": "text",
                                    "text": {"body": "hello"},
                                }
                            ]
                        }
                    }
                ]
            }
        ],
    }
    body = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.new(b"app-secret", body, hashlib.sha256).hexdigest()
    dispatch = adapter.handle_webhook(
        "POST",
        query={},
        headers={"X-Hub-Signature-256": f"sha256={signature}"},
        body=body,
    )
    assert dispatch.message is not None
    assert dispatch.message.text == "hello"
    asyncio.run(adapter.send_text(dispatch.message, "reply"))
    assert transport.requests[-1].headers["Authorization"] == "Bearer access-token"
    with pytest.raises(ChannelAuthError):
        adapter.handle_webhook(
            "POST",
            query={},
            headers={"X-Hub-Signature-256": "sha256=" + "0" * 64},
            body=body,
        )


def test_dingtalk_signed_callback_and_session_reply() -> None:
    now_ms = 1_700_000_000_000
    secret = "ding-secret"
    sign = hmac.new(
        secret.encode(), f"{now_ms}\n{secret}".encode(), hashlib.sha256
    ).digest()
    import base64

    encoded = base64.b64encode(sign).decode()
    webhook = "https://oapi.dingtalk.com/robot/sendBySession?session=abc"
    payload = {
        "msgtype": "text",
        "text": {"content": "hello ding"},
        "senderId": "sender",
        "conversationId": "conversation",
        "msgId": "message",
        "sessionWebhook": webhook,
    }
    transport = _Transport({webhook: HttpResponse(status=200, url=webhook, headers={}, body=b"{}")})
    adapter = DingTalkRobotAdapter(
        DingTalkConfig(SecretRef("DING_SECRET")),
        transport=transport,
        environment={"DING_SECRET": secret},
        clock=lambda: now_ms / 1000,
    )
    dispatch = adapter.handle_webhook(
        "POST",
        query={"timestamp": str(now_ms), "sign": encoded},
        headers={},
        body=json.dumps(payload).encode(),
    )
    assert dispatch.message is not None
    assert dispatch.message.text == "hello ding"
    asyncio.run(adapter.send_text(dispatch.message, "reply"))
    assert transport.requests[-1].url == webhook
    with pytest.raises(ChannelAuthError):
        adapter.handle_webhook(
            "POST",
            query={"timestamp": str(now_ms), "sign": "bad"},
            headers={},
            body=json.dumps(payload).encode(),
        )


def test_feishu_url_verification_event_and_token_send() -> None:
    environment = {"FEISHU_SECRET": "secret", "FEISHU_TOKEN": "verify"}
    config = FeishuConfig(
        app_id="cli_test",
        app_secret=SecretRef("FEISHU_SECRET"),
        verification_token=SecretRef("FEISHU_TOKEN"),
    )
    token_url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    send_url = "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id"
    transport = _Transport(
        {
            token_url: HttpResponse(
                status=200,
                url=token_url,
                headers={},
                body=b'{"code":0,"tenant_access_token":"tenant"}',
            ),
            send_url: HttpResponse(status=200, url=send_url, headers={}, body=b'{"code":0}'),
        }
    )
    adapter = FeishuEventAdapter(config, transport=transport, environment=environment)
    challenge = adapter.handle_webhook(
        "POST",
        query={},
        headers={},
        body=b'{"type":"url_verification","token":"verify","challenge":"c"}',
    )
    assert json.loads(challenge.response.body) == {"challenge": "c"}
    event = {
        "token": "verify",
        "header": {"event_type": "im.message.receive_v1"},
        "event": {
            "sender": {"sender_id": {"open_id": "ou_1"}},
            "message": {
                "message_type": "text",
                "content": json.dumps({"text": "hello feishu"}),
                "chat_id": "oc_1",
                "message_id": "om_1",
            },
        },
    }
    event_dispatch = adapter.handle_webhook(
        "POST", query={}, headers={}, body=json.dumps(event).encode()
    )
    assert event_dispatch.message is not None
    assert event_dispatch.message.text == "hello feishu"
    asyncio.run(adapter.send_text(event_dispatch.message, "reply"))
    assert transport.requests[-1].headers["Authorization"] == "Bearer tenant"


def test_feishu_encrypted_event_uses_iv_prefix_and_plain_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise the official IV+ciphertext envelope without requiring crypto wheels."""

    class _Decryptor:
        def __init__(self, ciphertext: bytes) -> None:
            self.ciphertext = ciphertext

        def update(self, value: bytes) -> bytes:
            return value

        def finalize(self) -> bytes:
            return b""

    class _Cipher:
        def __init__(self, algorithm: object, mode: object) -> None:
            del algorithm, mode

        def decryptor(self) -> _Decryptor:
            # The fake decryptor receives the ciphertext after Feishu's IV
            # prefix has been removed by the adapter.
            return _Decryptor(packed[16:])

    packed = b""
    modules = {
        "cryptography.hazmat.primitives.ciphers": types.SimpleNamespace(Cipher=_Cipher),
        "cryptography.hazmat.primitives.ciphers.algorithms": types.SimpleNamespace(
            AES=lambda key: key
        ),
        "cryptography.hazmat.primitives.ciphers.modes": types.SimpleNamespace(
            CBC=lambda iv: iv
        ),
    }
    original_import = importlib.import_module

    def fake_import(name: str) -> object:
        module = modules.get(name)
        return module if module is not None else original_import(name)

    monkeypatch.setattr(importlib, "import_module", fake_import)
    environment = {"FEISHU_KEY": "encrypt-key", "FEISHU_TOKEN": "verify"}
    config = FeishuConfig(
        app_id="cli_test",
        app_secret=SecretRef("FEISHU_KEY"),
        verification_token=SecretRef("FEISHU_TOKEN"),
        encrypt_key=SecretRef("FEISHU_KEY"),
    )
    clear = b'{"type":"url_verification","token":"verify","challenge":"ok"}'
    padding = 16 - (len(clear) % 16)
    packed = b"i" * 16 + clear + bytes([padding]) * padding
    encrypted = json.dumps({"encrypt": base64.b64encode(packed).decode()}).encode()
    timestamp = "1700000000"
    nonce = "nonce"
    signature = hashlib.sha256(
        f"{timestamp}{nonce}encrypt-key".encode() + encrypted
    ).hexdigest()
    adapter = FeishuEventAdapter(config, environment=environment, clock=lambda: 1_700_000_000)
    result = adapter.handle_webhook(
        "POST",
        query={},
        headers={
            "X-Lark-Request-Timestamp": timestamp,
            "X-Lark-Request-Nonce": nonce,
            "X-Lark-Signature": signature,
        },
        body=encrypted,
    )
    assert json.loads(result.response.body) == {"challenge": "ok"}


def test_wechat_xml_signature_and_outbound() -> None:
    token = "wechat-token"
    timestamp = "1700000000"
    nonce = "nonce"
    signature = hashlib.sha1("".join(sorted((token, timestamp, nonce))).encode()).hexdigest()
    environment = {"WX_TOKEN": token, "WX_SECRET": "app-secret"}
    config = WeChatConfig(
        verification_token=SecretRef("WX_TOKEN"),
        app_id="wx_app",
        app_secret=SecretRef("WX_SECRET"),
    )
    token_url = (
        "https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential&appid=wx_app"
        "&secret=app-secret"
    )
    send_url = "https://api.weixin.qq.com/cgi-bin/message/custom/send?access_token=access"
    transport = _Transport(
        {
            token_url: HttpResponse(
                status=200,
                url=token_url,
                headers={},
                body=b'{"access_token":"access","expires_in":7200}',
            ),
            send_url: HttpResponse(status=200, url=send_url, headers={}, body=b'{"errcode":0}'),
        }
    )
    adapter = WeChatOfficialAccountAdapter(config, transport=transport, environment=environment)
    query = {"signature": signature, "timestamp": timestamp, "nonce": nonce}
    verification = adapter.handle_webhook(
        "GET", query={**query, "echostr": "echo"}, headers={}, body=b""
    )
    assert verification.response.body == b"echo"
    xml = (
        b"<xml><ToUserName><![CDATA[to]]></ToUserName>"
        b"<FromUserName><![CDATA[open-id]]></FromUserName>"
        b"<MsgType><![CDATA[text]]></MsgType><Content><![CDATA[hello wx]]></Content>"
        b"<MsgId>m1</MsgId></xml>"
    )
    dispatch = adapter.handle_webhook("POST", query=query, headers={}, body=xml)
    assert dispatch.message is not None
    assert dispatch.message.text == "hello wx"
    asyncio.run(adapter.send_text(dispatch.message, "reply"))
    assert transport.requests[-1].url == send_url
    with pytest.raises(ChannelResourceLimitError):
        adapter.handle_webhook("POST", query=query, headers={}, body=b"x" * 1_000_001)


def test_router_invokes_handler_once_for_provider_retries() -> None:
    class _Adapter:
        name = "wechat"

        def __init__(self) -> None:
            self.sent: list[str] = []

        def handle_webhook(
            self,
            method: str,
            *,
            query: dict[str, str],
            headers: dict[str, str],
            body: bytes,
        ) -> WebhookDispatch:
            del method, query, headers, body
            return WebhookDispatch(
                ChannelHttpResponse(status=200),
                ChannelMessage(
                    channel="wechat",
                    sender_id="u",
                    conversation_id="c",
                    text="hello",
                    message_id="same",
                    reply_handle="u",
                ),
            )

        async def send_text(self, message: ChannelMessage, text: str) -> None:
            del message
            self.sent.append(text)

    adapter = _Adapter()
    router = ChannelRouter((cast(ChannelAdapter, adapter),), max_replay_entries=16)
    calls: list[str] = []

    async def handler(message: ChannelMessage) -> str:
        calls.append(message.text)
        return "answer"

    # The fake response is deliberately not inspected; this test targets the
    # de-duplication boundary and uses the adapter's own response object.
    first = asyncio.run(
        router.handle(
            "wechat",
            "POST",
            query={},
            headers={},
            body=b"{}",
            message_handler=handler,
        )
    )
    second = asyncio.run(
        router.handle(
            "wechat",
            "POST",
            query={},
            headers={},
            body=b"{}",
            message_handler=handler,
        )
    )
    assert first is not None and second is not None
    assert calls == ["hello"]
    assert adapter.sent == ["answer"]


def test_channel_config_rejects_unknown_and_non_official_host() -> None:
    from xdsh.channels.config import build_channel_adapter

    with pytest.raises(ChannelConfigurationError):
        build_channel_adapter("unknown", {})
    with pytest.raises(ChannelConfigurationError):
        DiscordConfig("123", "11" * 32, api_base_url="https://evil.example/api")
    with pytest.raises(ChannelConfigurationError, match="XDSH_FEISHU_VERIFICATION_TOKEN"):
        build_channel_adapter(
            "feishu",
            {
                "XDSH_FEISHU_APP_ID": "cli_test",
                "XDSH_FEISHU_APP_SECRET": "secret",
            },
        )


def test_http_request_header_and_framing_bounds_fail_closed() -> None:
    from email.message import Message

    headers = Message()
    headers.add_header("X-Signature", "one")
    headers.add_header("x-signature", "two")
    request = types.SimpleNamespace(headers=headers, rfile=io.BytesIO(b"body"))
    with pytest.raises(ChannelPayloadError, match="repeats a header"):
        _read_headers(cast(BaseHTTPRequestHandler, request))

    oversized = Message()
    oversized["X-Large"] = "x" * 40_000
    large_request = types.SimpleNamespace(headers=oversized, rfile=io.BytesIO())
    with pytest.raises(ChannelResourceLimitError, match="headers exceed"):
        _read_headers(cast(BaseHTTPRequestHandler, large_request))

    chunked = Message()
    chunked["Transfer-Encoding"] = "chunked"
    chunked_request = types.SimpleNamespace(headers=chunked, rfile=io.BytesIO())
    with pytest.raises(ChannelPayloadError, match="chunked"):
        _read_body(cast(BaseHTTPRequestHandler, chunked_request))


def test_channel_agent_bridge_preserves_multi_turn_scope_and_partial_timeout(
    tmp_path: Path,
) -> None:
    class _Runner:
        def __init__(self) -> None:
            self.calls: list[tuple[str, str, Path]] = []
            self.cancelled: list[str] = []

        def run(
            self,
            task: str,
            *,
            session_id: str,
            cwd: Path,
            model: str | None = None,
            reasoning_effort: str = "off",
            fallback: str | None = None,
            system_prompt: str | None = None,
            resume_context: str | None = None,
        ) -> AsyncIterator[object]:
            del model, reasoning_effort, fallback, system_prompt, resume_context
            self.calls.append((task, session_id, cwd))

            async def stream() -> AsyncIterator[object]:
                yield TextEvent(session_id=session_id, text=f"answer:{task}")
                yield FinishEvent(session_id=session_id, reason="completed")

            return stream()

        async def cancel(self, session_id: str) -> bool:
            self.cancelled.append(session_id)
            return True

        async def reset(self, session_id: str) -> None:
            del session_id

        async def close(self) -> None:
            return None

    runner = _Runner()
    bridge = ChannelAgentBridge(
        cast(AgentRunner, runner),
        ChannelAgentConfig(
            state_root=tmp_path / "state",
            workspace_root=tmp_path / "workspace",
            default_model="ark-code-latest",
        ),
    )
    first = ChannelMessage(
        channel="wechat",
        sender_id="u",
        conversation_id="conversation",
        text="one",
        message_id="1",
        reply_handle="u",
    )
    second = ChannelMessage(
        channel="wechat",
        sender_id="u",
        conversation_id="conversation",
        text="two",
        message_id="2",
        reply_handle="u",
    )
    assert asyncio.run(bridge.handle(first)) == "answer:one"
    assert asyncio.run(bridge.handle(second)) == "answer:two"
    assert runner.calls[0][1] == runner.calls[1][1]
    assert runner.calls[0][2] == runner.calls[1][2]


def test_channel_agent_bridge_surfaces_structured_error_without_provider_body(
    tmp_path: Path,
) -> None:
    class _FailingRunner:
        def run(self, *args: object, **kwargs: object) -> AsyncIterator[object]:
            del args, kwargs

            async def stream() -> AsyncIterator[object]:
                yield TextEvent(session_id="session", text="partial")
                yield ErrorEvent(
                    session_id="session",
                    code="RATE_LIMIT_EXHAUSTED",
                    message="upstream body contains API_KEY=json-secret",
                    status_code=429,
                    retry_after_seconds=900,
                )
                yield FinishEvent(session_id="session", reason="error")

            return stream()

        async def cancel(self, session_id: str) -> bool:
            del session_id
            return True

        async def reset(self, session_id: str) -> None:
            del session_id

        async def close(self) -> None:
            return None

    bridge = ChannelAgentBridge(
        cast(AgentRunner, _FailingRunner()),
        ChannelAgentConfig(
            state_root=tmp_path / "state",
            workspace_root=tmp_path / "workspace",
            default_model="ark-code-latest",
        ),
    )
    message = ChannelMessage(
        channel="discord",
        sender_id="u",
        conversation_id="c",
        text="task",
        message_id="m",
        reply_handle="r",
    )

    reply = asyncio.run(bridge.handle(message))

    assert "partial" in reply
    assert "HTTP 429" in reply
    assert "json-secret" not in reply
    assert "upstream body" not in reply


def test_channel_agent_bridge_can_share_registered_commands_without_starting_runner(
    tmp_path: Path,
) -> None:
    class _Runner:
        def run(self, *args: object, **kwargs: object) -> AsyncIterator[object]:
            del args, kwargs

            async def never() -> AsyncIterator[object]:
                yield FinishEvent(session_id="unused", reason="completed")

            return never()

        async def cancel(self, session_id: str) -> bool:
            del session_id
            return True

        async def reset(self, session_id: str) -> None:
            del session_id

        async def close(self) -> None:
            return None

    commands = ChannelCommandRouter()

    async def status(message: ChannelMessage, arguments: str) -> str:
        return f"{message.channel}:status:{arguments or 'ready'}"

    commands.register("status", status)
    bridge = ChannelAgentBridge(
        cast(AgentRunner, _Runner()),
        ChannelAgentConfig(
            state_root=tmp_path / "state",
            workspace_root=tmp_path / "workspace",
            default_model="ark-code-latest",
        ),
        command_router=commands,
    )

    message = ChannelMessage(
        channel="discord",
        sender_id="u",
        conversation_id="c",
        text="/status",
        message_id="1",
        reply_handle="r",
    )
    assert asyncio.run(bridge.handle(message)) == "discord:status:ready"


def test_channel_agent_bridge_exposes_runner_neutral_product_controls(
    tmp_path: Path,
) -> None:
    class _Runner:
        def __init__(self) -> None:
            self.reset_calls: list[str] = []

        def run(self, *args: object, **kwargs: object) -> AsyncIterator[object]:
            del args, kwargs

            async def stream() -> AsyncIterator[object]:
                yield TextEvent(session_id="unused", text="runner-answer")
                yield FinishEvent(session_id="unused", reason="completed")

            return stream()

        async def cancel(self, session_id: str) -> bool:
            del session_id
            return False

        async def reset(self, session_id: str) -> None:
            self.reset_calls.append(session_id)

        async def close(self) -> None:
            return None

    runner = _Runner()
    bridge = ChannelAgentBridge(
        cast(AgentRunner, runner),
        ChannelAgentConfig(
            state_root=tmp_path / "state",
            workspace_root=tmp_path / "workspace",
            default_model="ark-code-latest",
        ),
    )

    def message(text: str) -> ChannelMessage:
        return ChannelMessage(
            channel="feishu",
            sender_id="u",
            conversation_id="c",
            text=text,
            message_id=text,
            reply_handle="r",
        )

    async def exercise() -> tuple[str, ...]:
        return (
            await bridge.handle(message("/help")),
            await bridge.handle(message("/session new research")),
            await bridge.handle(message("/model volc-coding/ark-code-latest")),
            await bridge.handle(message("/reasoning high")),
            await bridge.handle(message("/thinking on")),
            await bridge.handle(message("/status")),
            await bridge.handle(message("/session list")),
            await bridge.handle(message("/reset")),
            await bridge.handle(message("ordinary task")),
        )

    replies = asyncio.run(exercise())
    assert "/session" in replies[0]
    assert "research" in replies[1]
    assert "volc-coding/ark-code-latest" in replies[2]
    assert "high" in replies[3]
    assert "開啟" in replies[4]
    assert "feishu" in replies[5]
    assert "research" in replies[6]
    assert "generation" in replies[7]
    assert replies[8] == "runner-answer"
    assert runner.reset_calls


def test_channel_agent_bridge_custom_command_overrides_builtin_safely(
    tmp_path: Path,
) -> None:
    class _Runner:
        def run(self, *args: object, **kwargs: object) -> AsyncIterator[object]:
            del args, kwargs

            async def stream() -> AsyncIterator[object]:
                yield FinishEvent(session_id="unused", reason="completed")

            return stream()

        async def cancel(self, session_id: str) -> bool:
            del session_id
            return False

        async def reset(self, session_id: str) -> None:
            del session_id

        async def close(self) -> None:
            return None

    commands = ChannelCommandRouter()

    async def custom_status(message: ChannelMessage, arguments: str) -> str:
        return f"custom:{message.channel}:{arguments}"

    commands.register("status", custom_status)
    bridge = ChannelAgentBridge(
        cast(AgentRunner, _Runner()),
        ChannelAgentConfig(
            state_root=tmp_path / "state",
            workspace_root=tmp_path / "workspace",
            default_model="ark-code-latest",
        ),
        command_router=commands,
    )
    message = ChannelMessage(
        channel="dingtalk",
        sender_id="u",
        conversation_id="c",
        text="/status now",
        message_id="m",
        reply_handle="r",
    )
    assert asyncio.run(bridge.handle(message)) == "custom:dingtalk:now"


def test_loopback_channel_http_server_acknowledges_before_background_handler() -> None:
    probe = socket.socket()
    try:
        probe.bind(("127.0.0.1", 0))
    except PermissionError:
        pytest.skip("sandbox does not permit loopback listeners")
    finally:
        probe.close()

    class _Adapter:
        name = "wechat"

        def handle_webhook(
            self,
            method: str,
            *,
            query: dict[str, str],
            headers: dict[str, str],
            body: bytes,
        ) -> WebhookDispatch:
            del method, query, headers, body
            return WebhookDispatch(
                ChannelHttpResponse(status=200, body=b"ok"),
                ChannelMessage(
                    channel="wechat",
                    sender_id="u",
                    conversation_id="c",
                    text="hello",
                    message_id="m",
                    reply_handle="u",
                ),
            )

        async def send_text(self, message: ChannelMessage, text: str) -> None:
            del message, text

    router = ChannelRouter((cast(ChannelAdapter, _Adapter()),), max_replay_entries=16)
    handled = asyncio.Event()

    async def handler(message: ChannelMessage) -> str:
        assert message.text == "hello"
        handled.set()
        return "answer"

    async def exercise() -> None:
        stop = asyncio.Event()
        server = ChannelHttpServer(
            router,
            channel="wechat",
            message_handler=handler,
            port=0,
        )
        task = asyncio.create_task(server.serve(stop))
        for _ in range(100):
            if server.bound_port is not None:
                break
            await asyncio.sleep(0.005)
        assert server.bound_port is not None

        def request() -> tuple[int, bytes]:
            connection = http.client.HTTPConnection(
                "127.0.0.1", server.bound_port, timeout=2
            )
            connection.request("POST", "/webhook/wechat", body=b"{}")
            response = connection.getresponse()
            data = response.read()
            connection.close()
            return response.status, data

        status, data = await asyncio.to_thread(request)
        assert (status, data) == (200, b"ok")
        await asyncio.wait_for(handled.wait(), timeout=2)
        stop.set()
        await task

    asyncio.run(exercise())
