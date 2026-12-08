from __future__ import annotations

import io
import json
import sqlite3
import time
from pathlib import Path

import pytest

from xdsh.core.jobs import DurableJobBoard, JobRequest
from xdsh.ops.jobs import main


def _seed(root: Path) -> tuple[DurableJobBoard, str, str]:
    board = DurableJobBoard(
        root,
        id_factory=iter(("aaaa1111", "bbbb2222", "cccc3333")).__next__,
        clock=lambda: 100.0,
    )
    job = board.submit(
        JobRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="ops-test",
            task="private task body must not appear",
            model="ark-code-latest",
        )
    )
    request = board.request_interaction(
        7,
        42,
        job.id,
        kind="clarify",
        text="please keep the report concise",
    )
    return board, job.id, request.id


def _args(root: Path, *command: str) -> list[str]:
    return [
        "--state-root",
        str(root),
        "--owner-user-id",
        "7",
        "--chat-id",
        "42",
        *command,
    ]


def test_board_is_bounded_owner_scoped_and_content_free(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    before = board.path.stat().st_mtime_ns

    assert main(_args(tmp_path / "state", "board")) == 0
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    payload = json.loads(output)

    assert payload["kind"] == "jobs_board"
    assert payload["scope"] == "owner-chat"
    assert payload["total"] == 1
    assert payload["audit_integrity"]["status"] == "verified"
    assert payload["job_event_integrity"]["status"] == "verified"
    assert payload["job_event_integrity"]["status"] == "verified"
    assert payload["cards"][0]["id"] == job_id
    assert payload["cards"][0]["pending_interaction_count"] == 1
    assert "private task body" not in output
    assert "ark-code-latest" not in output
    assert board.path.stat().st_mtime_ns == before


def test_stats_and_audit_share_integrity_and_never_cross_owner(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, request_id = _seed(tmp_path / "state")

    assert main(_args(tmp_path / "state", "stats")) == 0
    stats = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert stats["kind"] == "jobs_stats"
    assert stats["pending_interactions"] == 1
    assert stats["audit_integrity"]["status"] == "verified"
    assert stats["job_event_integrity"]["status"] == "verified"

    assert main(_args(tmp_path / "state", "audit", job_id)) == 0
    audit = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert audit["integrity"]["status"] == "verified"
    assert audit["requests"][0]["id"] == request_id
    assert audit["requests"][0]["text"] == "please keep the report concise"
    assert "private task body" not in json.dumps(audit)
    assert "source_session_id" not in json.dumps(audit)

    wrong_args = [
        "--state-root",
        str(tmp_path / "state"),
        "--owner-user-id",
        "8",
        "--chat-id",
        "84",
        "audit",
    ]
    assert main(wrong_args) == 0
    wrong = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert wrong["requests"] == []

    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_interaction_events SET actor = 'forged' WHERE sequence = 1"
        )
    assert main(_args(tmp_path / "state", "board")) == 2
    tampered_board = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert tampered_board["audit_integrity"]["status"] == "tampered"
    assert main(_args(tmp_path / "state", "audit")) == 2
    tampered = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert tampered["integrity"]["status"] == "tampered"


def test_events_exports_redacted_job_history_and_fails_on_event_tamper(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    expected = "sha256:" + "1" * 64
    board.record_verification(
        7,
        42,
        job_id,
        expected_fingerprint=expected,
        actual_fingerprint=expected,
        outcome="accepted",
    )

    assert main(_args(tmp_path / "state", "events", job_id)) == 0
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["job_id"] == job_id
    assert payload["integrity"]["status"] == "verified"
    assert payload["events"][-1]["action"] == "bundle_verify:accepted"
    assert payload["events"][-1]["actor"] == "owner"
    assert "1" * 64 not in json.dumps(payload)
    assert "private task body" not in json.dumps(payload)

    assert main(_args(tmp_path / "state", "events", "--format", "text")) == 0
    text = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "jobs events scope=owner:7/chat:42 job=all" in text
    assert "bundle_verify:accepted" in text
    assert "1" * 64 not in text

    with sqlite3.connect(board.path) as connection:
        connection.execute("UPDATE job_events SET action = 'forged' WHERE sequence = 1")
    assert main(_args(tmp_path / "state", "events", job_id)) == 2
    tampered = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert tampered["integrity"]["status"] == "tampered"
    assert tampered["events"][0]["action"] == "other"


def test_board_missing_state_is_read_only_and_empty(
    tmp_path: Path,
    capsys: object,
) -> None:
    root = tmp_path / "missing"
    assert main(_args(root, "board")) == 0
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["cards"] == []
    assert payload["total"] == 0
    assert not (root / "jobs" / "board.sqlite3").exists()


def test_text_views_are_deterministic_and_require_state_is_explicit(
    tmp_path: Path,
    capsys: object,
) -> None:
    _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "board", "--format", "text")) == 0
    board_text = capsys.readouterr().out  # type: ignore[attr-defined]
    assert board_text.startswith(
        "jobs board scope=owner:7/chat:42 total=1 shown=1 truncated=false audit=verified"
    )
    assert "pending=1" in board_text
    assert "private task body" not in board_text

    missing = tmp_path / "missing-text"
    assert main(
        [
            "--state-root",
            str(missing),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "--require-state",
            "board",
            "--format",
            "text",
        ]
    ) == 3
    assert "state_present" not in capsys.readouterr().out  # type: ignore[attr-defined]


