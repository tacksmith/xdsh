from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from xdsh.core.jobs import (
    DurableJobBoard,
    DurableJobError,
    JobRequest,
    ScheduleRequest,
)


class IdFactory:
    def __init__(self, *values: str) -> None:
        self._values: Iterator[str] = iter(values)

    def __call__(self) -> str:
        return next(self._values)


def _request(task: str, *, dependencies: tuple[str, ...] = ()) -> JobRequest:
    return JobRequest(
        owner_user_id=7,
        chat_id=42,
        session_key="main",
        source_session_id="telegram-chat-42",
        task=task,
        model="test-model",
        dependencies=dependencies,
    )


def test_dependency_job_is_dispatched_only_after_prerequisite_completes(
    tmp_path: Path,
) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory(
            "aaaa1111",
            "bbbb2222",
            "cccc3333",
            "dddd4444",
            "eeee5555",
            "ffff6666",
        ),
        clock=lambda: 1_000.0,
    )
    prerequisite = board.submit(_request("collect evidence"))
    dependent = board.submit(
        _request("write report", dependencies=(prerequisite.id,))
    )

    first_tick = board.tick("worker-a")

    assert [lease.job.id for lease in first_tick.leases] == [prerequisite.id]
    assert board.get(7, 42, dependent.id).status == "blocked"

    board.heartbeat(first_tick.leases[0], partial_text="evidence collected")
    board.finish(
        first_tick.leases[0],
        outcome="completed",
        result_text="source list",
    )
    terminal = board.pending_results()
    assert [(item.id, item.result_text) for item in terminal] == [
        (prerequisite.id, "source list")
    ]
    board.acknowledge_result(terminal[0])
    assert board.pending_results() == ()
    second_tick = board.tick("worker-a")

    assert [lease.job.id for lease in second_tick.leases] == [dependent.id]
    snapshot = board.snapshot(7, 42)
    assert snapshot.counts == {"completed": 1, "running": 1}
    assert board.path.stat().st_mode & 0o777 == 0o600
    assert board.root.stat().st_mode & 0o777 == 0o700


def test_worker_takeover_preserves_partial_and_requires_explicit_retry(
    tmp_path: Path,
) -> None:
    now = [1_000.0]
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333", "dddd4444"),
        clock=lambda: now[0],
    )
    job = board.submit(_request("write side-effecting artifact"))
    old_lease = board.tick("worker-old").leases[0]
    board.heartbeat(old_lease, partial_text="created draft.txt")

    recovered = board.tick("worker-new", takeover=True)

    assert recovered.leases == ()
    assert [(item.id, item.status, item.partial_text) for item in recovered.unknown_jobs] == [
        (job.id, "unknown", "created draft.txt")
    ]
    with pytest.raises(DurableJobError, match="lease"):
        board.finish(old_lease, outcome="completed", result_text="must not win")

    retried = board.control(7, 42, job.id, action="retry")
    assert retried.status == "queued"
    assert retried.partial_text == ""
    new_lease = board.tick("worker-new").leases[0]
    assert new_lease.job.id == job.id
    assert new_lease.job.attempts == 2
    assert new_lease.job.runner_session_id == "telegram-job-42-aaaa1111-a2"
    assert new_lease.job.runner_session_id != old_lease.job.runner_session_id


