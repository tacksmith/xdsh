from __future__ import annotations

# ruff: noqa: RUF001
import asyncio
import json

import pytest

from xdsh.core.answer_shortening import ModelReply, shorten_answer


class Backend:
    def __init__(self, candidate: str, approved: bool = True) -> None:
        self.calls = 0
        self.candidate = candidate
        self.approved = approved

    async def complete(self, *, model: str, system: str, text: str) -> ModelReply:
        self.calls += 1
        return ModelReply(
            self.candidate if self.calls == 1 else json.dumps({
                "same_claims": self.approved, "all_conditions": self.approved,
                "no_new_facts": self.approved,
            }), 12, 8,
        )


@pytest.mark.asyncio
async def test_overlong_prose_gets_one_rewrite_and_one_verification() -> None:
    source = "工作流包含收集资料、整理资料和生成报告三个阶段。" * 4
    backend = Backend("工作流分为收集资料、整理资料、生成报告三个阶段。")
    result = await shorten_answer("50字内", source, model="test", backend=backend)
    assert len(result.text) <= 50
    assert result.status == "accepted" and backend.calls == 2
    assert result.input_tokens == 24 and result.output_tokens == 16


@pytest.mark.asyncio
@pytest.mark.parametrize("candidate,approved", [
    ("余额900；每天30且无其他支出时可用3天。", True),
    ("余额90，每天30，可用3天。", False),
    ("很长的答案" * 100, True),
])
async def test_bad_rewrite_never_replaces_original(candidate: str, approved: bool) -> None:
    source = "余额90，每天消耗30，预计可用3天。" * 4
    backend = Backend(candidate, approved)
    result = await shorten_answer("50字内", source, model="test", backend=backend)
    assert result.text == source and backend.calls <= 2


@pytest.mark.asyncio
async def test_no_requests_for_normal_answers_code_or_insufficient_budget() -> None:
    backend = Backend("unused")
    for request, answer, budget in (
        ("你好", "回答" * 100, 100000),
        ("50字内", "你好", 100000),
        ("50字内", '```python\nprint("hello")\n```' * 3, 100000),
        ("50字内", "回答" * 100, 1),
    ):
        result = await shorten_answer(request, answer, model="test", backend=backend,
                                      available_tokens=budget)
        assert result.text == answer
    assert backend.calls == 0


@pytest.mark.asyncio
async def test_failure_retains_answer_and_does_not_retry() -> None:
    class Broken(Backend):
        async def complete(self, **kwargs: str) -> ModelReply:
            self.calls += 1
            raise TimeoutError("synthetic")
    backend = Broken("")
    answer = "原答案" * 50
    result = await shorten_answer("50字内", answer, model="test", backend=backend)
    assert result.text == answer and result.status == "unavailable" and backend.calls == 1


@pytest.mark.asyncio
async def test_deadline_cancels_transport_and_accounts_unknown_usage() -> None:
    cancelled = False
    charges: list[tuple[int, int, int]] = []

    class Slow(Backend):
        async def complete(self, **kwargs: str) -> ModelReply:
            nonlocal cancelled
            self.calls += 1
            try:
                await asyncio.sleep(60)
            finally:
                cancelled = True
            return ModelReply("never", 0, 0)
    backend = Slow("")
    answer = "原答案" * 50
    result = await shorten_answer("50字内", answer, model="test", backend=backend,
                                  timeout_seconds=0.01,
                                  on_usage=lambda i, o, u: charges.append((i, o, u)))
    assert cancelled and backend.calls == 1 and result.text == answer
    assert charges == [(0, 0, 32768)] and result.unreported_token_reserve == 32768


@pytest.mark.asyncio
async def test_external_cancellation_is_not_swallowed() -> None:
    class Cancel(Backend):
        async def complete(self, **kwargs: str) -> ModelReply:
            raise asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        await shorten_answer("50字内", "答案" * 50, model="test", backend=Cancel(""))


@pytest.mark.asyncio
async def test_verifier_cannot_accept_duplicate_or_truthy_nonboolean_values() -> None:
    class Invalid(Backend):
        async def complete(self, **kwargs: str) -> ModelReply:
            self.calls += 1
            return ModelReply("简短结论。" if self.calls == 1 else
                              '{"same_claims":false,"same_claims":true,'
                              '"all_conditions":true,"no_new_facts":true}', 1, 1)
    original = "需要保留的结论。" * 20
    result = await shorten_answer("50字内", original, model="test", backend=Invalid(""))
    assert result.text == original and result.status == "unavailable"


@pytest.mark.asyncio
async def test_uncertainty_cannot_turn_into_categorical_negation_even_if_verifier_agrees() -> None:
    original = ("字段原始值2026-04-12，没有正式定义，无法确认是否是构建或发布时间。"
                "必须等获得正式字段文档后才能确认，当前没有足够证据。")
    backend = Backend("2026-04-12，无定义，非构建或发布时间。", True)
    result = await shorten_answer("40字内", original, model="test", backend=backend)
    assert result.text == original and backend.calls == 0
