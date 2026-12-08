"""Recompute frozen DSH-control results, verify artifacts, export only safe metrics."""

from __future__ import annotations

import argparse
import json
import statistics
import tarfile
from collections import Counter
from pathlib import Path
from typing import Any

from scripts.dsh_product_ab import (
    ARMS,
    REPO,
    case_for,
    digest,
    encode,
    grade,
    runtime_inventory,
    summarize,
    validate_rows,
    write_json,
)


def verify_archive(archive: Path, expected: dict[str, str]) -> bool:
    """Read only; never extract an untrusted archive into a filesystem."""
    with tarfile.open(archive, "r:gz") as handle:
        found: dict[str, str] = {}
        for member in handle.getmembers():
            if member.isfile() and member.name in expected:
                if member.name in found or member.size > 4_000_000:
                    return False
                stream = handle.extractfile(member)
                if stream is None:
                    return False
                found[member.name] = digest(stream.read())
        return found == expected


def reanalyse(root: Path) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    manifest = json.loads((root / "manifest.json").read_text())
    rows = [json.loads(line) for line in (root / "results.jsonl").read_text().splitlines()]
    validate_rows(rows, manifest)
    source_valid = all(
        (REPO / name).is_file() and digest((REPO / name).read_bytes()) == sha
        for name, sha in manifest["source_hashes"].items()
    )
    checks_equal = True
    for row in rows:
        folder = root / row["id"]
        saved = json.loads((folder / "result.json").read_text())
        if saved != row:
            raise ValueError("row differs from its per-run retained result")
        actual_checks = grade(
            case_for(row["family"], row["variant"]),
            folder / "workspace",
            (folder / "answer.txt").read_text(),
        )
        checks_equal = checks_equal and actual_checks == row["checks"]
        if row["correct"] != (row["status"] == "completed" and all(row["checks"].values())):
            raise ValueError("acceptance verdict inconsistent with terminal status/checks")
    archive_valid = verify_archive(root / "source-snapshot.tgz", manifest["source_hashes"])
    runtime_valid = runtime_inventory(manifest["runtime_command"]) == manifest["runtime_inventory"]
    summary = summarize(rows, manifest)
    for arm in ARMS:
        group = [row for row in rows if row["arm"] == arm]
        summary["arms"][arm].update(
            mean_total_tokens=statistics.mean(row["total_tokens"] for row in group),
            median_first_text_seconds=statistics.median(
                row["first_text_seconds"] for row in group if "first_text_seconds" in row
            ),
            median_cold_start_seconds=statistics.median(
                row["cold_start_seconds"] for row in group if "cold_start_seconds" in row
            ),
            tool_calls_total=sum(row["tools"] for row in group),
            failed_checks=dict(
                Counter(key for row in group for key, passed in row["checks"].items() if not passed)
            ),
        )
    summary["verification"] = {
        "frozen_source_unchanged": source_valid,
        "frozen_archive_matches": archive_valid,
        "runtime_inventory_unchanged": runtime_valid,
        "all_artifact_checks_reproduced": checks_equal,
        "exact_schedule_and_denominator": True,
    }
    if not all(summary["verification"].values()):
        raise ValueError("frozen experiment integrity or repeated grading verification failed")
    summary["mechanisms"] = json.loads((root / "mechanisms/report.json").read_text())
    # Ledger files and native session contents are private. Aggregate observations only.
    traces = {}
    for arm in ARMS:
        tool_names: Counter[str] = Counter()
        native_notification_methods: Counter[str] = Counter()
        for row in [x for x in rows if x["arm"] == arm]:
            folder = root / row["id"]
            for line in (folder / "normalized-events.jsonl").read_text().splitlines():
                event = json.loads(line)
                if event["kind"] == "tool_start":
                    tool_names[event["name"]] += 1
            for line in (folder / "notifications.jsonl").read_text().splitlines():
                notification = json.loads(line)
                native_notification_methods[str(notification["method"])] += 1
        traces[arm] = {
            "tool_names": dict(tool_names),
            "native_notification_methods": dict(native_notification_methods),
        }
    summary["trace_counts"] = traces
    summary["artifact_hashes"] = {
        name: digest((root / name).read_bytes())
        for name in (
            "manifest.json",
            "results.jsonl",
            "source-snapshot.tgz",
            "mechanisms/report.json",
        )
    }
    safe_manifest = {
        k: manifest[k]
        for k in (
            "scope",
            "created_at",
            "pilot_excluded_from_main",
            "seed",
            "variants",
            "model",
            "reasoning",
            "max_tokens",
            "timeout_seconds",
            "source_hashes",
            "runtime_inventory",
            "schedule",
            "fixtures",
        )
    }
    safe_manifest["runtime_entry"] = "@deepseek-ai/dsh-sdk-jsonrpc-demo/lib/packaged-bin.js"
    safe_manifest["credentials"] = "environment-only; excluded from exported artifacts"
    safe_manifest["sampling"] = "identical runtime/provider defaults; no LLM seed specified"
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
