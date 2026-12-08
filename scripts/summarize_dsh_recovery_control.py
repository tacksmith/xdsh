"""Audit retained recovery-study rows and export credential-free measurements.

The execution protocol is frozen separately. This postprocessor does not call
models, repair answers, or reinterpret failed first attempts as successes.
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path
from typing import Any

from scripts.dsh_product_ab import REPO, digest, encode, runtime_inventory, write_json
from scripts.dsh_recovery_ab import ARMS, MODES, case_for, grade, native_log_texts, summarize
from scripts.summarize_dsh_product_control import verify_archive
from xdsh.core.delivery import _partial


def verify_stage(folder: Path, row: dict[str, Any]) -> None:
    """Recount normalized usage/tools independently of the live Recorder."""
    if json.loads((folder / "result.json").read_text()) != row:
        raise ValueError("stage row differs from retained result")
    text = (folder / "answer.txt").read_text()
    if len(text) != row["observed_text_chars"]:
        raise ValueError("observed text length mismatch")
    events = [json.loads(s) for s in (folder / "normalized-events.jsonl").read_text().splitlines()]
    counters = dict(input_tokens=0, output_tokens=0, cache_tokens=0, tools=0, tool_errors=0)
    for event in events:
        if event["kind"] == "usage":
            counters["input_tokens"] += event["input_tokens"]
            counters["output_tokens"] += event["output_tokens"]
            counters["cache_tokens"] += event["cache_read_tokens"] + event["cache_write_tokens"]
        elif event["kind"] == "tool_start":
            counters["tools"] += 1
        elif event["kind"] == "tool_result":
            counters["tool_errors"] += int(event["is_error"])
    if any(row[k] != v for k, v in counters.items()):
        raise ValueError("stage counters differ from event recount")
    if row["total_tokens"] != sum(
        counters[k] for k in ("input_tokens", "output_tokens", "cache_tokens")
    ):
        raise ValueError("stage token total mismatch")


def verify_row(root: Path, row: dict[str, Any]) -> dict[str, Any]:
    """Verify final artifacts and stage-one snapshots; keep worker failures."""
    folder = root / row["id"]
    if json.loads((folder / "result.json").read_text()) != row:
        raise ValueError("trajectory differs from retained result")
    if "worker_failure" in row:
        if row["final_success"]:
            raise ValueError("worker failure cannot pass")
        return {"worker_failure": True}
    case = case_for(row["family"], row["variant"], row["mode"])
    checks = grade(case, folder / "workspace", row["initial_checkpoint_sha256"])
    if checks != row["final_checks"]:
        raise ValueError("final artifact grading differs")
    checkpoint = folder / "stage1-artifacts/checkpoint.json"
    initial_sha = digest(checkpoint.read_bytes()) if checkpoint.exists() else None
    if initial_sha != row["initial_checkpoint_sha256"]:
        raise ValueError("stage-one checkpoint hash differs")
    if checkpoint.exists():
        value = json.loads(checkpoint.read_text())
        valid = encode(value) == encode(
            {
                "task_id": case.task_id,
                "value": case.first_value,
                "processed": ["source-a.json"],
            }
        )
        if valid != row["stage_one_checks"]["checkpoint"]:
            raise ValueError("stage-one checkpoint grading differs")
    receipts = folder / "stage1-artifacts/receipts.jsonl"
    if receipts.exists():
        records = [json.loads(s) for s in receipts.read_text().splitlines() if s]
        if (records == [{"task_id": case.task_id, "stage": 1}]) != row["stage_one_checks"][
            "one_receipt"
        ]:
            raise ValueError("stage-one receipt grading differs")
    first, continuation, *assisted = row["stages"]
    labels = ["stage1", "continue", *(["assisted"] if assisted else [])]
    for label, stage in zip(labels, row["stages"], strict=True):
        verify_stage(folder / label, stage)
    eligible = (
        all(row["stage_one_checks"].values())
        and row["stage_two_absent_at_boundary"]
        and (
            bool(first.get("cancel_requested")) and first["status"] == "cancelled"
            if row["mode"] == "cancel"
            else first["status"] == "completed"
        )
    )
    direct = (
        eligible
        and continuation["status"] == "completed"
        and all(row["first_resume_checks"].values())
    )
    final = eligible and row["stages"][-1]["status"] == "completed" and all(checks.values())
    if (eligible, direct, final) != (
        row["eligible"],
        row["first_resume_success"],
        row["final_success"],
    ):
        raise ValueError("eligibility or acceptance formula differs")
    if row["assistance_attempted"] != bool(assisted) or row["recovery_requests"] != 1 + len(
        assisted
    ):
        raise ValueError("assistance count mismatch")
    extra_chars = len((folder / "assisted/task.txt").read_text()) if assisted else 0
    if extra_chars != row["extra_task_chars"]:
        raise ValueError("extra task characters mismatch")
    for key in ("total_tokens", "tools", "tool_errors"):
        if row[key] != sum(s[key] for s in row["stages"]):
            raise ValueError(f"trajectory {key} sum differs")
    if row["resume_tokens"] != sum(s["total_tokens"] for s in row["stages"][1:]):
        raise ValueError("resume token total differs")
    result: dict[str, Any] = {"worker_failure": False, "artifacts_regraded": True}
    # Check only the original session, not an assisted session that could
    # quote the marker later. This observation is after final runtime close.
    initial_journals = [
        p for p in (folder / "dsh-home").rglob("session.jsonl") if p.parent.name == "original"
    ]
    result["original_journal_marker_after_final_close"] = any(
        "CHECKPOINT_READY" in native_log_texts(path.parent) for path in initial_journals
    )
    if row["arm"] == "product":
        observed = (folder / "stage1/answer.txt").read_text()
        transformed = _partial(observed)
        # Source-based reconstruction of the write transform, not a retained
        # snapshot of the earlier ledger (which later continuations update).
        exact = transformed == observed
        if exact != row["preservation"]["product_partial_exact"]:
            raise ValueError("ledger equality observation differs from frozen write transform")
        result["ledger_transform"] = (
            "verbatim"
            if exact
            else "outer_whitespace_only"
            if transformed == observed.strip()
            else "other_sanitization"
        )
    return result


def paired_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for mode in MODES:
        units: dict[tuple[str, int], dict[str, Any]] = {}
        for row in rows:
            if row["mode"] == mode:
                units.setdefault((row["family"], row["variant"]), {})[row["arm"]] = row
        pairs = [unit for unit in units.values() if set(unit) == set(ARMS)]
        usable = [
            unit
            for unit in pairs
            if all(
                unit[a].get("final_success") and unit[a].get("resume_seconds", 0) > 0 for a in ARMS
            )
        ]
        output[mode] = {"pairs": len(pairs), "both_completed_pairs": len(usable)}
        for key in ("resume_seconds", "resume_tokens"):
            ratios = [
                unit["product"][key] / unit["native"][key]
                for unit in usable
                if unit["native"][key] > 0
            ]
            output[mode][f"median_paired_{key}_ratio"] = (
                statistics.median(ratios) if ratios else None
            )
    return output


def reanalyse(root: Path) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    manifest = json.loads((root / "manifest.json").read_text())
    rows = [json.loads(s) for s in (root / "results.jsonl").read_text().splitlines()]
    summary = summarize(rows, manifest)
    audits = {}
    for item, row in zip(manifest["schedule"], rows, strict=True):
        if any(row[k] != v for k, v in item.items()):
            raise ValueError("row identity differs from scheduled assignment")
        case = case_for(item["family"], item["variant"], item["mode"])
        if manifest["cases"][item["id"]] != {
            "prompt_sha256": digest(case.prompt.encode()),
            "input_hashes": {k: digest(v.encode()) for k, v in case.fixtures.items()},
        }:
            raise ValueError("frozen fixture or prompt mismatch")
        audits[row["id"]] = verify_row(root, row)
    verification = {
        "frozen_source_unchanged": all(
            (REPO / name).is_file() and digest((REPO / name).read_bytes()) == sha
            for name, sha in manifest["source_hashes"].items()
        ),
        "frozen_archive_matches": verify_archive(
            root / "source-snapshot.tgz", manifest["source_hashes"]
        ),
        "runtime_inventory_unchanged": runtime_inventory(manifest["runtime_command"])
        == manifest["runtime_inventory"],
        "exact_schedule_and_denominator": True,
        "available_final_artifacts_and_counters_reproduced": True,
    }
    if not all(verification.values()):
        raise ValueError("frozen study integrity failure")
    summary["verification"] = verification
    summary["paired"] = paired_metrics(rows)
    summary["artifact_audits"] = audits
    summary["measurement_limits"] = [
        "First-resume checks and boundary preservation flags are retained observations; "
        "final files cannot reconstruct every intermediate state.",
        "Ledger text sanitization is source-recomputed; the earlier ledger text snapshot "
        "was overwritten by later checkpoints.",
        "Additional recovery requests/characters are scripted proxies, not measured human effort.",
        "Paired ratios condition on both arms finally completing; all failures remain "
        "in count denominators.",
        "A final single receipt does not rule out recomputation, idempotent rewrites, "
        "or temporary duplicate operations later undone.",
    ]
    for mode in MODES:
        for arm in ARMS:
            key = f"{mode}-{arm}"
            if key not in summary["groups"]:
                continue
            group = [r for r in rows if (r["mode"], r["arm"]) == (mode, arm)]
            summary["groups"][key].update(
                native_marker_retained=sum(
                    r.get("preservation", {}).get("native_log_contains_observed_marker") is True
                    for r in group
                ),
                native_marker_observed=sum(
                    r.get("preservation", {}).get("native_log_contains_observed_marker") is not None
                    for r in group
                ),
                runtime_session_collisions=sum(
                    "DSH_SESSION_ID_COLLISION" in s["error_codes"]
                    for r in group
                    for s in r.get("stages", [])
                ),
                original_journal_marker_after_final_close=sum(
                    audits[r["id"]].get("original_journal_marker_after_final_close") is True
                    for r in group
                ),
                product_ledger_verbatim=sum(
                    audits[r["id"]].get("ledger_transform") == "verbatim" for r in group
                ),
                product_ledger_outer_whitespace_only=sum(
                    audits[r["id"]].get("ledger_transform") == "outer_whitespace_only"
                    for r in group
                ),
                product_ledger_other_sanitization=sum(
                    audits[r["id"]].get("ledger_transform") == "other_sanitization" for r in group
                ),
                max_resume_seconds=max((r.get("resume_seconds", 0) for r in group), default=0),
            )
    summary["artifact_hashes"] = {
        name: digest((root / name).read_bytes())
        for name in ("manifest.json", "results.jsonl", "source-snapshot.tgz", "integrity.json")
    }
    safe_manifest = {
        k: manifest[k]
        for k in (
            "created_at",
            "pilot",
            "model",
            "reasoning",
            "max_tokens",
            "seed",
            "timeout_seconds",
            "runtime_inventory",
            "source_hashes",
            "schedule",
            "cases",
        )
    }
    safe_manifest.update(
        runtime_entry="@deepseek-ai/dsh-sdk-jsonrpc-demo/lib/packaged-bin.js",
        credentials="environment-only; excluded from exports",
        pilot_trajectories_excluded=6,
        invalidated_batch=(
            "dsh-recovery-control-20261007-main; native warm lifecycle measurement defect; "
            "all rows excluded and retained privately"
        ),
        sampling="identical runtime/provider defaults; no LLM seed specified",
    )
    return summary, rows, safe_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--export-prefix", type=Path)
    args = parser.parse_args()
    summary, rows, manifest = reanalyse(args.root.resolve())
    if args.export_prefix:
        prefix = args.export_prefix.resolve()
        if prefix.parent != REPO / "docs/research":
            parser.error("safe exports must be in docs/research")
        for suffix, value in (("summary", summary), ("results", rows), ("manifest", manifest)):
            write_json(prefix.with_name(prefix.name + "-" + suffix + ".json"), value)
    print(encode(summary))


if __name__ == "__main__":
    main()