def test_parallel_ceiling_dependency_failure_and_history_are_observable(
    tmp_path: Path,
) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory(
            "aaaa1111",
            "bbbb2222",
            "cccc3333",
            "dddd4444",
            "eeee5555",
            "aaaa2222",
            "bbbb3333",
            "cccc4444",
            "dddd5555",
        ),
        clock=lambda: 1_000.0,
        max_parallel_jobs=3,
    )
    prerequisite = board.submit(_request("prerequisite"))
    dependent = board.submit(_request("dependent", dependencies=(prerequisite.id,)))
    independent = [board.submit(_request(f"independent {index}")) for index in range(3)]

    first = board.tick("worker-a")

    assert [lease.job.id for lease in first.leases] == [
        prerequisite.id,
        independent[0].id,
        independent[1].id,
    ]
    board.finish(
        first.leases[0],
        outcome="failed",
        error_text="source unavailable",
    )
    second = board.tick("worker-a")

    assert [lease.job.id for lease in second.leases] == [independent[2].id]
    assert board.get(7, 42, dependent.id).status == "manual_review"
    assert [event.action for event in board.history(7, 42, prerequisite.id)] == [
        "submitted",
        "leased",
        "failed",
    ]


def test_one_shot_schedule_materializes_exactly_once_at_due_minute(
    tmp_path: Path,
) -> None:
    now = [1_000.0]
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333", "dddd4444"),
        clock=lambda: now[0],
    )
    schedule = board.schedule(
        ScheduleRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="scheduled report",
            model="test-model",
            kind="at",
            expression="1970-01-01T00:20",
            timezone="UTC",
        )
    )

    assert schedule.next_run_at == 1_200.0
    assert board.tick("worker-a").leases == ()

    now[0] = 1_200.0
    due = board.tick("worker-a")

    assert len(due.leases) == 1
    assert due.leases[0].job.kind == "scheduled"
    assert due.leases[0].job.task == "scheduled report"
    assert board.snapshot(7, 42).schedules[0].enabled is False

    repeated = board.tick("worker-a")
    assert repeated.leases == ()
    assert len(board.snapshot(7, 42).jobs) == 1


def test_interval_coalesces_missed_runs_and_cron_uses_explicit_timezone(
    tmp_path: Path,
) -> None:
    now = [1_000.0]
    interval_board = DurableJobBoard(
        tmp_path / "interval-state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333"),
        clock=lambda: now[0],
    )
    interval = interval_board.schedule(
        ScheduleRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="minute check",
            model="test-model",
            kind="interval",
            expression="1",
            timezone="UTC",
        )
    )
    assert interval.next_run_at == 1_060.0

    now[0] = 1_300.0
    assert len(interval_board.tick("worker-a").leases) == 1
    interval_after = interval_board.snapshot(7, 42).schedules[0]
    assert interval_after.last_scheduled_for == 1_060.0
    assert interval_after.next_run_at == 1_360.0
    assert len(interval_board.snapshot(7, 42).jobs) == 1

    start = datetime(2026, 8, 29, 6, 1, tzinfo=timezone.utc).timestamp()
    now[0] = start
    cron_board = DurableJobBoard(
        tmp_path / "cron-state",
        id_factory=IdFactory("dddd4444", "eeee5555", "ffff6666"),
        clock=lambda: now[0],
    )
    cron = cron_board.schedule(
        ScheduleRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="five minute check",
            model="test-model",
            kind="cron",
            expression="*/5 * * * *",
            timezone="UTC",
        )
    )
    assert cron.next_run_at == datetime(
        2026, 8, 29, 6, 5, tzinfo=timezone.utc
    ).timestamp()

    now[0] = cron.next_run_at
    assert len(cron_board.tick("worker-b").leases) == 1
    assert cron_board.snapshot(7, 42).schedules[0].next_run_at == datetime(
        2026, 8, 29, 6, 10, tzinfo=timezone.utc
    ).timestamp()


def test_schedule_can_be_disabled_and_reenabled_without_replaying_missed_runs(
    tmp_path: Path,
) -> None:
    now = [1_000.0]
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111"),
        clock=lambda: now[0],
    )
    schedule = board.schedule(
        ScheduleRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task="controlled interval",
            model="test-model",
            kind="interval",
            expression="1",
            timezone="UTC",
        )
    )
    disabled = board.control_schedule(7, 42, schedule.id, action="disable")

    now[0] = 1_300.0
    assert disabled.enabled is False
    assert board.tick("worker-a").leases == ()

    enabled = board.control_schedule(7, 42, schedule.id, action="enable")

    assert enabled.enabled is True
    assert enabled.next_run_at == 1_360.0
    assert [event.action for event in board.schedule_history(7, 42, schedule.id)] == [
        "created",
        "disabled",
        "enabled",
    ]


