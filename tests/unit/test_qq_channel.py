from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path

import pytest

from xdsh.channels.base import ChannelConfigurationError, ChannelMessage
from xdsh.channels.config import build_qq_gateway_config, channel_environment_status
from xdsh.channels.qq import (
    QQGatewayAdapter,
    QQGatewayCallbacks,
    QQGatewayConfig,
    QQInboundEvent,
    QQSDKRuntime,
    _OfficialQQSDKFactory,
)


class _FakeQQAPI:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str, str | None, bool, int, int]] = []
        self.typing: list[tuple[str, str]] = []
        self.token_clears = 0

    def setup(self, http_client: object) -> None:
        del http_client

    async def ensure_token(self) -> str:
        return "access-token"

    async def get_gateway_url(self) -> str:
        return "wss://api.sgroup.qq.com/websocket"

    def ensure_token_sync(self) -> str:
        return "access-token"

    def get_gateway_url_sync(self) -> str:
        return "wss://api.sgroup.qq.com/websocket"

    def clear_token(self) -> None:
        self.token_clears += 1

    async def send_text(
        self,
        chat_type: str,
        chat_id: str,
        content: str,
        *,
        reply_to: str | None = None,
        markdown: bool = True,
        max_length: int = 4_000,
        retries: int = 3,
    ) -> Mapping[str, object]:
        self.sent.append(
            (chat_type, chat_id, content, reply_to, markdown, max_length, retries)
        )
        return {"id": f"reply-{len(self.sent)}"}

    async def send_typing(self, chat_id: str, msg_id: str) -> None:
        self.typing.append((chat_id, msg_id))


class _FakeQQParser:
    def parse(
        self,
        event_type: str,
        raw: Mapping[str, object],
    ) -> QQInboundEvent | None:
        value = raw.get("event")
        return value if isinstance(value, QQInboundEvent) else None


class _FakeQQWebSocket:
    def __init__(self) -> None:
        self.started: list[tuple[str, asyncio.AbstractEventLoop]] = []
        self.stopped = 0

    def start(self, gateway_url: str, main_loop: asyncio.AbstractEventLoop) -> None:
        self.started.append((gateway_url, main_loop))

    async def async_stop(self) -> None:
        self.stopped += 1


class _FakeQQFactory:
    def __init__(self) -> None:
        self.api = _FakeQQAPI()
        self.parser = _FakeQQParser()
        self.websocket = _FakeQQWebSocket()
        self.callbacks: QQGatewayCallbacks | None = None
        self.secrets: list[str] = []
        self.closed = 0

    def create(
        self,
        *,
        app_id: str,
        app_secret: str,
        callbacks: QQGatewayCallbacks,
    ) -> QQSDKRuntime:
        assert app_id == "123456"
        self.secrets.append(app_secret)
        self.callbacks = callbacks

        async def close_http() -> None:
            self.closed += 1

        return QQSDKRuntime(
            api=self.api,
            parser=self.parser,
            websocket=self.websocket,
            close_http=close_http,
        )


def _config(root: Path, **overrides: object) -> QQGatewayConfig:
    values: dict[str, object] = {
        "app_id": "123456",
        "app_secret_env": "QQ_SECRET",
        "state_root": root,
        "allowed_sender_ids": frozenset({"owner-openid"}),
        "allowed_group_ids": frozenset({"group-openid"}),
    }
    values.update(overrides)
    return QQGatewayConfig(**values)  # type: ignore[arg-type]


def test_qq_catalog_is_outbound_websocket_and_credentials_are_names_only(
    tmp_path: Path,
) -> None:
    statuses = channel_environment_status(
        {
            "XDSH_QQ_APP_ID": "123456",
            "XDSH_QQ_APP_SECRET": "never-print-this",
            "XDSH_QQ_ALLOWED_USERS": "owner-openid",
        }
    )
    qq = next(item for item in statuses if item["name"] == "qq")
    assert qq["ready"] is True
    assert qq["transport"] == "websocket"
    assert qq["requires_public_https"] is False
    assert "never-print-this" not in repr(qq)

    config = build_qq_gateway_config(
        {
            "XDSH_QQ_APP_ID": "123456",
            "XDSH_QQ_APP_SECRET": "never-print-this",
            "XDSH_QQ_ALLOWED_USERS": "owner-openid, second-openid",
            "XDSH_QQ_ALLOWED_GROUPS": "group-openid",
            "XDSH_QQ_MARKDOWN": "off",
        },
        state_root=tmp_path / "qq-state",
    )
    assert config.allowed_sender_ids == frozenset({"owner-openid", "second-openid"})
    assert config.allowed_group_ids == frozenset({"group-openid"})
    assert config.markdown is False
    assert "never-print-this" not in repr(config)


