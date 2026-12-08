from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from xdsh.core.delivery import DurableDeliveryLedger
from xdsh.core.heartbeat import HeartbeatStore
from xdsh.core.jobs import DurableJobBoard, JobRequest
from xdsh.core.models import (
    LiteLlmExecutionProbe,
    LiteLlmModelCatalog,
    ModelAvailability,
    ModelDirectory,
    ModelProvider,
    ModelRouteHealth,
)
from xdsh.ops.reconciler import ReconcilerConfig, ReconciliationReport, ServiceReconciler
from xdsh.telegram.state import TelegramState


def test_reconciler_is_quiet_when_no_process_has_ever_started(tmp_path: Path) -> None:
    report = _run(
        ServiceReconciler(
            ReconcilerConfig(state_root=tmp_path / "state"),
            clock=lambda: 100.0,
        )
    )
    assert report.overall == "healthy"
    assert {item.reason for item in report.components if item.name in {"telegram", "cli"}} == {
        "heartbeat_missing"
    }
    assert all("prompt" not in str(item.as_dict()) for item in report.components)


def test_reconciler_marks_stale_heartbeats_without_mutating_them(tmp_path: Path) -> None:
    root = tmp_path / "state"
    TelegramState(root).touch_heartbeat(now=100.0)
    HeartbeatStore(root, "cli").touch(now=100.0)
    before_telegram = (root / "telegram" / "heartbeat").read_text(encoding="ascii")
    before_cli = (root / "heartbeats" / "cli.heartbeat").read_text(encoding="ascii")
    report = _run(
        ServiceReconciler(
            ReconcilerConfig(
                state_root=root,
                telegram_max_age_seconds=20,
                cli_max_age_seconds=20,
            ),
            clock=lambda: 130.0,
        )
    )
    assert report.overall == "degraded"
    assert {item.reason for item in report.components if item.name in {"telegram", "cli"}} == {
        "heartbeat_stale"
    }
    assert (root / "telegram" / "heartbeat").read_text(encoding="ascii") == before_telegram
    assert (root / "heartbeats" / "cli.heartbeat").read_text(encoding="ascii") == before_cli


def test_reconciler_surfaces_running_delivery_as_unknown_and_never_replays(tmp_path: Path) -> None:
    root = tmp_path / "state"
    ledger = DurableDeliveryLedger(root)
    turn = ledger.begin_direct(
        chat_id=7,
        session_key="main",
        session_id="cli-session",
        prompt="secret prompt must not appear",
    )
    report = _run(ServiceReconciler(ReconcilerConfig(state_root=root), clock=lambda: 20.0))
    delivery = next(item for item in report.components if item.name == "delivery")
    assert delivery.status == "unknown"
    assert delivery.reason == "ambiguous_state"
    actions = _run(
        ServiceReconciler(
            ReconcilerConfig(state_root=root, reconcile_delivery=True),
            clock=lambda: 20.0,
        )
    ).actions
    assert any(action.startswith("turn_unknown:") for action in actions)
    assert ledger.unknown_turns(7)[0].id == turn.id
    assert "secret prompt" not in str(actions)
    assert ledger.queued(7) == ()


def test_reconciler_marks_expired_job_lease_unknown_but_does_not_start_another_job(
    tmp_path: Path,
) -> None:
    root = tmp_path / "state"
    now = 100.0
    board = DurableJobBoard(root, clock=lambda: now)
    job = board.submit(
        JobRequest(
            owner_user_id=1,
            chat_id=2,
            session_key="main",
            source_session_id="cli-session",
            task="do not expose this",
            model="ark-code-latest",
        )
    )
    lease = board.tick("worker", lease_seconds=30).leases[0]
    assert lease.job.id == job.id
    now = 131.0
    report = _run(ServiceReconciler(ReconcilerConfig(state_root=root), clock=lambda: now))
    jobs = next(item for item in report.components if item.name == "jobs")
    assert jobs.status == "unknown"
    assert jobs.reason == "expired_lease"
    # The observation does not call tick and therefore cannot lease work.
    assert board.health_summary(now=now).running_expired == 1