def test_dispatch_and_result_delivery_recheck_current_owner_allowlist(
    tmp_path: Path,
) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory(
            "aaaa1111",
            "bbbb2222",
            "cccc3333",
            "dddd4444",
        ),
        clock=lambda: 1_000.0,
    )
    allowed = board.submit(_request("allowed owner"))
    removed = board.submit(
        replace(
            _request("removed owner"),
            owner_user_id=8,
            chat_id=84,
            source_session_id="telegram-chat-84",
        )
    )

    tick = board.tick("worker-a", allowed_owner_ids=frozenset({7}))

    assert [lease.job.id for lease in tick.leases] == [allowed.id]
    assert board.get(8, 84, removed.id).status == "queued"
    board.finish(tick.leases[0], outcome="completed", result_text="done")
    assert [job.id for job in board.pending_results(frozenset({8}))] == []
    assert [job.id for job in board.pending_results(frozenset({7}))] == [allowed.id]


def test_pending_job_capacity_is_bounded_until_owner_resolves_work(
    tmp_path: Path,
) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory(
            "aaaa1111",
            "bbbb2222",
            "cccc3333",
            "dddd4444",
            "eeee5555",
        ),
        clock=lambda: 1_000.0,
        max_pending_jobs=2,
    )
    board.submit(_request("first"))
    board.submit(_request("second"))

    with pytest.raises(DurableJobError, match="最多"):
        board.submit(_request("third"))

    leases = board.tick("worker-a").leases
    board.finish(leases[0], outcome="completed", result_text="done")

    assert board.submit(_request("third")).status == "queued"


def test_enabled_schedule_capacity_is_bounded_and_disable_frees_slot(
    tmp_path: Path,
) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222"),
        clock=lambda: 1_000.0,
        max_schedules=1,
    )

    def request(task: str) -> ScheduleRequest:
        return ScheduleRequest(
            owner_user_id=7,
            chat_id=42,
            session_key="main",
            source_session_id="telegram-chat-42",
            task=task,
            model="test-model",
            kind="interval",
            expression="1",
            timezone="UTC",
        )

    first = board.schedule(request("first"))
    with pytest.raises(DurableJobError, match="最多"):
        board.schedule(request("second"))

    board.control_schedule(7, 42, first.id, action="disable")
    assert board.schedule(request("second")).enabled is True


def test_projection_is_bounded_owner_scoped_and_payload_free(tmp_path: Path) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333", "dddd4444"),
        clock=lambda: 1_000.0,
        max_parallel_jobs=1,
    )
    first = board.submit(_request("private prompt one"))
    second = board.submit(_request("private prompt two"))
    other = board.submit(replace(_request("other owner"), owner_user_id=8, chat_id=84))
    lease = board.tick("worker").leases[0]
    assert lease.job.id == first.id
    board.heartbeat(lease, partial_text="private partial")

    projection = board.projection(7, 42, status="running", limit=1, now=1_010.0)
    assert projection.total == 1
    assert projection.truncated is False
    assert projection.cards[0].id == first.id
    assert projection.cards[0].partial_characters == len("private partial")
    assert projection.cards[0].lease_remaining_seconds == 80.0
    assert "private prompt" not in str(projection)
    assert board.projection(8, 84).cards[0].id == other.id
    assert board.projection(7, 42, status="queued").cards[0].id == second.id


