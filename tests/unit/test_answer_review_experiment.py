"""Safety/measurement tests for an opt-in experiment, not a production reviewer."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from pathlib import Path

import httpx
import pytest

SCRIPT = Path(__file__).parents[2] / "deploy/docker/answer_review_experiment.py"
spec = importlib.util.spec_from_file_location("answer_review_experiment", SCRIPT)
assert spec is not None and spec.loader is not None
experiment = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = experiment
spec.loader.exec_module(experiment)


def case(*, limit: int = 100) -> object:
    return experiment.Case("example", "question", "original", "evidence", limit)


def test_payload_has_one_bounded_review_no_tools_or_expected_answer() -> None:
    payload = experiment.make_payload(case(), model="fixture")
    assert payload["max_tokens"] == 1024
    assert payload["stream"] is False
    assert "tools" not in payload and "thinking" not in payload
    assert len(payload["messages"]) == 1
    packet = json.loads(payload["messages"][0]["content"])
    assert packet["original_answer"] == "original"
    assert "rubric" not in packet and "expected" not in packet


def test_input_overflow_rejected_not_silently_trimmed() -> None:
    large = experiment.Case("example", "question", "answer", "e" * 16_001, 100)
    with pytest.raises(ValueError, match="budget"):
        experiment.make_payload(large, model="fixture")


@pytest.mark.parametrize("base", [
    "https://example.com", "http://localhost", "http://127.0.0.1.evil",
    "http://user:secret@127.0.0.1:8888", "http://127.0.0.1:8888/?secret=x",
])
def test_only_ephemeral_numeric_loopback_gateway_allowed(base: str) -> None:
    with pytest.raises(ValueError):
        experiment.messages_url(base)


async def test_real_request_seam_records_usage_one_call_no_retry() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={
            "content": [{"type": "text", "text": "short answer"}],
            "stop_reason": "end_turn", "usage": {"input_tokens": 12, "output_tokens": 4},
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await experiment.review_once(
            client, "http://127.0.0.1:9876", "fixture-key", "fixture", case(),
        )
    assert len(requests) == 1
    assert result["candidate"] == "short answer"
    assert result["original"] == "original"
    assert result["usage"] == {"input_tokens": 12, "output_tokens": 4}
    assert result["within_limit"] is True
    assert "fixture-key" not in json.dumps(result)


async def test_timeout_never_retries_and_original_survives() -> None:
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.2)
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await experiment.review_once(
            client, "http://127.0.0.1:9876", "fixture-key", "fixture", case(), timeout=0.01,
        )
    assert calls == 1
    assert result["error"] == "timeout"
    assert result["candidate"] is None and result["original"] == "original"
    assert result["usage"] is None  # A timeout may still cost tokens; never report zero.


@pytest.mark.parametrize("response", [
    httpx.Response(302, headers={"location": "https://example.com"}),
    httpx.Response(429, text="upstream secret must not appear"),
    httpx.Response(200, content=b"x" * 65_537),
    httpx.Response(200, text="not JSON"),
    httpx.Response(200, json={"content": [{"type": "tool_use", "name": "bash"}]}),
    httpx.Response(200, json={"content": [{"type": "text", "text": "partial"}],
                            "stop_reason": "max_tokens"}),
])
async def test_invalid_or_truncated_response_is_not_a_replacement(response: httpx.Response) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return response

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await experiment.review_once(
            client, "http://127.0.0.1:9876", "fixture-key", "fixture", case(),
        )
    assert calls == 1
    assert result["candidate"] is None and result["original"] == "original"
    assert "upstream secret" not in json.dumps(result)


async def test_overlong_candidate_is_recorded_not_clipped_or_auto_accepted() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "content": [{"type": "text", "text": "a" * 101}], "stop_reason": "end_turn",
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await experiment.review_once(
            client, "http://127.0.0.1:9876", "fixture-key", "fixture", case(),
        )
    assert len(result["candidate"]) == 101 and result["within_limit"] is False
    assert result["requires_human_evidence_review"] is True


async def test_thinking_block_is_discarded_but_all_reported_tokens_count() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "content": [{"type": "thinking", "thinking": "private reasoning never logged"},
                        {"type": "text", "text": "visible answer"}],
            "stop_reason": "end_turn", "usage": {"input_tokens": 100, "output_tokens": 999},
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await experiment.review_once(
            client, "http://127.0.0.1:9876", "fixture-key", "fixture", case(),
        )
    assert result["candidate"] == "visible answer"
    assert result["usage"]["output_tokens"] == 999
    assert "private reasoning" not in json.dumps(result)


async def test_reported_tokens_over_requested_cap_are_explicit_not_hidden() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "content": [{"type": "text", "text": "short"}], "stop_reason": "end_turn",
            "usage": {"input_tokens": 100, "output_tokens": 2061},
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await experiment.review_once(
            client, "http://127.0.0.1:9876", "fixture-key", "fixture", case(),
        )
    assert result["within_requested_output_tokens"] is False
    assert result["usage"]["output_tokens"] == 2061
    assert result["requires_human_evidence_review"] is True