def test_reconciler_surfaces_stale_pending_interaction_without_expiring_it(
    tmp_path: Path,
) -> None:
    root = tmp_path / "state"
    now = [100.0]
    board = DurableJobBoard(
        root,
        id_factory=iter(("aaaa1111", "bbbb2222", "cccc3333")).__next__,
        clock=lambda: now[0],
    )
    job = board.submit(
        JobRequest(
            owner_user_id=1,
            chat_id=2,
            session_key="main",
            source_session_id="cli-session",
            task="private task",
            model="ark-code-latest",
        )
    )
    lease = board.tick("worker", lease_seconds=900).leases[0]
    board.request_interaction(1, 2, job.id, kind="clarify", text="need more focus")
    now[0] = 201.0
    report = _run(
        ServiceReconciler(
            ReconcilerConfig(
                state_root=root,
                pending_interaction_warning_seconds=60.0,
            ),
            clock=lambda: now[0],
        )
    )
    jobs = next(item for item in report.components if item.name == "jobs")
    assert jobs.status == "degraded"
    assert jobs.reason == "pending_interaction_stale"
    assert dict(jobs.counts)["pending_requests"] == 1
    assert board.interactions(1, 2, job.id)[0].status == "pending"
    assert lease.job.id == job.id


def test_reconciler_marks_tampered_interaction_audit_unknown(tmp_path: Path) -> None:
    root = tmp_path / "state"
    board = DurableJobBoard(
        root,
        id_factory=iter(("aaaa1111", "bbbb2222")).__next__,
        clock=lambda: 100.0,
    )
    job = board.submit(
        JobRequest(
            owner_user_id=1,
            chat_id=2,
            session_key="main",
            source_session_id="cli-session",
            task="private task",
            model="ark-code-latest",
        )
    )
    board.request_interaction(1, 2, job.id, kind="steer", text="change direction")
    with sqlite3.connect(board.path) as connection:
        connection.execute(
            "UPDATE job_interaction_events SET actor = 'forged' WHERE sequence = 1"
        )
    report = _run(ServiceReconciler(ReconcilerConfig(state_root=root), clock=lambda: 100.0))
    jobs = next(item for item in report.components if item.name == "jobs")
    assert jobs.status == "unknown"
    assert jobs.reason == "interaction_audit_tampered"
    assert "change direction" not in str(report.as_dict())


def test_reconciler_json_is_aggregate_only(tmp_path: Path) -> None:
    root = tmp_path / "state"
    ledger = DurableDeliveryLedger(root)
    ledger.begin_direct(
        chat_id=1,
        session_key="main",
        session_id="cli-session",
        prompt="never serialize this prompt",
    )
    report = _run(ServiceReconciler(ReconcilerConfig(state_root=root), clock=lambda: 1.0))
    payload = str(report.as_dict())
    assert "never serialize" not in payload
    assert "components" in report.as_dict()


def test_reconciler_records_bounded_trends_only_when_explicit(tmp_path: Path) -> None:
    root = tmp_path / "state"
    HeartbeatStore(root, "cli").touch(now=100.0)
    quiet = _run(
        ServiceReconciler(
            ReconcilerConfig(state_root=root),
            clock=lambda: 100.0,
        )
    )
    assert quiet.trends == ()
    assert not (root / "health" / "trends.sqlite3").exists()

    recorded = _run(
        ServiceReconciler(
            ReconcilerConfig(state_root=root, record_trends=True),
            clock=lambda: 100.0,
        )
    )
    assert {trend.days for trend in recorded.trends} == {7, 30}
    assert all(trend.samples == 1 for trend in recorded.trends)
    payload = str(recorded.as_dict())
    assert "secret" not in payload and "prompt" not in payload


@pytest.mark.asyncio
async def test_reconciler_probe_mode_is_opt_in_and_bounded(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    async def snapshot(_catalog: object) -> ModelDirectory:
        return ModelDirectory(
            (
                ModelProvider(
                    "volc-coding",
                    ("ark-code-latest", "route-b", "route-c"),
                ),
            )
        )

    async def probe(_probe: object, model: str) -> ModelRouteHealth:
        return ModelRouteHealth(
            model=model,
            availability=(
                ModelAvailability.UNAVAILABLE
                if model == "route-b"
                else ModelAvailability.AVAILABLE
            ),
        )

    monkeypatch.setattr(LiteLlmModelCatalog, "snapshot", snapshot)
    monkeypatch.setattr(LiteLlmExecutionProbe, "probe", probe)
    report = await ServiceReconciler(
        ReconcilerConfig(
            state_root=tmp_path / "state",
            check_models=True,
            probe_models=True,
            model_base_url="http://127.0.0.1:4000",
            model_probe_max_routes=2,
        ),
        clock=lambda: 100.0,
    ).run_once()
    model = next(item for item in report.components if item.name == "model_route")
    assert model.status == "degraded"
    assert model.routes == (
        ("ark-code-latest", "available"),
        ("route-b", "unavailable"),
        ("route-c", "not_observed"),
    )


def _run(reconciler: ServiceReconciler) -> ReconciliationReport:
    import asyncio

    return asyncio.run(reconciler.run_once())