def test_interaction_request_is_audited_owner_scoped_and_non_mutating(
    tmp_path: Path,
) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333"),
        clock=lambda: 1_000.0,
        max_parallel_jobs=1,
    )
    job = board.submit(_request("long running work"))
    lease = board.tick("worker").leases[0]
    before = board.get(7, 42, job.id)

    request = board.request_interaction(
        7,
        42,
        job.id,
        kind="steer",
        text="focus on the bounded report",
    )

    assert request.id == "cccc3333"
    assert request.job_id == job.id
    assert request.status == "pending"
    assert request.job_status == "running"
    assert board.get(7, 42, job.id) == before
    assert board.projection(7, 42).cards[0].pending_interaction_count == 1
    assert board.interactions(7, 42, job.id) == (request,)
    assert [event.action for event in board.interaction_history(7, 42, request.id)] == [
        "steer_requested"
    ]

    assert board.interactions(8, 84, job.id) == ()
    with pytest.raises(DurableJobError, match="不屬於目前 owner"):
        board.control_interaction(8, 84, request.id, action="acknowledge")

    acknowledged = board.control_interaction(
        7,
        42,
        request.id,
        action="acknowledge",
    )
    assert acknowledged.status == "acknowledged"
    assert acknowledged.decided_at == 1_000.0
    assert board.projection(7, 42).cards[0].pending_interaction_count == 0
    assert [event.action for event in board.interaction_history(7, 42, request.id)] == [
        "steer_requested",
        "acknowledge",
    ]
    exported = json.loads(board.export_interactions(7, 42, job.id, now=1_010.0))
    assert exported["scope"] == "owner-chat"
    assert exported["integrity"]["status"] == "verified"
    assert exported["requests"][0]["id"] == request.id
    assert exported["requests"][0]["age_seconds"] == 10.0
    assert "long running work" not in json.dumps(exported)
    assert "session_id" not in json.dumps(exported)
    assert lease.job.id == job.id


def test_interaction_request_is_bounded_rejected_and_expires_on_terminal_finish(
    tmp_path: Path,
) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333", "dddd4444"),
        clock=lambda: 1_000.0,
        max_parallel_jobs=1,
    )
    job = board.submit(_request("side effecting work"))
    lease = board.tick("worker").leases[0]
    request = board.request_interaction(
        7,
        42,
        job.id,
        kind="clarify",
        text="please preserve the partial result",
    )
    with pytest.raises(DurableJobError, match="相同互動"):
        board.request_interaction(
            7,
            42,
            job.id,
            kind="clarify",
            text="please preserve the partial result",
        )
    with pytest.raises(DurableJobError, match="憑據"):
        board.request_interaction(
            7,
            42,
            job.id,
            kind="steer",
            text="use XDSH_API_KEY=secret-value",
        )
    finished = board.finish(lease, outcome="completed", result_text="done")
    assert finished.status == "completed"
    expired = board.interactions(7, 42, job.id)[0]
    assert expired.id == request.id
    assert expired.status == "expired"
    assert [event.action for event in board.interaction_history(7, 42, request.id)] == [
        "clarify_requested",
        "expired",
    ]
    with pytest.raises(DurableJobError, match="不能新增互動"):
        board.request_interaction(
            7,
            42,
            job.id,
            kind="steer",
            text="too late",
        )


def test_interaction_health_is_owner_scoped_and_content_free(tmp_path: Path) -> None:
    now = [1_000.0]
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory(
            "aaaa1111",
            "bbbb2222",
            "cccc3333",
            "dddd4444",
            "eeee5555",
            "ffff6666",
        ),
        clock=lambda: now[0],
        max_parallel_jobs=2,
    )
    first = board.submit(_request("private owner one"))
    second = board.submit(replace(_request("private owner two"), chat_id=43))
    first_lease, second_lease = board.tick("worker").leases
    board.request_interaction(7, 42, first.id, kind="clarify", text="one")
    board.request_interaction(7, 43, second.id, kind="steer", text="two")
    now[0] = 1_120.0

    summary = board.interaction_health(7, 42)
    assert summary.pending == 1
    assert summary.oldest_age_seconds == 120.0
    assert board.interaction_health(7, 43).pending == 1
    assert board.interaction_health(8, 84).pending == 0
    assert "private owner" not in str(summary)
    assert first_lease.job.id == first.id
    assert second_lease.job.id == second.id


