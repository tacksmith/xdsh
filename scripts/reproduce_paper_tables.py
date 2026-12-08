"""Recompute paper tables offline using only Python's standard library.

No SDK imports, provider requests, model execution, credentials, or Bot state.
This checks retained observations and arithmetic, not the truth of every answer.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
from pathlib import Path, PurePosixPath
from typing import Any

PRODUCT = "dsh-product-control-20261007"
RECOVERY = "dsh-recovery-control-20261007"
HISTORICAL = "full-task-ab-20260919"


def load(root: Path, stem: str, suffix: str) -> Any:
    return json.loads((root / "docs/research" / f"{stem}-{suffix}.json").read_text())


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def check_equal(actual: Any, expected: Any, label: str) -> None:
    """Compare an independently calculated subset with a retained summary."""
    if isinstance(actual, dict):
        require(isinstance(expected, dict), f"invalid summary object: {label}")
        for key, value in actual.items():
            require(key in expected, f"missing summary field: {label}.{key}")
            check_equal(value, expected[key], f"{label}.{key}")
    elif isinstance(actual, list):
        require(isinstance(expected, list) and len(actual) == len(expected), label)
        for index, (value, old) in enumerate(zip(actual, expected, strict=True)):
            check_equal(value, old, f"{label}[{index}]")
    elif type(actual) in (int, float):
        require(type(expected) in (int, float), f"non-numeric summary field: {label}")
        require(math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-10), label)
    else:
        require(actual == expected and type(actual) is type(expected), label)


def validate_schedule(rows: list[dict[str, Any]], schedule: list[dict[str, Any]]) -> None:
    require(len(rows) == len(schedule), "incomplete denominator")
    require(len({row["id"] for row in rows}) == len(rows), "duplicate result")
    require(len({item["id"] for item in schedule}) == len(schedule), "duplicate schedule")
    for row, item in zip(rows, schedule, strict=True):
        require(all(row.get(k) == v for k, v in item.items()), "reordered or unplanned result")


def validate_measurements(row: dict[str, Any]) -> None:
    for key in ("input_tokens", "output_tokens", "cache_tokens", "tools", "tool_errors"):
        value = row[key]
        require(type(value) is int and value >= 0, f"invalid {key}")
    duration = row["elapsed_seconds"]
    require(
        type(duration) in (int, float) and math.isfinite(duration) and duration >= 0,
        "invalid elapsed_seconds",
    )
    require(row["tool_errors"] <= row["tools"], "more errors than tool calls")
    if "total_tokens" in row:
        require(row["total_tokens"] == tokens(row), "inconsistent token total")


def tokens(row: dict[str, Any]) -> int:
    return int(row["input_tokens"] + row["output_tokens"] + row["cache_tokens"])


def basic_metrics(group: list[dict[str, Any]]) -> dict[str, Any]:
    times = sorted(row["elapsed_seconds"] for row in group)
    return {
        "runs": len(group),
        "runtime_completed": sum(row["status"] == "completed" for row in group),
        "accepted": sum(row["correct"] for row in group),
        "median_seconds": statistics.median(times),
        "mean_seconds": statistics.mean(times),
        "p95_seconds_nearest_rank": times[math.ceil(.95 * len(times)) - 1],
        "maximum_seconds": max(times),
        "mean_total_tokens": statistics.mean(tokens(row) for row in group),
        "median_total_tokens": statistics.median(tokens(row) for row in group),
        "tool_calls_total": sum(row["tools"] for row in group),
        "tool_errors": sum(row["tool_errors"] for row in group),
    }


def historical_tables(root: Path) -> dict[str, Any]:
    data = load(root, HISTORICAL, "results")
    manifest = load(root, HISTORICAL, "manifest")
    rows = data["rows"]
    expected = [tuple(item) for item in manifest["schedule"]]
    observed = [(row["case"], row["repeat"], row["arm"]) for row in rows]
    require(len(rows) == 40 and len(set(expected)) == 40, "historical denominator")
    require(observed == expected, "historical schedule mismatch")
    for row in rows:
        validate_measurements(row)
        require(
            row["correct"] is (row["status"] == "completed" and all(row["checks"].values())),
            "historical raw verdict inconsistent",
        )
    arms = {}
    for arm in ("rules", "integrated"):
        group = [row for row in rows if row["arm"] == arm]
        arms[arm] = basic_metrics(group)
        arms[arm]["median_first_text_seconds"] = statistics.median(
            row["first_text_seconds"] for row in group
        )
        arms[arm]["median_output_tokens"] = statistics.median(row["output_tokens"] for row in group)
        arms[arm]["prompt_exposed"] = basic_metrics(
            [row for row in group if row["case"] in {"independent", "deliverables"}]
        )
    return {
        "runs": len(rows), "arms": arms,
        "adjudication": data["adjudication"],
        "adjudication_applied_to_raw_tables": False,
        "historical_source_and_model_snapshot": "unknown; not reconstructed",
    }


def paired_contrast(
    rows: list[dict[str, Any]], arm: str, metric: str, ratio: bool,
) -> dict[str, Any]:
    paired: dict[tuple[str, int], dict[str, Any]] = {}
    for row in rows:
        paired.setdefault((row["family"], row["variant"]), {})[row["arm"]] = row
    clusters: dict[str, list[float]] = {}
    for (family, _variant), pair in paired.items():
        a, b = pair["native"], pair[arm]
        if metric == "total_tokens" and (a["usage_steps"] == 0 or b["usage_steps"] == 0):
            continue
        first, second = float(a[metric]), float(b[metric])
        if ratio and first <= 0:
            continue
        clusters.setdefault(family, []).append(second / first if ratio else second - first)
    reducer = statistics.median if ratio else statistics.mean
    values = [v for group in clusters.values() for v in group]
    require(bool(values), "no usable pairs")
    names = sorted(clusters)
    rng = random.Random(20261007)
    distribution = sorted(
        reducer([v for name in rng.choices(names, k=len(names)) for v in clusters[name]])
        for _ in range(5000)
    )
    return {
        "pairs": len(values), "task_family_clusters": len(names),
        "estimate": reducer(values),
        "cluster_bootstrap_95ci": [distribution[124], distribution[4874]],
        "statistic": "median_paired_ratio" if ratio else "mean_paired_difference",
    }


def product_tables(root: Path) -> dict[str, Any]:
    rows = load(root, PRODUCT, "results")
    manifest, retained = load(root, PRODUCT, "manifest"), load(root, PRODUCT, "summary")
    validate_schedule(rows, manifest["schedule"])
    require(len(rows) == 108, "product denominator")
    for row in rows:
        validate_measurements(row)
        require(row["correct"] is (
            row["status"] == "completed" and all(row["checks"].values())
        ), "product verdict inconsistent")
    arms = {}
    for arm in ("native", "adapter", "product"):
        group = [row for row in rows if row["arm"] == arm]
        require(len(group) == 36, "product arm denominator")
        require(all(row["usage_steps"] > 0 for row in group), "unobserved product usage")
        arms[arm] = basic_metrics(group)
        check_equal(
            {k: v for k, v in arms[arm].items() if k not in {"mean_seconds", "maximum_seconds"}},
            retained["arms"][arm], f"product.{arm}",
        )
    contrasts = {
        arm: {
            name: paired_contrast(rows, arm, field, ratio)
            for name, field, ratio in (
                ("acceptance_difference", "correct", False),
                ("elapsed_ratio", "elapsed_seconds", True),
                ("tokens_ratio", "total_tokens", True),
            )
        } for arm in ("adapter", "product")
    }
    check_equal(contrasts, retained["contrasts_vs_native"], "product.contrasts")
    return {"runs": len(rows), "arms": arms, "contrasts_vs_native": contrasts,
            "failures": [row["id"] for row in rows if not row["correct"]]}


def recovery_tables(root: Path) -> dict[str, Any]:
    rows = load(root, RECOVERY, "results")
    manifest, retained = load(root, RECOVERY, "manifest"), load(root, RECOVERY, "summary")
    validate_schedule(rows, manifest["schedule"])
    require(len(rows) == 36, "recovery denominator")
    for row in rows:
        for stage in row["stages"]:
            validate_measurements(stage)
        for key in ("total_tokens", "tools", "tool_errors"):
            require(row[key] == sum(stage[key] for stage in row["stages"]), f"stage sum: {key}")
        require(row["resume_tokens"] == sum(s["total_tokens"] for s in row["stages"][1:]),
                "resume token sum")
        require(row["final_success"] is (row["eligible"] and all(row["final_checks"].values())),
                "recovery final verdict")
    groups = {}
    paired = {}
    for mode in ("warm", "restart", "cancel"):
        pairs: dict[tuple[str, int], dict[str, Any]] = {}
        for arm in ("native", "product"):
            group = [row for row in rows if (row["mode"], row["arm"]) == (mode, arm)]
            require(len(group) == 6, "recovery group denominator")
            for row in group:
                pairs.setdefault((row["family"], row["variant"]), {})[arm] = row
            groups[f"{mode}-{arm}"] = {
                "n": len(group),
                "eligible": sum(row["eligible"] for row in group),
                "first_resume_success": sum(row["first_resume_success"] for row in group),
                "final_success": sum(row["final_success"] for row in group),
                "assistance": sum(row["assistance_attempted"] for row in group),
                "checkpoint_survives": sum(
                    row["preservation"]["checkpoint_survives"] for row in group
                ),
                "recovery_requests": sum(row["recovery_requests"] for row in group),
                "extra_task_chars": sum(row["extra_task_chars"] for row in group),
                "median_resume_seconds": statistics.median(row["resume_seconds"] for row in group),
                "median_resume_tokens": statistics.median(row["resume_tokens"] for row in group),
                "max_resume_seconds": max(row["resume_seconds"] for row in group),
            }
        require(all(set(pair) == {"native", "product"} for pair in pairs.values()), "missing arm")
        usable = [pair for pair in pairs.values() if all(
            row["final_success"] and row["resume_seconds"] > 0 for row in pair.values()
        )]
        paired[mode] = {"pairs": len(pairs), "both_completed_pairs": len(usable)}
        for metric in ("resume_seconds", "resume_tokens"):
            ratios = [pair["product"][metric] / pair["native"][metric] for pair in usable
                      if pair["native"][metric] > 0]
            paired[mode][f"median_paired_{metric}_ratio"] = statistics.median(ratios)
    check_equal(groups, retained["groups"], "recovery.groups")
    check_equal(paired, retained["paired"], "recovery.paired")
    failures = [row["id"] for row in rows if not row["final_success"]]
    check_equal(failures, retained["failures"], "recovery.failures")
    return {"runs": len(rows), "stage_calls": sum(len(row["stages"]) for row in rows),
            "groups": groups, "paired": paired, "failures": failures}


def reproduce(root: Path) -> dict[str, Any]:
    """Return independently recomputed descriptive tables, or reject a mismatch."""
    return {
        "scope": "offline_arithmetic_and_retained_row_consistency_not_model_reexecution",
        "historical": historical_tables(root),
        "product": product_tables(root),
        "recovery": recovery_tables(root),
        "network_requests": 0,
        "independent_research_replication": False,
    }


def verify_bundle_manifest(root: Path) -> int:
    """Check candidate bytes, not authorship/authenticity of an untrusted manifest."""
    manifest_path = root / "MANIFEST.json"
    require(not manifest_path.is_symlink(), "manifest cannot be a symlink")
    manifest = json.loads(manifest_path.read_text())
    files = manifest["files_sha256"]
    require(isinstance(files, dict) and 0 < len(files) <= 2000, "manifest file limit")
    for name, expected in files.items():
        path = PurePosixPath(name)
        require(name == str(path) and not path.is_absolute() and ".." not in path.parts,
                "unsafe manifest path")
        require("\\" not in name and "\x00" not in name, "unsafe manifest path")
        local = root
        for part in path.parts:
            local /= part
            require(not local.is_symlink(), "manifest input cannot be a symlink")
        require(local.is_file() and local.stat().st_size <= 4_000_000, "manifest input size")
        require(hashlib.sha256(local.read_bytes()).hexdigest() == expected,
                f"bundle checksum mismatch: {name}")
    return len(files)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--verify-manifest", action="store_true")
    args = parser.parse_args()
    try:
        if args.verify_manifest:
            verify_bundle_manifest(args.root)
        result = reproduce(args.root)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        parser.exit(1, f"offline verification failed ({type(exc).__name__}): {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
