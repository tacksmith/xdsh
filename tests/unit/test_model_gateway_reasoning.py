from __future__ import annotations

import json
import traceback
from typing import Any, cast

import pytest

from xdsh.core.providers import ProviderConnection
from xdsh.ops.model_gateway import LiteLlmMessagesBackend


@pytest.mark.asyncio
@pytest.mark.parametrize("display", [None, "summarized"])
@pytest.mark.parametrize("budget,effort", [(1024, "low"), (2048, "low"),
                                          (8192, "medium"), (16384, "high")])
async def test_custom_openai_reasoning_stays_on_chat_completions(
    monkeypatch: pytest.MonkeyPatch, budget: int, effort: str, display: str | None,
) -> None:
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    sdk = pytest.importorskip("litellm")
    monkeypatch.setattr(sdk, "use_chat_completions_url_for_anthropic_messages", True)
    httpx = pytest.importorskip("httpx")
    requests: list[tuple[str, dict[str, Any]]] = []

    def reply(request: Any) -> Any:
        requests.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, request=request, json={
            "id": "probe", "object": "chat.completion", "created": 1,
            "model": "deepseek-v4-flash-ga",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "OK"},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })

    async def send(self: Any, request: Any, **kwargs: Any) -> Any:
        return reply(request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr(httpx.Client, "send", lambda self, request, **kwargs: reply(request))
    backend = object.__new__(LiteLlmMessagesBackend)
    backend._sdk = sdk
    failures: list[str] = []
    original = sdk.anthropic.messages.acreate

    async def capture(**kwargs: Any) -> Any:
        try:
            return await original(**kwargs)
        except Exception:
            failures.append(traceback.format_exc())
            raise

    monkeypatch.setattr(sdk.anthropic.messages, "acreate", capture)
    route = ProviderConnection("deepseek-v4-flash-ga", "test", "openai",
                               "https://example.com/v1", "TEST_KEY")
    try:
        response, client, _ = await backend._create(route, {
            "max_tokens": 128, "messages": [{"role": "user", "content": "Reply OK"}],
            "thinking": {"type": "enabled", "budget_tokens": budget,
                         **({"display": display} if display else {})},
        }, "synthetic-test-key")
    except Exception:
        pytest.fail(str(requests) + "\n" + "\n".join(failures))
    await cast(Any, client).aclose()
    assert response is not None
    assert len(requests) == 1
    path, body = requests[0]
    assert path == "/v1/chat/completions"
    assert body["model"] == "deepseek-v4-flash-ga"
    assert body["reasoning_effort"] == effort
    assert "thinking" not in body


@pytest.mark.asyncio
async def test_anthropic_route_retries_without_unsupported_disabled_thinking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sdk = pytest.importorskip("litellm")
    calls: list[dict[str, Any]] = []

    async def fake(**kwargs: Any) -> Any:
        calls.append(dict(kwargs))
        if len(calls) == 1:
            raise Exception(
                '{"error":{"message":"Thinking cannot be disabled for this model"}}'
            )
        return {"id": "probe"}

    monkeypatch.setattr(sdk.anthropic.messages, "acreate", fake)
    backend = object.__new__(LiteLlmMessagesBackend)
    backend._sdk = sdk
    backend.stream_idle_seconds = 120.0
    route = ProviderConnection(
        "subq-savant-1.4-free",
        "test",
        "anthropic",
        "https://example.com",
        "TEST_KEY",
    )

    response, client, _ = await backend._create(
        route,
        {
            "max_tokens": 64,
            "messages": [{"role": "user", "content": "Reply OK"}],
            "thinking": {"type": "disabled"},
        },
        "synthetic-test-key",
    )
    await cast(Any, client).aclose()

    assert response == {"id": "probe"}
    assert len(calls) == 2
    assert calls[0]["thinking"] == {"type": "disabled"}
    assert "thinking" not in calls[1]


@pytest.mark.asyncio
async def test_anthropic_route_keeps_accepted_disabled_thinking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sdk = pytest.importorskip("litellm")
    captured: dict[str, Any] = {}

    async def fake(**kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"id": "probe"}

    monkeypatch.setattr(sdk.anthropic.messages, "acreate", fake)
    backend = object.__new__(LiteLlmMessagesBackend)
    backend._sdk = sdk
    backend.stream_idle_seconds = 120.0
    route = ProviderConnection(
        "paid-model",
        "test",
        "anthropic",
        "https://example.com",
        "TEST_KEY",
    )

    response, client, _ = await backend._create(
        route,
        {
            "max_tokens": 64,
            "messages": [{"role": "user", "content": "Reply OK"}],
            "thinking": {"type": "disabled"},
        },
        "synthetic-test-key",
    )
    await cast(Any, client).aclose()

    assert response == {"id": "probe"}
    assert captured["thinking"] == {"type": "disabled"}


def _tool_history() -> list[dict[str, Any]]:
    return [
        {"role": "user", "content": "Do the task."},
        {
            "role": "assistant",
            "content": [{
                "type": "tool_use",
                "id": "call_1",
                "name": "skill",
                "input": {"name": "xdsh-deep-research"},
            }],
        },
        {
            "role": "user",
            "content": [{
                "type": "tool_result",
                "tool_use_id": "call_1",
                "content": [{"type": "text", "text": "skill loaded"}],
            }],
        },
    ]


@pytest.mark.asyncio
async def test_anthropic_route_flattens_rejected_tool_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sdk = pytest.importorskip("litellm")
    calls: list[dict[str, Any]] = []

    async def fake(**kwargs: Any) -> Any:
        calls.append(dict(kwargs))
        if len(calls) == 1:
            raise Exception(
                "Validation failed: input/2/output: must be string; "
                "input/2/output: must be array"
            )
        return {"id": "probe"}

    monkeypatch.setattr(sdk.anthropic.messages, "acreate", fake)
    backend = object.__new__(LiteLlmMessagesBackend)
    backend._sdk = sdk
    backend.stream_idle_seconds = 120.0
    route = ProviderConnection(
        "subq-savant-1.4-free",
        "test",
        "anthropic",
        "https://example.com",
        "TEST_KEY",
    )

    response, client, _ = await backend._create(
        route,
        {"max_tokens": 128, "messages": _tool_history()},
        "synthetic-test-key",
    )
    await cast(Any, client).aclose()

    assert response == {"id": "probe"}
    assert len(calls) == 2
    messages = calls[1]["messages"]
    assert messages[2]["content"][0]["content"] == ""
    assert messages[3]["role"] == "user"
    assert "Tool output for call_1" in messages[3]["content"][0]["text"]


@pytest.mark.asyncio
async def test_anthropic_route_keeps_accepted_tool_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sdk = pytest.importorskip("litellm")
    captured: dict[str, Any] = {}

    async def fake(**kwargs: Any) -> Any:
        captured.update(kwargs)
        return {"id": "probe"}

    monkeypatch.setattr(sdk.anthropic.messages, "acreate", fake)
    backend = object.__new__(LiteLlmMessagesBackend)
    backend._sdk = sdk
    backend.stream_idle_seconds = 120.0
    route = ProviderConnection(
        "paid-model",
        "test",
        "anthropic",
        "https://example.com",
        "TEST_KEY",
    )

    response, client, _ = await backend._create(
        route,
        {"max_tokens": 128, "messages": _tool_history()},
        "synthetic-test-key",
    )
    await cast(Any, client).aclose()

    assert response == {"id": "probe"}
    messages = captured["messages"]
    assert messages[2]["content"][0]["content"] == [
        {"type": "text", "text": "skill loaded"}
    ]


@pytest.mark.asyncio
async def test_anthropic_route_combines_tool_and_thinking_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sdk = pytest.importorskip("litellm")
    calls: list[dict[str, Any]] = []
    errors = [
        "Validation failed: input/6/output: must be string; "
        "input/6/output: must be array",
        "Upstream request failed: [unsupported_value] "
        "Thinking cannot be disabled for this model.",
    ]

    async def fake(**kwargs: Any) -> Any:
        calls.append(dict(kwargs))
        if len(calls) <= len(errors):
            raise Exception(errors[len(calls) - 1])
        return {"id": "probe"}

    monkeypatch.setattr(sdk.anthropic.messages, "acreate", fake)
    backend = object.__new__(LiteLlmMessagesBackend)
    backend._sdk = sdk
    backend.stream_idle_seconds = 120.0
    route = ProviderConnection(
        "subq-savant-1.4-free",
        "test",
        "anthropic",
        "https://example.com",
        "TEST_KEY",
    )

    response, client, _ = await backend._create(
        route,
        {
            "max_tokens": 128,
            "messages": _tool_history(),
            "thinking": {"type": "disabled"},
        },
        "synthetic-test-key",
    )
    await cast(Any, client).aclose()

    assert response == {"id": "probe"}
    assert len(calls) == 3
    final = calls[2]
    assert "thinking" not in final
    assert final["messages"][2]["content"][0]["content"] == ""
    assert final["messages"][3]["role"] == "user"
