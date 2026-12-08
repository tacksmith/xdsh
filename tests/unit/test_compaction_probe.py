from __future__ import annotations

from pathlib import Path

import pytest

from xdsh.core.events import (
    CompactionAction,
    CompactionEvent,
    ErrorEvent,
    FinishEvent,
    GuardAction,
    GuardEvent,
    GuardReason,
    RunnerEventT,
    UsageEvent,
)
from xdsh.ops.compaction_probe import (
    CompactionProbeConfig,
    analyze_compaction_events,
)


def _valid_events() -> list[RunnerEventT]:
    return [
        UsageEvent(session_id="s", input_tokens=8_400, output_tokens=100),
        CompactionEvent(
            session_id="s",
            action=CompactionAction.START,
            compaction_id="c1",
        ),
        CompactionEvent(
            session_id="s",
            action=CompactionAction.PRUNE,
            compaction_id="c1",
            shadowed_tokens=1_000,
        ),
        CompactionEvent(
            session_id="s",
            action=CompactionAction.SUMMARY,
            compaction_id="c1",
            shadowed_items=4,
            shadowed_tokens=7_000,
        ),
        CompactionEvent(
            session_id="s",
            action=CompactionAction.END,
            compaction_id="c1",
        ),
        UsageEvent(session_id="s", input_tokens=2_100, output_tokens=100),
        FinishEvent(session_id="s", reason="completed"),
    ]


def test_compaction_probe_accepts_complete_cycle_and_pressure_drop() -> None:
    result = analyze_compaction_events(_valid_events(), threshold_tokens=8_192)

    assert result.passed is True
    assert result.complete_cycles == 1
    assert result.compaction_cycles == 1
    assert result.pre_compaction_peak_tokens == 8_400
    assert result.post_compaction_min_tokens == 2_100
    assert result.post_compaction_below_trigger is True
    assert result.error_codes == ()


def test_compaction_probe_rejects_missing_end_and_error() -> None:
    events: list[RunnerEventT] = [
        *_valid_events()[:-3],
        ErrorEvent(session_id="s", code="DSH_TURN_ERROR", message="bounded"),
    ]

    result = analyze_compaction_events(events, threshold_tokens=8_192)

    assert result.passed is False
    assert result.complete_cycles == 0
    assert result.malformed_cycles == 1
    assert result.error_codes == ("DSH_TURN_ERROR",)


def test_compaction_probe_redacts_error_code_metadata() -> None:
    events: list[RunnerEventT] = [
        ErrorEvent(
            session_id="s",
            code="provider/path\nTOKEN=secret-value",
            message="private detail",
        )
    ]

    result = analyze_compaction_events(events, threshold_tokens=8_192)

    assert result.error_codes == ("provider_path_TOKEN_REDACTED",)


def test_compaction_probe_rejects_non_shrinking_context() -> None:
    events = _valid_events()
    events[-2] = UsageEvent(session_id="s", input_tokens=8_300, output_tokens=100)

    result = analyze_compaction_events(events, threshold_tokens=8_192)

    assert result.passed is False
    assert result.post_compaction_below_trigger is False


def test_compaction_probe_allows_one_recoverable_native_retry() -> None:
    failed = CompactionEvent(
        session_id="s",
        action=CompactionAction.END,
        compaction_id="c0",
        error=True,
    )
    events: list[RunnerEventT] = [
        CompactionEvent(
            session_id="s",
            action=CompactionAction.START,
            compaction_id="c0",
        ),
        CompactionEvent(
            session_id="s",
            action=CompactionAction.SUMMARY,
            compaction_id="c0",
            shadowed_tokens=100,
        ),
        failed,
        *_valid_events(),
    ]

    result = analyze_compaction_events(events, threshold_tokens=8_192)

    assert result.passed is True
    assert result.compaction_errors == 1
    assert result.recoverable_compaction_errors == 1
    assert result.unrecovered_compaction_errors == 0


def test_compaction_probe_rejects_invalid_action_order() -> None:
    events: list[RunnerEventT] = [
        CompactionEvent(session_id="s", action=CompactionAction.START),
        CompactionEvent(session_id="s", action=CompactionAction.SUMMARY),
        CompactionEvent(session_id="s", action=CompactionAction.PRUNE),
        CompactionEvent(session_id="s", action=CompactionAction.END),
        UsageEvent(session_id="s", input_tokens=1_000, output_tokens=10),
        FinishEvent(session_id="s", reason="completed"),
    ]

    result = analyze_compaction_events(events, threshold_tokens=8_192)

    assert result.passed is False
    assert result.malformed_cycles == 1


def test_compaction_probe_rejects_unrecovered_compaction_error() -> None:
    events: list[RunnerEventT] = [
        CompactionEvent(session_id="s", action=CompactionAction.START),
        CompactionEvent(
            session_id="s", action=CompactionAction.END, error=True
        ),
        UsageEvent(session_id="s", input_tokens=1_000, output_tokens=10),
        FinishEvent(session_id="s", reason="completed"),
    ]

    result = analyze_compaction_events(events, threshold_tokens=8_192)

    assert result.passed is False
    assert result.unrecovered_compaction_errors == 1


