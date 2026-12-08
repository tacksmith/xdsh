"""Summarize frozen complete-task records, including failures in every denominator."""
from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Any


def percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    return sorted(values)[max(0, math.ceil(len(values) * quantile) - 1)]


def summarize(manifest: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    expected = {(key, repeat, arm) for key, repeat, arm in manifest["schedule"]}
    observed = {}
    for row in rows:
        key = (row["case"], row["repeat"], row["arm"])
        if key not in expected or key in observed:
            raise ValueError("unexpected or duplicate run")
        observed[key] = row
    result: dict[str, Any] = {"scheduled": len(expected), "recorded": len(observed),
                              "complete": len(expected) == len(observed), "arms": {}}
    for arm in ("rules", "integrated"):
        scheduled = [key for key in expected if key[2] == arm]
        records = [observed[key] for key in scheduled if key in observed]
        times = [float(row["elapsed_seconds"]) for row in records]
        tokens = [sum(row[field] for field in ("input_tokens", "output_tokens", "cache_tokens"))
                  for row in records]
        result["arms"][arm] = {
            "scheduled": len(scheduled), "recorded": len(records),
            "completed": sum(row["status"] == "completed" for row in records),
            "correct": sum(row["correct"] is True for row in records),
            "correct_rate": sum(row["correct"] is True for row in records) / len(scheduled),
            "mean_seconds": statistics.mean(times) if times else None,
            "median_seconds": statistics.median(times) if times else None,
            "p95_seconds": percentile(times, .95),
            "mean_tokens": statistics.mean(tokens) if tokens else None,
            "median_tokens": statistics.median(tokens) if tokens else None,
            "tools": sum(row["tools"] for row in records),
            "tool_errors": sum(row["tool_errors"] for row in records),
        }
    paired = {"both_correct": 0, "rules_only_correct": 0,
              "integrated_only_correct": 0, "neither_correct": 0}
    for key, repeat in {(key, repeat) for key, repeat, _ in expected}:
        pair = [
            row for row in
            (observed.get((key, repeat, arm)) for arm in ("rules", "integrated"))
            if row is not None
        ]
        if len(pair) != 2:
            continue
        a, b = (row["correct"] is True for row in pair)
        label = ("both_correct" if a and b else "rules_only_correct" if a
                 else "integrated_only_correct" if b else "neither_correct")
        paired[label] += 1
    n = paired["rules_only_correct"] + paired["integrated_only_correct"]
    k = min(paired["rules_only_correct"], paired["integrated_only_correct"])
    result["paired"] = paired
    result["paired_correctness_exact_p"] = (
        min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2**n) if n else 1.0
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.root / "manifest.json").read_text())
    rows = [json.loads(line) for line in (args.root / "results.jsonl").read_text().splitlines()]
    print(json.dumps(summarize(manifest, rows), indent=2))


if __name__ == "__main__":
    main()