def test_strict_integrity_makes_legacy_hash_rows_nonzero(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, _job_id, _request_id = _seed(tmp_path / "state")
    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_interaction_events SET event_hash = '' WHERE sequence = 1"
        )

    assert main(_args(tmp_path / "state", "stats")) == 0
    legacy = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert legacy["audit_integrity"]["status"] == "legacy_unverified"
    assert main(
        [
            "--state-root",
            str(tmp_path / "state"),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "--strict-integrity",
            "stats",
        ]
    ) == 2
    strict = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert strict["audit_integrity"]["status"] == "legacy_unverified"


def test_job_event_integrity_is_exposed_and_controls_exit_code(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_events SET action = 'forged' WHERE sequence = 1"
        )

    assert main(_args(tmp_path / "state", "inspect", job_id)) == 2
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["job_event_integrity"]["status"] == "tampered"

    assert main(_args(tmp_path / "state", "self-check")) == 2
    self_check = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert self_check["job_event_integrity"]["status"] == "tampered"


def test_follow_emits_bounded_json_lines_without_mutating_state(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, _job_id, _request_id = _seed(tmp_path / "state")
    before = board.path.stat().st_mtime_ns

    assert main(
        _args(
            tmp_path / "state",
            "follow",
            "--samples",
            "2",
            "--interval",
            "0.05",
            "--emit-unchanged",
        )
    ) == 0
    lines = capsys.readouterr().out.splitlines()  # type: ignore[attr-defined]
    assert len(lines) == 2
    first = json.loads(lines[0])
    second = json.loads(lines[1])
    assert first["kind"] == "jobs_snapshot"
    assert first["changed"] is True
    assert second["changed"] is False
    assert first["audit_integrity"]["status"] == "verified"
    assert "private task body" not in "\n".join(lines)
    assert len("\n".join(lines).encode("utf-8")) < 32_000
    assert board.path.stat().st_mtime_ns == before


def test_follow_surfaces_tamper_and_missing_state_exit_codes(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, _job_id, _request_id = _seed(tmp_path / "state")
    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_interaction_events SET actor = 'forged' WHERE sequence = 1"
        )
    assert main(_args(tmp_path / "state", "follow", "--samples", "1")) == 2
    tampered = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert tampered["audit_integrity"]["status"] == "tampered"

    missing = tmp_path / "missing-follow"
    assert main(
        [
            "--state-root",
            str(missing),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "--require-state",
            "follow",
            "--samples",
            "1",
        ]
    ) == 3
    missing_line = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert missing_line["state_present"] is False
    assert missing_line["cards"] == []


def test_self_check_compares_cli_and_telegram_contracts_without_content_or_writes(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, _job_id, _request_id = _seed(tmp_path / "state")
    before = board.path.stat().st_mtime_ns

    assert main(_args(tmp_path / "state", "self-check")) == 0
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["kind"] == "jobs_contract_check"
    assert payload["audit_integrity"]["status"] == "verified"
    assert payload["checks"]["board"]["status"] == "pass"
    assert payload["checks"]["stats"]["status"] == "pass"
    assert payload["checks"]["board"]["mismatch"] == []
    assert payload["checks"]["stats"]["mismatch"] == []
    registered = set(payload["registry"]["kinds"])
    assert registered == {
        "jobs_board",
        "jobs_stats",
        "jobs_snapshot",
        "jobs_contract_check",
        "jobs_contract_validate",
        "jobs_inspect",
        "jobs_diff",
        "jobs_validate",
        "jobs_bundle",
        "jobs_verify",
        "jobs_events",
        "jobs_events_validate",
        "health_report",
    }
    assert all(
        payload["checks"][kind]["status"] == "pass"
        for kind in registered
    )
    assert payload["registry"]["invariants"]["fingerprint"]["algorithm"] == "sha256"
    assert payload["registry"]["invariants"]["bundle"]["nested_kind"] == "jobs_inspect"
    assert "private task body" not in json.dumps(payload)
    assert board.path.stat().st_mtime_ns == before

    assert main(_args(tmp_path / "state", "self-check", "--format", "text")) == 0
    text = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "jobs self-check" in text
    assert "board=pass" in text and "stats=pass" in text
    assert "snapshots=pass" in text


def test_validate_contract_is_state_free_and_detects_recorded_drift(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, _job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "self-check")) == 0
    source = tmp_path / "contract.json"
    source.write_text(capsys.readouterr().out, encoding="utf-8")  # type: ignore[attr-defined]
    missing_root = tmp_path / "missing-state"
    assert main(
        [
            "--state-root",
            str(missing_root),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate-contract",
            "--snapshot",
            str(source),
        ]
    ) == 0
    result = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert result["kind"] == "jobs_contract_validate"
    assert result["valid"] is True
    assert result["adapter_count"] == 2
    assert not (missing_root / "jobs" / "board.sqlite3").exists()
    before = board.path.stat().st_mtime_ns

    tampered = json.loads(source.read_text(encoding="utf-8"))
    tampered["checks"]["jobs_board"]["cli_fields"] = tampered["checks"]["jobs_board"][
        "cli_fields"
    ][:-1]
    tampered_path = tmp_path / "contract-tampered.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    assert main(
        [
            "--state-root",
            str(missing_root),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "contract-validate",
            "--snapshot",
            str(tampered_path),
            "--format",
            "text",
        ]
    ) == 2
    assert "valid=false" in capsys.readouterr().out  # type: ignore[attr-defined]
    assert board.path.stat().st_mtime_ns == before


