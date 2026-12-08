"""Offline paired benchmark planning and structured-record scoring.

No model calls, Telegram login, shell execution, or answer keys are performed
here. A transport adapter must produce independently classified delivery records.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
from pathlib import Path
from typing import Any


def plan(cases: list[dict[str, Any]], repeats: int, seed: int) -> dict[str, Any]:
    if not 1 <= repeats <= 10 or not 1 <= len(cases) <= 1000:
        raise ValueError("invalid case count or repeats")
    ids = [case["id"] for case in cases]
    if len(set(ids)) != len(ids) or any(
        not isinstance(key, str) or not key.isascii() or not key.replace("-", "").isalnum()
        for key in ids
    ):
        raise ValueError("case IDs must be unique safe ASCII identifiers")
    for case in cases:
        if not isinstance(case.get("prompt"), str) or not case["prompt"].strip():
            raise ValueError("nonempty prompt required")
    fingerprint = hashlib.sha256(
        json.dumps(cases, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    rng = random.Random(seed)
    pairs = [(key, repeat) for repeat in range(repeats) for key in ids]
    rng.shuffle(pairs)
    runs = []
    for key, repeat in pairs:
        arms = ["xdsh", "hermes"]
        rng.shuffle(arms)
        for arm in arms:
            runs.append({"id": f"{key}-{repeat}-{arm}", "case": key, "repeat": repeat, "arm": arm})
    return {
        "schema": 1,
        "mode": "offline-plan",
        "seed": seed,
        "cases_sha256": fingerprint,
        "runs": runs,
    }


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError("numeric measurement required")
    if not math.isfinite(value) or value < 0:
        raise ValueError("measurement must be finite and nonnegative")
    return float(value)


def score(schedule: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    """Keep absent results and failures in the denominator; no answer-text heuristics."""
    expected = {run["id"]: run for run in schedule["runs"]}
    if len(expected) != len(schedule["runs"]):
        raise ValueError("duplicate scheduled run")
    indexed = {}
    for record in records:
        key = record["id"]
        if key not in expected or key in indexed:
            raise ValueError("unknown or duplicate record")
        if record["status"] not in {"completed", "failed", "timeout", "unknown"}:
            raise ValueError("invalid terminal status")
        if record.get("correct") is not None and type(record["correct"]) is not bool:
            raise ValueError("correct must be boolean or null")
        _number(record["elapsed_seconds"])
        first = record.get("first_useful_seconds")
        if first is not None and _number(first) > record["elapsed_seconds"]:
            raise ValueError("first useful output after terminal delivery")
        for field in ("input_tokens", "output_tokens"):
            if record.get(field) is not None:
                _number(record[field])
        indexed[key] = record
    arms = {}
    paired: dict[tuple[str, int], dict[str, float]] = {}
    for arm in ("xdsh", "hermes"):
        runs = [run for run in expected.values() if run["arm"] == arm]
        successful = []
        statuses: dict[str, int] = {}
        for run in runs:
            matched = indexed.get(run["id"])
            status = matched["status"] if matched else "not_run"
            statuses[status] = statuses.get(status, 0) + 1
            if matched and status == "completed" and matched.get("correct") is True:
                elapsed = _number(matched["elapsed_seconds"])
                successful.append(elapsed)
                paired.setdefault((run["case"], run["repeat"]), {})[arm] = elapsed
        arms[arm] = {
            "scheduled": len(runs),
            "statuses": statuses,
            "correct": len(successful),
            "correct_fraction_of_scheduled": len(successful) / len(runs) if runs else None,
            "successful_median_seconds": statistics.median(successful) if successful else None,
        }
    ratios = [
        p["hermes"] / p["xdsh"]
        for p in paired.values()
        if len(p) == 2 and p["xdsh"] > 0 and p["hermes"] > 0
    ]
    return {
        "schema": 1,
        "arms": arms,
        "both_correct_pairs": len(ratios),
        "median_paired_hermes_over_xdsh_time": statistics.median(ratios) if ratios else None,
        "complete": len(indexed) == len(expected),
        "warning": "Exploratory paired evaluation; not an official benchmark score.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    planner = commands.add_parser("plan")
    planner.add_argument("cases", type=Path)
    planner.add_argument("--repeats", type=int, default=3)
    planner.add_argument("--seed", type=int, default=8274)
    scorer = commands.add_parser("score")
    scorer.add_argument("schedule", type=Path)
    scorer.add_argument("records", type=Path)
    args = parser.parse_args()
    if args.command == "plan":
        result = plan(json.loads(args.cases.read_text()), args.repeats, args.seed)
    else:
        result = score(json.loads(args.schedule.read_text()), json.loads(args.records.read_text()))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
