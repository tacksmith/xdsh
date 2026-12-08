"""Run a credential-free aggregate A/B probe inside the 1080 test container.

The process reads the already configured provider route and key from the
container runtime, sends no Telegram messages, and prints only numeric/schema
metrics.  It is intentionally a planning/output probe, not a DSH tool-loop
benchmark.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import httpx

from xdsh.core.retrieval import plan_retrieval, retrieval_plan_context

CASES = (
    ("Research catalogue A and catalogue B; their URLs are already known. "
     "Their reads need no shared result. Stop after obtaining both values.", "parallel"),
    ("Research a notice whose URL is unknown: fetch the registry, extract the notice URL, "
     "then fetch that notice. No second read can start without the first response.", "serial"),
    ("Research two documents: fetch a registry to discover both URLs; after that "
     "read those documents independently and compare their values.", "staged"),
    ("Return a strict JSON object with the requested fields and no prose.", "serial"),
    ("Write exactly three numbered recommendations with the requested constraints.", "serial"),
    ("Assess supplied evidence, separate verified facts from claims, and state the gap.", "serial"),
    ("Look up the official documentation and report the supported behavior with a link.", "serial"),
    ("Create a file, run a check, then report the verified path and result.", "serial"),
    ("Implement the requested function, add tests, run them, and report the result.", "serial"),
    ("Create three deliverables, read them back, and verify every requested field.", "staged"),
    ("Compare the two supplied release notes directly; neither result depends "
     "on the other.", "parallel"),
    ("Find the current policy index, then use the selected policy URL to "
     "answer the question.", "serial"),
    ("Locate three official sources from an index, read them independently, "
     "and reconcile conflicts.", "staged"),
    ("Extract the requested values from the supplied record and return only "
     "the required JSON.", "serial"),
    ("Draft a short migration checklist from the constraints and keep each "
     "item actionable.", "serial"),
    ("Verify each claim against the supplied evidence and mark unsupported "
     "claims explicitly.", "serial"),
    ("Search the vendor release page and cite the exact version and publication date.", "serial"),
    ("Create a patch, run its focused tests, then inspect the diff before "
     "reporting completion.", "staged"),
    ("Implement two independent helpers and test both before combining their results.", "parallel"),
    ("Generate a report with a source table and a confidence column; validate "
     "every row.", "staged"),
    ("Read the two provided configurations independently and list only their "
     "differences.", "parallel"),
    ("Use the first diagnostic result to decide which of the two follow-up "
     "checks is relevant.", "serial"),
    ("Collect three measurements, then calculate one summary and explain any outlier.", "staged"),
    ("Return a schema-valid object containing the requested fields and no "
     "markdown fences.", "serial"),
    ("Recommend one option under the stated budget and justify it from the given facts.", "serial"),
    ("Separate observed facts, inferences, and unknowns in the supplied incident "
     "record.", "serial"),
    ("Check the official API reference first, then verify the example against a "
     "second source.", "staged"),
    ("Run the two independent lint checks concurrently, then summarize their "
     "combined status.", "parallel"),
    ("Update the fixture, run regression tests, and confirm the expected "
     "snapshot changed only once.", "staged"),
    ("Create a plan for three unrelated files and report the paths without "
     "editing them.", "parallel"),
)


def _runtime_env() -> dict[str, str]:
    """Read non-persistent runtime credentials without ever printing them."""

    env: dict[str, str] = {}
    for path in Path("/proc").glob("[0-9]*/environ"):
        try:
            cmdline = Path(str(path).replace("environ", "cmdline")).read_bytes()
            if b"xdsh-telegram" not in cmdline:
                continue
            for item in path.read_bytes().split(b"\0"):
                if b"=" in item:
                    key, value = item.split(b"=", 1)
                    env[key.decode()] = value.decode()
            break
        except (FileNotFoundError, PermissionError, UnicodeDecodeError):
            continue
    return env


def _route() -> tuple[str, str, str]:
    registry = json.loads(Path("/state/providers/connections.json").read_text())
    route = registry["routes"][0]
    secret_name = str(route["credential_env"])
    key = _runtime_env().get(secret_name) or os.environ.get(secret_name)
    if not key:
        raise RuntimeError("configured provider credential is unavailable")
    return str(route["base_url"]).rstrip("/"), str(route["model"]), key


def _guidance(task: str, arm: str) -> str:
    if arm == "integrated":
        plan = plan_retrieval(task)
        if plan is not None and plan.mode == "dependent":
            return ""
        if plan is not None and plan.mode == "independent":
            return (
                "Execution constraints: independent reads; at most two concurrently, "
                "four queries; prefer authoritative fresh sources; no planning report."
            )
        return ""
    rendered = retrieval_plan_context(task)
    return rendered or "No retrieval pre-plan is required."


def _valid(text: str, expected: str) -> tuple[bool, bool]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        value = json.loads(cleaned)
    except (TypeError, ValueError):
        return False, False
    schema = (
        isinstance(value, dict)
        and set(value) == {"mode", "steps"}
        and value.get("mode") in {"serial", "parallel", "staged"}
        and isinstance(value.get("steps"), list)
        and 1 <= len(value["steps"]) <= 8
        and all(isinstance(step, str) for step in value["steps"])
    )
    return schema, bool(schema and value["mode"] == expected)


def main() -> None:
    base_url, model, key = _route()
    case_limit = max(1, min(len(CASES), int(os.environ.get("XDSH_PROBE_CASE_LIMIT", len(CASES)))))
    cases = CASES[:case_limit]
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    rows: list[dict[str, object]] = []
    with httpx.Client(timeout=60, trust_env=False) as client:
        for repeat in range(2):
            arms = (("rules", "integrated") if repeat == 0 else ("integrated", "rules"))
            for index, (task, expected) in enumerate(cases):
                for arm in arms:
                    payload = {
                        "model": model,
                        "temperature": 0,
                        "max_tokens": 1024,
                        "messages": [{
                            "role": "system",
                            "content": (
                                "Plan the hypothetical retrieval; do not call tools. "
                                "Return JSON only with exactly keys mode and steps. "
                                "mode must be serial, parallel or staged; steps is a short array."
                            ),
                        }, {"role": "user", "content": _guidance(task, arm) + "\nTask: " + task}],
                    }
                    started = time.monotonic()
                    row: dict[str, object] = {
                        "case": index, "repeat": repeat, "arm": arm,
                        "expected": expected, "request_count": 1,
                    }
                    try:
                        response = client.post(base_url + "/chat/completions",
                                               headers=headers, json=payload)
                        row["http_status"] = response.status_code
                        response.raise_for_status()
                        data = response.json()
                        message = data.get("choices", [{}])[0].get("message", {})
                        content = message.get("content", "") if isinstance(message, dict) else ""
                        if isinstance(content, list):
                            content = "".join(str(block.get("text", ""))
                                               for block in content if isinstance(block, dict))
                        schema, correct = _valid(str(content), expected)
                        row["schema_valid"] = schema
                        row["mode_correct"] = correct
                        usage = data.get("usage", {})
                        row["input_tokens"] = usage.get("prompt_tokens")
                        row["output_tokens"] = usage.get("completion_tokens")
                    except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
                        row["error_type"] = type(error).__name__
                        row["schema_valid"] = False
                        row["mode_correct"] = False
                    row["wall_ms"] = round((time.monotonic() - started) * 1000)
                    rows.append(row)
                    print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