def test_self_check_preserves_integrity_exit_semantics(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, _job_id, _request_id = _seed(tmp_path / "state")
    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_interaction_events SET actor = 'forged' WHERE sequence = 1"
        )
    assert main(_args(tmp_path / "state", "self-check")) == 2
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["audit_integrity"]["status"] == "tampered"


def test_self_check_reports_stale_policy_without_taking_action(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, _job_id, _request_id = _seed(tmp_path / "state")
    old = time.time() - 4_000.0
    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_interactions SET created_at = ?, updated_at = ?",
            (old, old),
        )
    before = board.path.stat().st_mtime_ns

    assert main(_args(tmp_path / "state", "self-check")) == 0
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    policy = payload["stale_policy"]
    assert policy["pending_interaction_stale"] is True
    assert policy["status"] == "attention"
    assert policy["pending_interaction_warning_seconds"] == 3_600.0
    assert board.path.stat().st_mtime_ns == before


def test_inspect_is_bounded_owner_scoped_and_fail_closed_on_tamper(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    before = board.path.stat().st_mtime_ns
    assert main(_args(tmp_path / "state", "inspect", job_id)) == 0
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["kind"] == "jobs_inspect"
    assert payload["card"]["id"] == job_id
    assert payload["card"]["pending_interaction_count"] == 1
    assert "private task body" not in json.dumps(payload)
    assert "source_session_id" not in json.dumps(payload)
    assert board.path.stat().st_mtime_ns == before

    assert main(
        [
            "--state-root",
            str(tmp_path / "state"),
            "--owner-user-id",
            "8",
            "--chat-id",
            "84",
            "inspect",
            job_id,
        ]
    ) == 2
    assert job_id not in capsys.readouterr().err  # type: ignore[attr-defined]

    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_interaction_events SET actor = 'forged' WHERE sequence = 1"
        )
    assert main(_args(tmp_path / "state", "inspect", job_id)) == 2
    tampered = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert tampered["audit_integrity"]["status"] == "tampered"


def test_inspect_text_view_is_content_free(tmp_path: Path, capsys: object) -> None:
    _board, job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "inspect", job_id, "--format", "text")) == 0
    text = capsys.readouterr().out  # type: ignore[attr-defined]
    assert f"jobs inspect scope=owner:7/chat:42 id={job_id}" in text
    assert "private task body" not in text