@pytest.mark.parametrize("markdown_enabled", [False, True])
def test_qq_configured_markdown_mode_reaches_send_api(
    tmp_path: Path,
    markdown_enabled: bool,
) -> None:
    environment = {
        "XDSH_QQ_APP_ID": "123456",
        "XDSH_QQ_APP_SECRET": "app-secret",
        "XDSH_QQ_ALLOWED_USERS": "owner-openid",
        "XDSH_QQ_MARKDOWN": "on" if markdown_enabled else "off",
    }
    config = build_qq_gateway_config(environment, state_root=tmp_path / "state")
    factory = _FakeQQFactory()
    adapter = QQGatewayAdapter(config, environment=environment, sdk_factory=factory)
    answer = "## 排版验证\n**加粗内容**\n\n- 第一项\n- 第二项"
    owner = QQInboundEvent(
        event_type="C2C_MESSAGE_CREATE",
        chat_scope="c2c",
        chat_id="owner-openid",
        user_id="owner-openid",
        content="check formatting",
        message_id="formatting-message",
    )

    async def handler(message: ChannelMessage) -> str:
        assert message.text == "check formatting"
        return answer

    async def exercise() -> None:
        await adapter.start(handler)
        try:
            assert factory.callbacks is not None
            await factory.callbacks.on_message_event("C2C_MESSAGE_CREATE", {"event": owner})
        finally:
            await adapter.close()

    asyncio.run(exercise())

    assert len(factory.api.sent) == 1
    sent = factory.api.sent[0]
    assert sent[:4] == ("c2c", "owner-openid", answer, "formatting-message")
    assert sent[4] is markdown_enabled


def test_qq_config_fails_closed_without_owner_or_with_endpoint_override(
    tmp_path: Path,
) -> None:
    base = {
        "XDSH_QQ_APP_ID": "123456",
        "XDSH_QQ_APP_SECRET": "secret",
    }
    with pytest.raises(ChannelConfigurationError, match="ALLOWED_USERS"):
        build_qq_gateway_config(base, state_root=tmp_path / "state")
    with pytest.raises(ChannelConfigurationError, match="XDSH_QQ_APP_SECRET"):
        build_qq_gateway_config(
            {
                "XDSH_QQ_APP_ID": "123456",
                "XDSH_QQ_ALLOWED_USERS": "owner-openid",
            },
            state_root=tmp_path / "state",
        )
    with pytest.raises(ChannelConfigurationError, match="official endpoints"):
        build_qq_gateway_config(
            {
                **base,
                "XDSH_QQ_ALLOWED_USERS": "owner-openid",
                "QQ_API_BASE": "https://example.invalid",
            },
            state_root=tmp_path / "state",
        )


def test_qq_gateway_normalizes_authorizes_deduplicates_and_chunks(tmp_path: Path) -> None:
    factory = _FakeQQFactory()
    adapter = QQGatewayAdapter(
        _config(tmp_path / "state"),
        environment={"QQ_SECRET": "app-secret"},
        sdk_factory=factory,
    )
    handled: list[ChannelMessage] = []

    async def handler(message: ChannelMessage) -> str:
        handled.append(message)
        return "x" * 4_001

    owner = QQInboundEvent(
        event_type="C2C_MESSAGE_CREATE",
        chat_scope="c2c",
        chat_id="owner-openid",
        user_id="owner-openid",
        content="hello",
        message_id="message-1",
    )
    stranger = QQInboundEvent(
        event_type="C2C_MESSAGE_CREATE",
        chat_scope="c2c",
        chat_id="stranger",
        user_id="stranger",
        content="ignore",
        message_id="message-2",
    )

    async def exercise() -> None:
        await adapter.start(handler)
        assert factory.callbacks is not None
        await factory.callbacks.on_message_event("C2C_MESSAGE_CREATE", {"event": owner})
        await factory.callbacks.on_message_event("C2C_MESSAGE_CREATE", {"event": owner})
        await factory.callbacks.on_message_event("C2C_MESSAGE_CREATE", {"event": stranger})
        await adapter.close()

    asyncio.run(exercise())

    assert len(handled) == 1
    assert handled[0].channel == "qq"
    assert handled[0].conversation_id == "c2c:owner-openid"
    assert handled[0].reply_handle == "c2c:owner-openid"
    assert factory.api.typing == [("owner-openid", "message-1")]
    assert [len(item[2]) for item in factory.api.sent] == [4_000, 1]
    assert factory.api.sent[0][3] == "message-1"
    assert factory.api.sent[1][3] is None
    assert all(item[4] is False for item in factory.api.sent)
    assert factory.websocket.stopped == 1
    assert factory.closed == 1


