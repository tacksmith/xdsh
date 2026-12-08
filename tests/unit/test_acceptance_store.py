"""Persisted research authority survives restarts without rebaselining outputs."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from xdsh.core.acceptance_store import AcceptanceStore, load_host_baseline
from xdsh.core.artifact_acceptance import (
    PREFIX,
    AcceptanceError,
    ArtifactAcceptance,
    capture_acceptance,
)
from xdsh.ops.verify import main


def research_draft(workspace: Path, contract: str = "checks.json") -> ArtifactAcceptance:
    workspace.mkdir(exist_ok=True)
    (workspace / "method.json").write_text('{"parameters":{"scale":2}}')
    (workspace / contract).write_text(json.dumps({"unchanged": ["method.json"], "json": [{
        "path": "result.json", "source_json": {"/parameters": {
            "path": "method.json", "pointer": "/parameters"}}, "numbers": {"/value": {}},
    }]}))
    pending = capture_acceptance(PREFIX + json.dumps({"unchanged": [], "json": [],
                                 "deferred": {"path": contract, "profile": "research"}}), workspace)
    assert pending is not None
    return pending


def test_freeze_restores_original_rules_and_hashes_after_restart(tmp_path: Path) -> None:
    workspace = tmp_path / "work"
    pending = research_draft(workspace)
    root = tmp_path / "state"
    store = AcceptanceStore(root)
    draft = store.begin(pending, "session-a")
    assert draft.snapshot is None and draft.baseline_id is None
    frozen = store.freeze(draft, pending.capture_deferred(), capture_point="tool_boundary")
    assert frozen.baseline_id and frozen.capture_point == "tool_boundary"
    assert frozen.snapshot is not None
    assert root.stat().st_mode & 0o777 == 0o700
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in root.iterdir())
    (workspace / "method.json").write_text('{"parameters":{"scale":3}}')
    (workspace / "result.json").write_text('{"parameters":{"scale":3},"value":6}')
    resumed = AcceptanceStore(root).begin(pending, "session-a")
    assert resumed == frozen
    assert resumed.snapshot is not None
    assert resumed.snapshot.verify() == ("source_changed:method.json",)
    # Even an explicit second freeze cannot overwrite the first accepted method.
    assert store.freeze(resumed, pending.capture_deferred(), capture_point="completion") == frozen


@pytest.mark.parametrize("missing", ["checks.json", "method.json"])
def test_restore_does_not_need_current_source_or_checklist(tmp_path: Path, missing: str) -> None:
    pending = research_draft(tmp_path / "work")
    store = AcceptanceStore(tmp_path / "state")
    frozen = store.freeze(store.begin(pending, "s"), pending.capture_deferred(),
                          capture_point="completion")
    (pending.root / missing).unlink()
    restored = load_host_baseline(frozen.path, workspace=pending.root, contract="checks.json")
    assert restored == frozen
    assert restored.snapshot is not None
    assert "source_unavailable:" + missing in restored.snapshot.verify()


def test_fresh_cli_process_reads_frozen_baseline_not_matching_current_files(tmp_path: Path) -> None:
    pending = research_draft(tmp_path / "work")
    store = AcceptanceStore(tmp_path / "state")
    frozen = store.freeze(store.begin(pending, "s"), pending.capture_deferred(),
                          capture_point="tool_boundary")
    (pending.root / "method.json").write_text('{"parameters":{"scale":3}}')
    (pending.root / "result.json").write_text('{"parameters":{"scale":3},"value":6}')
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in store.root.iterdir()}
    process = subprocess.run([
        sys.executable, "-m", "xdsh.ops.verify", "--workspace", str(pending.root),
        "--contract", "checks.json", "--profile", "research", "--baseline", str(frozen.path),
    ], cwd=tmp_path, capture_output=True, text=True, timeout=10, check=False)
    assert process.returncode == 1 and not process.stderr
    result = json.loads(process.stdout)
    assert result["baseline_id"] == frozen.baseline_id
    assert result["baseline_scope"] == "host_frozen"
    assert result["issues"] == ["source_changed:method.json"]
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in store.root.iterdir()} == before


def test_draft_preflight_does_not_freeze_and_cannot_claim_final_success(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    pending = research_draft(tmp_path / "work")
    store = AcceptanceStore(tmp_path / "state")
    draft = store.begin(pending, "s")
    (pending.root / "result.json").write_text('{"parameters":{"scale":2},"value":4}')
    args = ["--workspace", str(pending.root), "--contract", "checks.json",
            "--profile", "research", "--baseline", str(draft.path)]
    assert main([*args, "--preflight"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["baseline_scope"] == "host_draft"
    assert report["checks_passed"] is None and report["baseline_id"] is None
    assert store.load(pending.root, "checks.json").snapshot is None
    assert main(args) == 2
    assert json.loads(capsys.readouterr().out)["error"] == "host_baseline_not_frozen"
    frozen = store.freeze(draft, pending.capture_deferred(), capture_point="tool_boundary")
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["checks_passed"] is True
    assert report["baseline_id"] == frozen.baseline_id
    assert report["scientific_validity"] == "not_assessed"


def test_bound_preflight_checks_immutable_sources_without_requiring_future_outputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    pending = research_draft(tmp_path / "work")
    store = AcceptanceStore(tmp_path / "state")
    frozen = store.freeze(store.begin(pending, "s"), pending.capture_deferred(),
                          capture_point="tool_boundary")
    args = ["--workspace", str(pending.root), "--contract", "checks.json", "--profile", "research",
            "--baseline", str(frozen.path), "--preflight"]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["declaration_valid"] is True and result["checks_passed"] is None
    assert not (pending.root / "result.json").exists()
    (pending.root / "method.json").write_text('{"parameters":{"scale":3}}')
    assert main(args) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["declaration_valid"] is False and result["checks_passed"] is None
    assert result["issues"] == ["source_changed:method.json"]


@pytest.mark.parametrize("damage", ["missing_record", "missing_claim", "corrupt", "checksum"])
def test_damaged_authority_is_not_recreated_or_replaced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], damage: str,
) -> None:
    pending = research_draft(tmp_path / "work")
    store = AcceptanceStore(tmp_path / "state")
    frozen = store.freeze(store.begin(pending, "s"), pending.capture_deferred(),
                          capture_point="tool_boundary")
    if damage == "missing_record":
        frozen.path.unlink()
    elif damage == "missing_claim":
        frozen.path.with_suffix(".claim").unlink()
    elif damage == "corrupt":
        frozen.path.write_text("DO_NOT_ECHO_PRIVATE_CONTENT")
    else:
        record = json.loads(frozen.path.read_text())
        record["payload"]["snapshot"] = None
        frozen.path.write_text(json.dumps(record))
    before = {p.name: p.read_bytes() for p in store.root.iterdir()}
    with pytest.raises(AcceptanceError):
        AcceptanceStore(store.root).begin(pending, "s")
    assert main(["--workspace", str(pending.root), "--contract", "checks.json",
                 "--profile", "research", "--baseline", str(frozen.path)]) == 2
    output = capsys.readouterr().out
    assert json.loads(output)["error"] == "host_baseline_unavailable"
    assert "DO_NOT_ECHO" not in output
    assert {p.name: p.read_bytes() for p in store.root.iterdir()} == before


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "fifo", "world_readable", "oversize"])
def test_unsafe_record_is_rejected_without_following_or_blocking(tmp_path: Path, kind: str) -> None:
    pending = research_draft(tmp_path / "work")
    store = AcceptanceStore(tmp_path / "state")
    draft = store.begin(pending, "s")
    original = draft.path.read_bytes()
    if kind == "symlink":
        elsewhere = tmp_path / "elsewhere"
        draft.path.rename(elsewhere)
        draft.path.symlink_to(elsewhere)
    elif kind == "hardlink":
        os.link(draft.path, tmp_path / "elsewhere")
    elif kind == "fifo":
        draft.path.unlink()
        os.mkfifo(draft.path, 0o600)
    elif kind == "world_readable":
        draft.path.chmod(0o644)
    else:
        draft.path.write_bytes(b"X" * (64 * 1024 + 1))
    with pytest.raises(AcceptanceError):
        store.load(pending.root, "checks.json")
    with pytest.raises(AcceptanceError):
        store.begin(pending, "s")
    if kind in {"symlink", "hardlink"}:
        assert (tmp_path / "elsewhere").read_bytes() == original


@pytest.mark.parametrize("kind", ["workspace", "workspace_child", "symlink", "public_directory"])
def test_baseline_storage_requires_private_external_directory(tmp_path: Path, kind: str) -> None:
    pending = research_draft(tmp_path / "work")
    root = tmp_path / "state"
    if kind == "workspace":
        root = pending.root
    elif kind == "workspace_child":
        root = pending.root / ".state"
    elif kind == "symlink":
        target = tmp_path / "real-state"
        target.mkdir(mode=0o700)
        root.symlink_to(target, target_is_directory=True)
    else:
        root.mkdir(mode=0o755)
        root.chmod(0o755)
    with pytest.raises(AcceptanceError):
        AcceptanceStore(root).begin(pending, "s")
    assert not list(pending.root.glob("*.claim"))


def test_missing_read_only_baseline_does_not_create_host_state(tmp_path: Path) -> None:
    pending = research_draft(tmp_path / "work")
    store = AcceptanceStore(tmp_path / "state")
    with pytest.raises(AcceptanceError):
        load_host_baseline(store.path_for(pending.root, "checks.json"),
                           workspace=pending.root, contract="checks.json")
    assert not store.root.exists()


def test_valid_near_limit_checklist_survives_persistence_without_schema_expansion(
    tmp_path: Path,
) -> None:
    pending = research_draft(tmp_path / "work")
    path = pending.root / "checks.json"
    spec = json.loads(path.read_text())
    spec["json"][0]["equals"] = {"/notes": ""}
    spec["json"][0]["equals"]["/notes"] = "X" * (8190 - len(PREFIX + json.dumps(spec)))
    path.write_text(json.dumps(spec))
    candidate = pending.capture_deferred()
    store = AcceptanceStore(tmp_path / "state")
    frozen = store.freeze(store.begin(pending, "s"), candidate, capture_point="tool_boundary")
    assert frozen.snapshot is not None
    assert frozen.snapshot.baselines == candidate.baselines
    assert json.loads(frozen.snapshot.rules) == json.loads(candidate.rules)


def test_session_workspace_and_contract_bindings_cannot_be_swapped(tmp_path: Path) -> None:
    pending = research_draft(tmp_path / "work")
    other = research_draft(tmp_path / "other")
    store = AcceptanceStore(tmp_path / "state")
    original = store.begin(pending, "s")
    with pytest.raises(AcceptanceError):
        store.begin(pending, "another-session")
    with pytest.raises(AcceptanceError):
        load_host_baseline(original.path, workspace=other.root, contract="checks.json")
    with pytest.raises(AcceptanceError):
        load_host_baseline(original.path, workspace=pending.root, contract="another.json")
    separate = store.begin(other, "s")
    assert original.path != separate.path
    assert store.load(pending.root, "checks.json") == original
    pending.root.rename(tmp_path / "old-work")
    pending.root.mkdir()
    with pytest.raises(AcceptanceError):
        store.load(pending.root, "checks.json")


def test_concurrent_registration_and_freeze_select_one_immutable_snapshot(tmp_path: Path) -> None:
    pending = research_draft(tmp_path / "work")
    root = tmp_path / "state"
    with ThreadPoolExecutor(max_workers=4) as pool:
        bindings = list(pool.map(lambda _: AcceptanceStore(root).begin(pending, "s"), range(8)))
    assert all(b == bindings[0] for b in bindings)
    first = pending.capture_deferred()
    (pending.root / "method.json").write_text('{"parameters":{"scale":3}}')
    second = pending.capture_deferred()
    with ThreadPoolExecutor(max_workers=4) as pool:
        snapshots = list(pool.map(lambda candidate: AcceptanceStore(root).freeze(
            bindings[0], candidate, capture_point="tool_boundary"), [first, second] * 4))
    assert all(s == snapshots[0] for s in snapshots)
    chosen = snapshots[0].snapshot
    assert chosen is not None and chosen.baselines in (first.baselines, second.baselines)
    assert json.loads(chosen.rules) == json.loads(first.rules)