def test_diff_is_bounded_metadata_only_and_detects_stable_changes(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "inspect", job_id)) == 0
    previous_path = tmp_path / "previous-inspect.json"
    previous_path.write_text(capsys.readouterr().out, encoding="utf-8")  # type: ignore[attr-defined]
    before = board.path.stat().st_mtime_ns

    assert main(
        _args(tmp_path / "state", "diff", job_id, "--previous", str(previous_path))
    ) == 0
    unchanged = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert unchanged["kind"] == "jobs_diff"
    assert unchanged["changed"] is False
    assert unchanged["changes"] == {}
    assert unchanged["current_integrity"]["status"] == "verified"
    assert unchanged["previous_integrity"]["status"] == "verified"
    assert board.path.stat().st_mtime_ns == before

    with sqlite3.connect(board.path) as connection:
        connection.execute(
            """
            UPDATE jobs
            SET status = 'running', attempts = 2, lease_expires = ?,
                cancel_requested = 1, updated_at = ?
            WHERE id = ?
            """,
            (time.time() + 120.0, time.time(), job_id),
        )
    assert main(
        _args(
            tmp_path / "state",
            "diff",
            job_id,
            "--previous",
            str(previous_path),
        )
    ) == 0
    changed = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert changed["changed"] is True
    assert set(changed["changes"]) >= {
        "status",
        "attempts",
        "lease_state",
        "cancel_requested",
        "health_counts",
    }
    assert "private task body" not in json.dumps(changed)
    assert "ark-code-latest" not in json.dumps(changed)
    assert board.path.stat().st_mtime_ns != before


def test_diff_rejects_malformed_cross_scope_and_tampered_snapshots(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "inspect", job_id)) == 0
    original = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]

    malformed = dict(original)
    malformed["task"] = "must never be accepted"
    malformed_path = tmp_path / "malformed.json"
    malformed_path.write_text(json.dumps(malformed), encoding="utf-8")
    assert main(
        _args(tmp_path / "state", "diff", job_id, "--previous", str(malformed_path))
    ) == 2
    error = capsys.readouterr()  # type: ignore[attr-defined]
    assert "must never be accepted" not in error.err
    assert error.out == ""

    wrong_scope = dict(original)
    wrong_scope["owner_user_id"] = 8
    wrong_path = tmp_path / "wrong-owner.json"
    wrong_path.write_text(json.dumps(wrong_scope), encoding="utf-8")
    assert main(
        _args(tmp_path / "state", "diff", job_id, "--previous", str(wrong_path))
    ) == 2
    wrong_error = capsys.readouterr()  # type: ignore[attr-defined]
    assert job_id not in wrong_error.err
    assert wrong_error.out == ""

    tampered = dict(original)
    tampered["audit_integrity"] = {
        "status": "tampered",
        "checked_events": 1,
        "first_bad_sequence": 1,
    }
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    assert main(
        _args(tmp_path / "state", "diff", job_id, "--previous", str(tampered_path))
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]

    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_interaction_events SET actor = 'forged' WHERE sequence = 1"
        )
    assert main(
        _args(tmp_path / "state", "diff", job_id, "--previous", str(malformed_path))
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]


def test_diff_text_and_stdin_input_remain_content_free(
    tmp_path: Path,
    capsys: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _board, job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "inspect", job_id)) == 0
    previous = capsys.readouterr().out  # type: ignore[attr-defined]
    monkeypatch.setattr("sys.stdin", io.StringIO(previous))
    assert main(
        _args(
            tmp_path / "state",
            "diff",
            job_id,
            "--previous",
            "-",
            "--format",
            "text",
        )
    ) == 0
    text = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "jobs diff scope=owner:7/chat:42" in text
    assert "changed=false" in text
    assert "fields=none" in text
    assert "private task body" not in text


def test_validate_snapshot_is_state_free_and_bounded(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "inspect", job_id)) == 0
    snapshot_path = tmp_path / "saved-inspect.json"
    snapshot_path.write_text(capsys.readouterr().out, encoding="utf-8")  # type: ignore[attr-defined]
    missing_root = tmp_path / "never-opened"

    assert main(
        [
            "--state-root",
            str(missing_root),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate",
            job_id,
            "--snapshot",
            str(snapshot_path),
        ]
    ) == 0
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["kind"] == "jobs_validate"
    assert payload["valid"] is True
    assert payload["integrity"]["status"] == "verified"
    assert not (missing_root / "jobs" / "board.sqlite3").exists()
    assert board.path.is_file()

    assert main(
        [
            "--state-root",
            str(missing_root),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate",
            job_id,
            "--snapshot",
            str(snapshot_path),
            "--format",
            "text",
        ]
    ) == 0
    text = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "jobs validate scope=owner:7/chat:42" in text
    assert "valid=true" in text
    assert "private task body" not in text


