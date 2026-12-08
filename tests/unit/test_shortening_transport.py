from __future__ import annotations

import json

import httpx
import pytest

from xdsh.ops.answer_shortening import LoopbackShorteningBackend


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 429, 302])
async def test_transport_is_bounded_no_tools_no_redirect_or_retry(
    monkeypatch: pytest.MonkeyPatch, status: int,
) -> None:
    requests: list[httpx.Request] = []
    real = httpx.AsyncClient

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status, headers={"location": "https://example.com"}, json={
            "stop_reason": "end_turn", "content": [
                {"type": "thinking", "thinking": "private synthetic reasoning"},
                {"type": "text", "text": "brief"}],
            "usage": {"input_tokens": 10, "output_tokens": 2},
        })

    def client(**kwargs: object) -> httpx.AsyncClient:
        assert kwargs == {"trust_env": False, "follow_redirects": False, "timeout": 10}
        return real(transport=httpx.MockTransport(handle), follow_redirects=False)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    monkeypatch.setenv("TEST_SHORTENING_KEY", "synthetic")
    backend = LoopbackShorteningBackend("http://127.0.0.1:4001",
                                       api_key_env="TEST_SHORTENING_KEY")
    if status == 200:
        reply = await backend.complete(model="selected-model", system="rules", text="input")
        assert reply.text == "brief" and reply.input_tokens == 10
    else:
        with pytest.raises(httpx.HTTPStatusError):
            await backend.complete(model="selected-model", system="rules", text="input")
    assert len(requests) == 1
    payload = json.loads(requests[0].content)
    assert payload["model"] == "selected-model" and payload["max_tokens"] == 1536
    assert "tools" not in payload
    assert payload["thinking"] == {"type": "enabled", "budget_tokens": 1024}
    assert len(payload["messages"]) == 1


def test_non_loopback_or_credential_bearing_gateway_is_rejected() -> None:
    for url in ("https://example.com", "http://user:pass@localhost", "http://localhost?key=x"):
        with pytest.raises(ValueError):
            LoopbackShorteningBackend(url)