def test_health_summary_can_be_owner_scoped_without_loading_content(tmp_path: Path) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory(
            "aaaa1111",
            "bbbb2222",
            "cccc3333",
            "dddd4444",
            "eeee5555",
            "ffff6666",
        ),
        clock=lambda: 100.0,
        max_parallel_jobs=2,
    )
    first = board.submit(_request("owner one secret"))
    second = board.submit(replace(_request("owner two secret"), chat_id=43))
    leases = board.tick("worker").leases
    board.request_interaction(7, 42, first.id, kind="clarify", text="one")
    board.request_interaction(7, 43, second.id, kind="steer", text="two")

    global_summary = board.health_summary(now=220.0)
    scoped = board.health_summary(now=220.0, owner_user_id=7, chat_id=42)
    assert dict(global_summary.counts)["running"] == 2
    assert dict(scoped.counts) == {"running": 1}
    assert scoped.pending_interactions == 1
    assert scoped.oldest_running_age_seconds == 120.0
    assert scoped.oldest_pending_interaction_age_seconds == 120.0
    with pytest.raises(ValueError, match="supplied together"):
        board.health_summary(owner_user_id=7)
    assert {lease.job.id for lease in leases} == {first.id, second.id}


def test_card_is_owner_scoped_and_never_selects_task_or_result(tmp_path: Path) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333"),
        clock=lambda: 100.0,
    )
    job = board.submit(_request("private task body"))
    lease = board.tick("worker").leases[0]
    board.heartbeat(lease, partial_text="partial answer")

    card = board.card(7, 42, job.id, now=120.0)
    assert card.id == job.id
    assert card.status == "running"
    assert card.partial_characters == len("partial answer")
    assert card.result_characters == 0
    with pytest.raises(DurableJobError, match="不存在或不屬於目前 owner"):
        board.card(8, 84, job.id, now=120.0)
    assert "private task body" not in str(card)
    assert "partial answer" not in str(card)


def test_bundle_verification_history_is_idempotent_and_owner_scoped(
    tmp_path: Path,
) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333"),
        clock=lambda: 100.0,
    )
    job = board.submit(_request("private verification task"))
    accepted = "sha256:" + "1" * 64
    rejected_expected = "sha256:" + "2" * 64

    first = board.record_verification(
        7,
        42,
        job.id,
        expected_fingerprint=accepted,
        actual_fingerprint=accepted,
        outcome="accepted",
    )
    duplicate = board.record_verification(
        7,
        42,
        job.id,
        expected_fingerprint=accepted,
        actual_fingerprint=accepted,
        outcome="accepted",
    )
    assert duplicate.sequence == first.sequence

    rejected = board.record_verification(
        7,
        42,
        job.id,
        expected_fingerprint=rejected_expected,
        actual_fingerprint=accepted,
        outcome="rejected",
    )
    assert rejected.sequence > first.sequence
    history = board.history(7, 42, job.id)
    assert [event.action for event in history].count(first.action) == 1
    assert any(event.action.startswith("bundle_verify:rejected:") for event in history)
    assert board.get(7, 42, job.id).status == "queued"
    with pytest.raises(DurableJobError, match="不存在或不屬於目前 owner"):
        board.record_verification(
            8,
            84,
            job.id,
            expected_fingerprint=accepted,
            actual_fingerprint=accepted,
            outcome="accepted",
        )
    with pytest.raises(DurableJobError, match="格式無效"):
        board.record_verification(
            7,
            42,
            job.id,
            expected_fingerprint="not-a-fingerprint",
            actual_fingerprint=accepted,
            outcome="accepted",
        )