def test_compaction_probe_allows_bounded_noop_retry_after_pressure_drop() -> None:
    events: list[RunnerEventT] = [
        *_valid_events(),
        CompactionEvent(session_id="s", action=CompactionAction.START),
        CompactionEvent(
            session_id="s", action=CompactionAction.END, error=True
        ),
        FinishEvent(session_id="s", reason="completed"),
    ]

    result = analyze_compaction_events(events, threshold_tokens=8_192)

    assert result.passed is True
    assert result.recoverable_compaction_errors == 1


def test_compaction_probe_allows_one_retry_per_compaction_trigger() -> None:
    """Independent pressure triggers may each consume the configured retry.

    The native backend's ``compactionRetries=1`` is per pressure/overflow
    operation, not a process-wide allowance.  Two completed turns can
    therefore contain two failed-first-attempts while still being bounded.
    """

    events: list[RunnerEventT] = []
    # Two pressure triggers, each represented by a failed first attempt and a
    # successful retry. The surrounding four turns mirror the live alpha.2
    # observation: four compaction attempts, two successful lifecycles, and
    # two recoverable end(error) markers.
    attempts = ((True, False), (True, False))
    trigger_index = 0
    for index in range(4):
        events.append(
            UsageEvent(
                session_id="s",
                input_tokens=3_400 if index == 0 else 6_000,
                output_tokens=100,
            )
        )
        if index in (1, 3):
            for attempt_index, failed_first_attempt in enumerate(
                attempts[trigger_index]
            ):
                compaction_id = f"c{trigger_index}-{attempt_index}"
                events.append(
                    CompactionEvent(
                        session_id="s",
                        action=CompactionAction.START,
                        compaction_id=compaction_id,
                    )
                )
                if not failed_first_attempt:
                    events.append(
                        CompactionEvent(
                            session_id="s",
                            action=CompactionAction.SUMMARY,
                            compaction_id=compaction_id,
                        )
                    )
                events.append(
                    CompactionEvent(
                        session_id="s",
                        action=CompactionAction.END,
                        compaction_id=compaction_id,
                        error=failed_first_attempt,
                    )
                )
            trigger_index += 1
        events.append(FinishEvent(session_id="s", reason="completed"))

    result = analyze_compaction_events(events, threshold_tokens=8_192)

    assert result.passed is True
    assert result.compaction_errors == 2
    assert result.recoverable_compaction_errors == 2
    assert result.compaction_cycles == 4
    assert result.complete_cycles == 2
    assert result.max_recoverable_error_burst == 1


def test_compaction_probe_rejects_two_consecutive_retries() -> None:
    events: list[RunnerEventT] = [
        UsageEvent(session_id="s", input_tokens=8_400, output_tokens=100),
    ]
    for index, error in enumerate((True, True, False)):
        compaction_id = f"c{index}"
        events.append(
            CompactionEvent(
                session_id="s",
                action=CompactionAction.START,
                compaction_id=compaction_id,
            )
        )
        if not error:
            events.append(
                CompactionEvent(
                    session_id="s",
                    action=CompactionAction.SUMMARY,
                    compaction_id=compaction_id,
                )
            )
        events.append(
            CompactionEvent(
                session_id="s",
                action=CompactionAction.END,
                compaction_id=compaction_id,
                error=error,
            )
        )
    events.extend(
        (
            UsageEvent(session_id="s", input_tokens=2_000, output_tokens=100),
            FinishEvent(session_id="s", reason="completed"),
        )
    )

    result = analyze_compaction_events(events, threshold_tokens=8_192)

    assert result.passed is False
    assert result.recoverable_compaction_errors == 2
    assert result.max_recoverable_error_burst == 2


def test_compaction_probe_reports_bounded_guard_stop_reason() -> None:
    events: list[RunnerEventT] = [
        GuardEvent(
            session_id="s",
            action=GuardAction.STOP,
            reason=GuardReason.STALLED,
            observed=60,
            limit=60,
        ),
        FinishEvent(session_id="s", reason="guarded"),
    ]

    result = analyze_compaction_events(events, threshold_tokens=8_192)

    assert result.passed is False
    assert result.guard_reasons == ("stalled",)
    assert result.event_counts == {"finish": 1, "guard": 1}


def test_compaction_probe_config_rejects_reserved_or_unbounded_values(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="reserved"):
        CompactionProbeConfig(
            root=tmp_path / ".xclaude" / "probe",
            model="ark-code-latest",
            runtime_command=("node", "runtime.js"),
        )
    with pytest.raises(ValueError, match="below the context window"):
        CompactionProbeConfig(
            root=tmp_path / "probe",
            model="ark-code-latest",
            runtime_command=("node", "runtime.js"),
            context_window=8_192,
            model_max_tokens=8_192,
        )