def test_validate_snapshot_fails_closed_on_scope_tamper_and_size(
    tmp_path: Path,
    capsys: object,
) -> None:
    _board, job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "inspect", job_id)) == 0
    original = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]

    wrong = dict(original)
    wrong["chat_id"] = 99
    wrong_path = tmp_path / "wrong.json"
    wrong_path.write_text(json.dumps(wrong), encoding="utf-8")
    assert main(
        [
            "--state-root",
            str(tmp_path / "missing"),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate",
            job_id,
            "--snapshot",
            str(wrong_path),
        ]
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]


def test_validate_events_is_state_free_freshness_checked_and_fingerprint_bound(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "events", job_id)) == 0
    encoded = capsys.readouterr().out  # type: ignore[attr-defined]
    source = tmp_path / "events.json"
    source.write_text(encoded, encoding="utf-8")
    missing_root = tmp_path / "state-free-events"

    assert main(
        [
            "--state-root",
            str(missing_root),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate-events",
            job_id,
            "--snapshot",
            str(source),
            "--expected-integrity",
            "verified",
        ]
    ) == 0
    result = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert result["kind"] == "jobs_events_validate"
    assert result["valid"] is True
    assert result["integrity"]["status"] == "verified"
    assert result["fingerprint"].startswith("sha256:")
    assert not (missing_root / "jobs" / "board.sqlite3").exists()
    before = board.path.stat().st_mtime_ns

    # A legal-looking event mutation is still rejected by the envelope hash.
    tampered = json.loads(encoded)
    tampered["events"][0]["action"] = "other"
    tampered_path = tmp_path / "tampered-events.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    assert main(
        [
            "--state-root",
            str(missing_root),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate-events",
            job_id,
            "--snapshot",
            str(tampered_path),
        ]
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]

    old = json.loads(encoded)
    old["generated_at"] = time.time() - 120.0
    old.pop("fingerprint", None)
    old_path = tmp_path / "old-events.json"
    old_path.write_text(json.dumps(old), encoding="utf-8")
    assert main(
        [
            "--state-root",
            str(missing_root),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate-events",
            job_id,
            "--snapshot",
            str(old_path),
            "--max-age-seconds",
            "10",
        ]
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]
    assert board.path.stat().st_mtime_ns == before


def test_diff_and_validate_can_enforce_snapshot_freshness_without_changing_default(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "inspect", job_id)) == 0
    original = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]

    old = dict(original)
    old.pop("fingerprint", None)
    old["observed_at"] = time.time() - 120.0
    old_path = tmp_path / "old-inspect.json"
    old_path.write_text(json.dumps(old), encoding="utf-8")

    # Backward-compatible default: no age bound means a structurally valid old
    # snapshot can still be compared for forensic purposes.
    assert main(_args(tmp_path / "state", "diff", job_id, "--previous", str(old_path))) == 0
    assert json.loads(capsys.readouterr().out)["changed"] is False  # type: ignore[attr-defined]

    assert main(
        _args(
            tmp_path / "state",
            "diff",
            job_id,
            "--previous",
            str(old_path),
            "--max-age-seconds",
            "10",
        )
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]


    future = dict(original)
    future.pop("fingerprint", None)
    future["observed_at"] = time.time() + 120.0
    future_path = tmp_path / "future-inspect.json"
    future_path.write_text(json.dumps(future), encoding="utf-8")
    assert main(
        [
            "--state-root",
            str(tmp_path / "missing"),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate",
            job_id,
            "--snapshot",
            str(future_path),
            "--max-age-seconds",
            "10",
        ]
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]

    tampered = dict(original)
    tampered["audit_integrity"] = {
        "status": "tampered",
        "checked_events": 1,
        "first_bad_sequence": 1,
    }
    tampered_path = tmp_path / "tampered-validate.json"
    tampered_path.write_text(json.dumps(tampered), encoding="utf-8")
    assert main(
        [
            "--state-root",
            str(tmp_path / "missing"),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate",
            job_id,
            "--snapshot",
            str(tampered_path),
        ]
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]

    oversized_path = tmp_path / "oversized.json"
    oversized_path.write_text("x" * 4_001, encoding="utf-8")
    assert main(
        [
            "--state-root",
            str(tmp_path / "missing"),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate",
            job_id,
            "--snapshot",
            str(oversized_path),
            "--max-bytes",
            "4000",
        ]
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]