def test_job_event_integrity_is_verified_and_detects_tampering(tmp_path: Path) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333"),
        clock=lambda: 100.0,
    )
    job = board.submit(_request("hash chain task"))
    board.tick("worker")

    history = board.history(7, 42, job.id)
    assert len(history) == 2
    assert history[0].prev_hash == ""
    assert len(history[0].event_hash) == 64
    assert history[1].prev_hash == history[0].event_hash
    assert board.verify_job_event_integrity().status == "verified"

    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_events SET action = 'forged' WHERE sequence = 1"
        )

    integrity = board.verify_job_event_integrity()
    assert integrity.status == "tampered"
    assert integrity.first_bad_sequence == 1


def test_job_event_integrity_reports_legacy_rows_without_mutating_schema(
    tmp_path: Path,
) -> None:
    root = tmp_path / "legacy"
    jobs_root = root / "jobs"
    jobs_root.mkdir(parents=True)
    path = jobs_root / "board.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE job_events (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                actor TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        connection.execute(
            "INSERT INTO job_events(job_id, action, status, actor, created_at) "
            "VALUES ('aaaa1111', 'submitted', 'queued', 'owner:7', 100.0)"
        )

    board = DurableJobBoard(root)
    before = {
        str(row[1])
        for row in sqlite3.connect(path).execute("PRAGMA table_info(job_events)")
    }
    integrity = board.verify_job_event_integrity()
    after = {
        str(row[1])
        for row in sqlite3.connect(path).execute("PRAGMA table_info(job_events)")
    }
    assert integrity.status == "legacy_unverified"
    assert integrity.checked_events == 1
    assert integrity.first_bad_sequence == 1
    assert before == after == {
        "sequence",
        "job_id",
        "action",
        "status",
        "actor",
        "created_at",
    }


def test_job_event_audit_redacts_arguments_and_is_bounded_owner_scoped(
    tmp_path: Path,
) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333", "dddd4444"),
        clock=lambda: 100.0,
    )
    job = board.submit(_request("private event task"))
    board.record_verification(
        7,
        42,
        job.id,
        expected_fingerprint="sha256:" + "1" * 64,
        actual_fingerprint="sha256:" + "2" * 64,
        outcome="rejected",
    )
    audit = board.job_event_audit(7, 42, job.id, limit=20)
    assert audit.integrity.status == "verified"
    assert audit.total == 2
    assert audit.events[-1].action == "bundle_verify:rejected"
    assert audit.events[-1].actor == "owner"
    assert "1" * 64 not in str(audit)
    assert "2" * 64 not in str(audit)
    exported = board.export_job_events(7, 42, job.id, limit=20, now=100.0)
    assert len(exported.encode("utf-8")) <= 32_000
    assert "bundle_verify:rejected" in exported
    assert "1" * 64 not in exported
    assert "private event task" not in exported
    assert board.job_event_audit(8, 84).events == ()
    with pytest.raises(DurableJobError, match="不存在或不屬於目前 owner"):
        board.job_event_audit(8, 84, job.id)


def test_interaction_integrity_detects_tampering_without_repairing_history(
    tmp_path: Path,
) -> None:
    board = DurableJobBoard(
        tmp_path / "state",
        id_factory=IdFactory("aaaa1111", "bbbb2222", "cccc3333", "dddd4444"),
        clock=lambda: 1_000.0,
    )
    job = board.submit(_request("private task"))
    board.request_interaction(7, 42, job.id, kind="clarify", text="keep scope")
    assert board.verify_interaction_integrity().status == "verified"

    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_interaction_events SET action = 'tampered' WHERE sequence = 1"
        )

    integrity = board.verify_interaction_integrity()
    assert integrity.status == "tampered"
    assert integrity.first_bad_sequence == 1
    exported = json.loads(board.export_interactions(7, 42, job.id))
    assert exported["integrity"]["status"] == "tampered"
    assert board.interactions(7, 42, job.id)[0].status == "pending"
