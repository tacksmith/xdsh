from __future__ import annotations

import copy
import math
from typing import cast

import pytest

from xdsh.core.jobs import (
    JobBoardProjection,
    JobCard,
    JobEventAudit,
    JobEventAuditEntry,
    JobEventIntegrity,
)
from xdsh.core.snapshots import (
    SnapshotError,
    job_event_audit_payload,
    job_projection_fields,
    snapshot_contract_probe_set,
    snapshot_contract_report,
    snapshot_payload,
    validate_contract_check_payload,
    validate_job_event_audit_payload,
)


def _projection() -> JobBoardProjection:
    return JobBoardProjection(
        cards=(
            JobCard(
                id="aaaa1111",
                kind="background",
                status="running",
                attempts=1,
                created_at=100.0,
                updated_at=110.0,
                scheduled_for=100.0,
                lease_remaining_seconds=80.0,
                cancel_requested=False,
                dependency_count=0,
                pending_interaction_count=2,
                partial_characters=12,
                result_characters=0,
                age_seconds=10.0,
            ),
        ),
        counts=(("running", 1),),
        total=1,
        truncated=False,
    )


def test_envelope_is_deterministic_and_versioned() -> None:
    first = snapshot_payload(
        "custom_snapshot",
        "owner-chat",
        {"counts": {"queued": 1}, "state_present": True},
    )
    second = snapshot_payload(
        "custom_snapshot",
        "owner-chat",
        {"state_present": True, "counts": {"queued": 1}},
    )
    assert first == second
    assert first["schema_version"] == 1
    assert first["kind"] == "custom_snapshot"
    assert first["scope"] == "owner-chat"


@pytest.mark.parametrize(
    "field",
    ["task", "result_text", "prompt", "session_id", "api_key", "lease_token"],
)
def test_content_free_envelope_rejects_sensitive_fields(field: str) -> None:
    with pytest.raises(SnapshotError, match="(content|credential) field"):
        snapshot_payload("health_report", "local", {field: "secret"})


def test_nested_sensitive_fields_are_rejected_and_explicit_content_can_be_bounded() -> None:
    with pytest.raises(SnapshotError, match="content field"):
        snapshot_payload(
            "jobs_board",
            "owner-chat",
            {"cards": [{"id": "aaaa1111", "task": "do not disclose"}]},
        )
    allowed = snapshot_payload(
        "interaction_audit",
        "owner-chat",
        {"text": "explicitly requested audit text"},
        content_free=False,
    )
    assert allowed["text"] == "explicitly requested audit text"


def test_envelope_rejects_nonfinite_and_oversized_values() -> None:
    with pytest.raises(SnapshotError, match="not finite"):
        snapshot_payload("custom_snapshot", "local", {"ratio": math.inf})
    with pytest.raises(SnapshotError, match="byte limit"):
        snapshot_payload("custom_snapshot", "local", {"note": "x" * 2_000}, max_bytes=1_024)


def test_compatibility_payload_can_validate_existing_headers_without_rewriting_them() -> None:
    payload = {
        "schema_version": 1,
        "checked_at": 100.0,
        "overall": "healthy",
        "components": [],
        "actions": [],
        "trends": [],
    }
    result = snapshot_payload(
        "health_report",
        "local",
        payload,
        include_header=False,
    )
    assert result == payload
    assert set(result) == {
        "schema_version",
        "checked_at",
        "overall",
        "components",
        "actions",
        "trends",
    }


def test_job_projection_serializer_is_content_free_and_reusable() -> None:
    fields = job_projection_fields(_projection())
    payload = snapshot_payload(
        "jobs_board",
        "owner-chat",
        {
            "state_present": True,
            "audit_integrity": {
                "status": "verified",
                "checked_events": 1,
                "first_bad_sequence": None,
            },
            **fields,
        },
    )
    cards = cast(list[dict[str, object]], payload["cards"])
    card = cards[0]
    assert card["id"] == "aaaa1111"
    assert card["pending_interaction_count"] == 2
    assert "task" not in str(payload)
    assert "result_text" not in str(payload)