def test_qq_group_requires_both_sender_and_group_allowlists(tmp_path: Path) -> None:
    factory = _FakeQQFactory()
    adapter = QQGatewayAdapter(
        _config(tmp_path / "state"),
        environment={"QQ_SECRET": "app-secret"},
        sdk_factory=factory,
    )
    handled: list[str] = []

    async def handler(message: ChannelMessage) -> str:
        handled.append(message.text)
        return "done"

    def event(sender: str, group: str, message_id: str) -> QQInboundEvent:
        return QQInboundEvent(
            event_type="GROUP_AT_MESSAGE_CREATE",
            chat_scope="group",
            chat_id=group,
            user_id=sender,
            content="task",
            message_id=message_id,
        )

    async def exercise() -> None:
        await adapter.start(handler)
        assert factory.callbacks is not None
        await factory.callbacks.on_message_event(
            "GROUP_AT_MESSAGE_CREATE",
            {"event": event("owner-openid", "group-openid", "1")},
        )
        await factory.callbacks.on_message_event(
            "GROUP_AT_MESSAGE_CREATE",
            {"event": event("owner-openid", "other-group", "2")},
        )
        await factory.callbacks.on_message_event(
            "GROUP_AT_MESSAGE_CREATE",
            {"event": event("stranger", "group-openid", "3")},
        )
        await adapter.close()

    asyncio.run(exercise())
    assert handled == ["task"]
    assert factory.api.sent[0][0:2] == ("group", "group-openid")


def test_qq_gateway_persists_resume_state_without_tmp_or_secrets(tmp_path: Path) -> None:
    state_root = tmp_path / "qq-state"
    first_factory = _FakeQQFactory()
    first = QQGatewayAdapter(
        _config(state_root),
        environment={"QQ_SECRET": "app-secret"},
        sdk_factory=first_factory,
    )

    async def handler(message: ChannelMessage) -> str:
        return message.text

    async def first_run() -> None:
        await first.start(handler)
        assert first_factory.callbacks is not None
        first_factory.callbacks.set_session("session-id", 42)
        first_factory.callbacks.on_heartbeat_ack()
        await first.close()

    asyncio.run(first_run())
    state_files = tuple(state_root.glob("qq-gateway-*.json"))
    assert len(state_files) == 1
    assert state_files[0].stat().st_mode & 0o777 == 0o600
    state_text = state_files[0].read_text(encoding="utf-8")
    assert "app-secret" not in state_text

    second_factory = _FakeQQFactory()
    second = QQGatewayAdapter(
        _config(state_root),
        environment={"QQ_SECRET": "app-secret"},
        sdk_factory=second_factory,
    )

    async def second_run() -> tuple[str | None, int | None]:
        await second.start(handler)
        assert second_factory.callbacks is not None
        restored = second_factory.callbacks.get_session()
        await second.close()
        return restored

    assert asyncio.run(second_run()) == ("session-id", 42)


def test_qq_gateway_rejects_non_official_gateway_url(tmp_path: Path) -> None:
    factory = _FakeQQFactory()

    async def bad_gateway() -> str:
        return "wss://example.invalid/websocket"

    factory.api.get_gateway_url = bad_gateway  # type: ignore[method-assign]
    adapter = QQGatewayAdapter(
        _config(tmp_path / "state"),
        environment={"QQ_SECRET": "app-secret"},
        sdk_factory=factory,
    )

    async def handler(message: ChannelMessage) -> str:
        return message.text

    with pytest.raises(ChannelConfigurationError, match="official QQ gateway"):
        asyncio.run(adapter.start(handler))


def test_pinned_official_qq_sdk_contract_parses_c2c_and_group_events() -> None:
    pytest.importorskip("qqbot_agent_sdk")
    session: list[tuple[str | None, int | None]] = [(None, None)]

    async def on_message_event(
        event_type: str,
        raw: Mapping[str, object],
    ) -> None:
        del event_type, raw

    callbacks = QQGatewayCallbacks(
        on_message_event=on_message_event,
        on_connected=lambda: None,
        on_disconnected=lambda: None,
        on_fatal_error=lambda _code, _message: None,
        get_session=lambda: session[-1],
        set_session=lambda session_id, sequence: session.append((session_id, sequence)),
        set_heartbeat_interval=lambda _seconds: None,
        fail_pending=lambda _reason: None,
        on_heartbeat_ack=lambda: None,
    )
    runtime = _OfficialQQSDKFactory().create(
        app_id="123456",
        app_secret="synthetic-secret",
        callbacks=callbacks,
    )
    c2c = runtime.parser.parse(
        "C2C_MESSAGE_CREATE",
        {
            "id": "c2c-message",
            "content": "hello",
            "author": {"user_openid": "owner-openid"},
        },
    )
    group = runtime.parser.parse(
        "GROUP_AT_MESSAGE_CREATE",
        {
            "id": "group-message",
            "group_openid": "group-openid",
            "content": "@XDSH run task",
            "author": {"member_openid": "owner-openid"},
        },
    )
    assert c2c is not None
    assert (c2c.chat_scope, c2c.chat_id, c2c.user_id, c2c.content) == (
        "c2c",
        "owner-openid",
        "owner-openid",
        "hello",
    )
    assert group is not None
    assert (group.chat_scope, group.chat_id, group.user_id, group.content) == (
        "group",
        "group-openid",
        "owner-openid",
        "run task",
    )
    async def close_runtime() -> None:
        await runtime.close_http()

    asyncio.run(close_runtime())