def test_bundle_is_bounded_validate_ready_and_reusable_by_diff(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    before = board.path.stat().st_mtime_ns
    assert main(_args(tmp_path / "state", "bundle", job_id)) == 0
    bundle = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert bundle["kind"] == "jobs_bundle"
    assert bundle["snapshot"]["kind"] == "jobs_inspect"
    assert bundle["snapshot"]["fingerprint"] == bundle["manifest"]["fingerprint"]
    assert bundle["manifest"]["snapshot_bytes"] > 0
    assert "private task body" not in json.dumps(bundle)
    assert board.path.stat().st_mtime_ns == before

    bundle_path = tmp_path / "bundle.json"
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    assert main(
        [
            "--state-root",
            str(tmp_path / "missing"),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate",
            job_id,
            "--snapshot",
            str(bundle_path),
        ]
    ) == 0
    validated = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert validated["valid"] is True
    assert validated["fingerprint"] == bundle["manifest"]["fingerprint"]

    assert main(
        _args(tmp_path / "state", "diff", job_id, "--previous", str(bundle_path))
    ) == 0
    diff = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert diff["changed"] is False
    assert diff["current_fingerprint"] != ""
    assert diff["previous_fingerprint"] == bundle["manifest"]["fingerprint"]


def test_bundle_rejects_manifest_or_fingerprint_tampering(
    tmp_path: Path,
    capsys: object,
) -> None:
    _board, job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "bundle", job_id)) == 0
    bundle = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    bundle["manifest"]["snapshot_bytes"] += 1
    path = tmp_path / "tampered-bundle.json"
    path.write_text(json.dumps(bundle), encoding="utf-8")
    assert main(
        [
            "--state-root",
            str(tmp_path / "missing"),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "validate",
            job_id,
            "--snapshot",
            str(path),
        ]
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]


def test_verify_bundle_requires_expected_fingerprint_and_is_state_free(
    tmp_path: Path,
    capsys: object,
) -> None:
    board, job_id, _request_id = _seed(tmp_path / "state")
    assert main(_args(tmp_path / "state", "bundle", job_id)) == 0
    bundle = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    bundle_path = tmp_path / "handoff-bundle.json"
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
    missing_root = tmp_path / "verify-must-not-create"

    assert main(
        [
            "--state-root",
            str(missing_root),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "verify",
            job_id,
            "--bundle",
            str(bundle_path),
            "--expected-fingerprint",
            bundle["fingerprint"],
        ]
    ) == 0
    verified = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert verified["kind"] == "jobs_verify"
    assert verified["valid"] is True
    assert verified["bundle_fingerprint"] == bundle["fingerprint"]
    assert verified["expected_fingerprint"] == bundle["fingerprint"]
    assert not missing_root.exists()
    assert board.path.exists()

    record_args = [
        "--state-root",
        str(tmp_path / "state"),
        "--owner-user-id",
        "7",
        "--chat-id",
        "42",
        "verify",
        job_id,
        "--bundle",
        str(bundle_path),
        "--expected-fingerprint",
        bundle["fingerprint"],
        "--record",
    ]
    assert main(record_args) == 0
    recorded = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert recorded["recorded"] is True
    event_sequence = recorded["audit_event_sequence"]
    assert main(record_args) == 0
    duplicate = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert duplicate["audit_event_sequence"] == event_sequence
    rejected_args = [
        item if item != bundle["fingerprint"] else "sha256:" + "0" * 64
        for item in record_args
    ]
    assert main(rejected_args) == 2
    rejected = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert rejected["valid"] is False
    assert rejected["outcome"] == "rejected"
    verification_events = [
        event
        for event in board.history(7, 42, job_id)
        if event.action.startswith("bundle_verify:")
    ]
    assert len(verification_events) == 2

    assert main(
        [
            "--state-root",
            str(missing_root),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "verify",
            job_id,
            "--bundle",
            str(bundle_path),
            "--expected-fingerprint",
            "sha256:" + "0" * 64,
        ]
    ) == 2
    assert capsys.readouterr().out == ""  # type: ignore[attr-defined]

    assert main(
        [
            "--state-root",
            str(missing_root),
            "--owner-user-id",
            "7",
            "--chat-id",
            "42",
            "verify",
            job_id,
            "--bundle",
            str(bundle_path),
            "--expected-fingerprint",
            bundle["fingerprint"],
            "--format",
            "text",
        ]
    ) == 0
    assert "jobs verify" in capsys.readouterr().out  # type: ignore[attr-defined]
