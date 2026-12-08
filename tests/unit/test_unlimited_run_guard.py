from collections.abc import Callable, Mapping

import pytest

from xdsh.core.events import GuardAction, GuardReason, SubagentAction, SubagentEvent, UsageEvent
from xdsh.core.run_guard import RunGuardPolicy, _RunGuardState
from xdsh.ops.cli import _guard_policy_from_env
from xdsh.telegram.config import _run_guard_policy


@pytest.mark.parametrize("parse", [_guard_policy_from_env, _run_guard_policy])
def test_unlimited_resource_policy_preserves_activity_and_stall_detection(
    parse: Callable[[Mapping[str, str]], RunGuardPolicy],
) -> None:
    env = {f"XDSH_GUARD_MAX_{name}": "unlimited" for name in (
        "MODEL_STEPS", "TOOL_CALLS", "TOTAL_TOKENS", "PARALLEL_SUBAGENTS",
    )}
    policy = parse(env)
    assert policy.max_total_tokens is None
    assert policy.max_transient_retries == 2
    assert parse({"XDSH_GUARD_MAX_TRANSIENT_RETRIES": "3"}).max_transient_retries == 3
    state = _RunGuardState(policy=policy, session_id="long", started_at=0, last_event_at=0)
    state.model_steps = 10000
    state.tool_calls = 10000
    assert not state.observe(UsageEvent(session_id="long", input_tokens=2100000,
                                        output_tokens=1), now=1000000)
    assert not state.inspect_time(now=1000001)
    stops = state.inspect_time(now=1000600)
    assert stops[0].reason is GuardReason.STALLED


def test_unlimited_subagents_do_not_stop_but_explicit_limits_do() -> None:
    for limit in (None, 3):
        state = _RunGuardState(policy=RunGuardPolicy(max_parallel_subagents=limit),
                              session_id="parent", started_at=0, last_event_at=0)
        for index in range(4):
            result = state.observe(SubagentEvent(session_id="parent",
                action=SubagentAction.STARTED, child_session_id=f"child-{index}"), now=1)
        assert state.stopped is (limit == 3)
        if limit is None:
            assert not result


def test_explicit_resource_budget_still_stops() -> None:
    state = _RunGuardState(policy=RunGuardPolicy(max_total_tokens=10),
                          session_id="bounded", started_at=0, last_event_at=0)
    result = state.observe(UsageEvent(session_id="bounded", input_tokens=11,
                                      output_tokens=0), now=1)
    assert result[0].action is GuardAction.STOP
    assert result[0].reason is GuardReason.TOKEN_BUDGET