def test_job_event_audit_contract_is_bounded_and_rejects_raw_arguments() -> None:
    audit = JobEventAudit(
        events=(
            JobEventAuditEntry(
                sequence=1,
                job_id="aaaa1111",
                action="bundle_verify:accepted",
                status="queued",
                actor="owner",
                created_at=100.0,
            ),
        ),
        total=1,
        integrity=JobEventIntegrity(status="verified", checked_events=1),
    )
    payload = job_event_audit_payload(
        audit,
        owner_user_id=7,
        chat_id=42,
        job_id="aaaa1111",
        generated_at=100.0,
    )
    assert payload["kind"] == "jobs_events"
    assert isinstance(payload["fingerprint"], str)
    assert validate_job_event_audit_payload(
        payload,
        owner_user_id=7,
        chat_id=42,
        job_id="aaaa1111",
    ) == payload

    tampered = dict(payload)
    tampered["events"] = [
        {
            **cast(list[dict[str, object]], payload["events"])[0],
            "action": "bundle_verify:accepted:sha256:secret",
        }
    ]
    with pytest.raises(SnapshotError, match="action|fingerprint"):
        validate_job_event_audit_payload(
            tampered,
            owner_user_id=7,
            chat_id=42,
            job_id="aaaa1111",
        )

    envelope_tampered = dict(payload)
    envelope_tampered["events"] = [
        {
            **cast(list[dict[str, object]], payload["events"])[0],
            "action": "other",
        }
    ]
    with pytest.raises(SnapshotError, match="fingerprint"):
        validate_job_event_audit_payload(
            envelope_tampered,
            owner_user_id=7,
            chat_id=42,
            job_id="aaaa1111",
        )


def _contract_check_payload() -> dict[str, object]:
    probes = snapshot_contract_probe_set()
    report = snapshot_contract_report({"cli": probes, "telegram": probes})
    return snapshot_payload(
        "jobs_contract_check",
        "owner-chat",
        {
            "state_present": False,
            "audit_integrity": {
                "status": "empty",
                "checked_events": 0,
                "first_bad_sequence": None,
            },
            "stale_policy": {
                "status": "normal",
                "running_jobs": 0,
                "pending_jobs": 0,
            },
            "checks": report["checks"],
            "registry": report["registry"],
        },
    )


def test_saved_contract_check_is_verified_without_state_access() -> None:
    payload = _contract_check_payload()
    result = validate_contract_check_payload(payload)
    assert result["valid"] is True
    assert result["status"] == "pass"
    assert result["adapter_count"] == 2
    assert result["checked_kinds"] == 13
    assert result["drift_kinds"] == []


def test_saved_contract_check_reports_adapter_drift_and_rejects_unknown_shape() -> None:
    payload = _contract_check_payload()
    drifted = copy.deepcopy(payload)
    checks = cast(dict[str, object], drifted["checks"])
    board_check = cast(dict[str, object], checks["jobs_board"])
    cli_fields = cast(list[str], board_check["cli_fields"])
    board_check["cli_fields"] = cli_fields[:-1]
    result = validate_contract_check_payload(drifted)
    assert result["valid"] is False
    assert result["status"] == "drift"
    assert "jobs_board" in cast(list[str], result["drift_kinds"])

    malformed = copy.deepcopy(payload)
    cast(dict[str, object], malformed["checks"])["unexpected"] = {}
    with pytest.raises(SnapshotError, match="unknown check kind"):
        validate_contract_check_payload(malformed)


def test_saved_contract_check_requires_one_adapter_set_across_all_kinds() -> None:
    payload = _contract_check_payload()
    drifted = copy.deepcopy(payload)
    checks = cast(dict[str, object], drifted["checks"])
    stats_check = cast(dict[str, object], checks["jobs_stats"])
    stats_check.pop("telegram_fields")
    issues = cast(dict[str, object], stats_check["issues"])
    issues.pop("telegram")
    result = validate_contract_check_payload(drifted)
    assert result["valid"] is False
    drift_kinds = cast(list[str], result["drift_kinds"])
    assert "jobs_stats" in drift_kinds
    assert "adapter_set" in drift_kinds


def test_saved_contract_check_strict_mode_rejects_legacy_integrity() -> None:
    payload = _contract_check_payload()
    cast(dict[str, object], payload["audit_integrity"])["status"] = "legacy_unverified"
    with pytest.raises(SnapshotError, match="legacy-unverified"):
        validate_contract_check_payload(payload, strict_integrity=True)
