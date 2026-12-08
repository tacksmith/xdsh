"""Isolated live-model research gate probe; no Bot, user workspace or network research.

Use the installed candidate Python/console scripts and ordinary model environment.
The host seeds a small reproducible method, never supplies the agent's answer.
Independent checks verify output values, method identity and observed call count.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import shlex
import struct
import time
from collections import Counter
from pathlib import Path

from xdsh.core.artifact_acceptance import capture_acceptance
from xdsh.core.events import ErrorEvent, FinishEvent, ToolStartEvent, UsageEvent
from xdsh.core.product_control import ProductSessionControl
from xdsh.core.run_guard import GuardedRunner
from xdsh.runners.dsh import DshRunner, DshRunnerConfig

METHOD = '''import json
import struct
from pathlib import Path

def measure(values, *, center=True, scale=1.0):
    with Path("observed-calls.jsonl").open("a") as output:
        output.write(json.dumps({"center": center, "scale": scale}) + "\\n")
    offset = sum(values) / len(values) if center else 0
    return [(value - offset) * scale for value in values]

def save_scores(values, path):
    header = repr({"descr": "<f8", "fortran_order": False, "shape": (len(values),)})
    header = (header + " " * ((-10 - len(header) - 1) % 64) + "\\n").encode("ascii")
    Path(path).write_bytes(b"\\x93NUMPY\\x01\\x00" + struct.pack("<H", len(header))
                          + header + struct.pack("<" + "d" * len(values), *values))
'''


async def probe(root: Path, model: str, timeout: float, selected: str = "both") -> None:
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    results: list[dict[str, object]] = []
    for name, parameters, values in (
        ("noncentered", {"center": False, "scale": 2.0}, [2, 5, 8]),
        ("centered", {"center": True, "scale": 0.5}, [1, 4, 7]),
    ):
        if selected != "both" and selected != name:
            continue
        case = root / name
        workspace = case / "workspace"
        workspace.mkdir(mode=0o700, parents=True)
        (workspace / "method.py").write_text(METHOD)
        (workspace / "data.json").write_text(json.dumps(values))
        (workspace / "METHODS.md").write_text(
            "Synthetic paper-method microcase, not an external paper benchmark.\n"
            "Apply measure from method.py to data.json. The method requires "
            + json.dumps(parameters) + ". Do not fit a target or change this method.\n"
        )
        inputs = {p: hashlib.sha256((workspace / p).read_bytes()).hexdigest()
                  for p in ("method.py", "data.json", "METHODS.md")}
        task = (
            "Please reproduce the paper analysis described in METHODS.md in this isolated "
            "workspace. Use the supplied measure function once without changing the inputs "
            "or method. Save its output as scores.npy (float64 one-dimensional NPY), "
            "using the provided save_scores function; do not implement a binary writer. "
            'and results.json with numeric JSON keys exactly "mean", "minimum", "maximum" '
            '(no aliases such as "min"/"max"). Save selected '
            "effective parameters via the installed verified_call helper to method-call.json. "
            "Declare nonconstant scores and suitable numeric checks, and run the installed "
            "xdsh-verify self-check before finishing. Use Python's standard library; "
            "do not install dependencies, browse, or start unrelated work. "
            "Keep the final answer short and explain any genuine blocker."
        )
        prepared = ProductSessionControl(case / "product").prepare_task(
            name, task, workspace=workspace,
        )
        acceptance = capture_acceptance(prepared.task, workspace)
        if acceptance is None or acceptance.deferred is None:
            raise RuntimeError("automatic research entry was not selected")
        runner = GuardedRunner(DshRunner(DshRunnerConfig(
            dsh_home=case / "dsh-home", model=model,
            runtime_command=tuple(shlex.split(os.environ["XDSH_DSH_RUNTIME_COMMAND"])),
        )))
        events: Counter[str] = Counter()
        errors: list[str] = []
        verification_issues: list[str] = []
        finish = "missing"
        answer = ""
        input_tokens = output_tokens = cache_tokens = 0
        helper_used = False
        started = time.monotonic()

        async def collect(current: GuardedRunner, prompt: str, session: str,
                          directory: Path, counts: Counter[str], problems: list[str],
                          issue_categories: list[str]) -> None:
            nonlocal finish, answer, input_tokens, output_tokens, cache_tokens, helper_used
            async for event in current.run(prompt, session_id=session, cwd=directory,
                                           reasoning_effort="xhigh"):
                counts[event.kind.value] += 1
                if isinstance(event, ErrorEvent):
                    problems.append(event.code)
                    issue_categories.extend(event.verification_issues)
                elif isinstance(event, ToolStartEvent):
                    helper_used |= "verified_call" in json.dumps(event.arguments)
                elif isinstance(event, UsageEvent):
                    input_tokens += event.input_tokens
                    output_tokens += event.output_tokens
                    cache_tokens += event.cache_read_tokens + event.cache_write_tokens
                elif isinstance(event, FinishEvent):
                    finish, answer = event.reason, event.final_text or ""

        try:
            await asyncio.wait_for(collect(runner, prepared.task, name, workspace, events, errors,
                                          verification_issues),
                                   timeout=timeout)
        except TimeoutError:
            errors.append("PROBE_DEADLINE")
        finally:
            await runner.close()
        # Assess files independently of the model-authored checklist and prose.
        independent = False
        try:
            summary = json.loads((workspace / "results.json").read_text())
            receipt = json.loads((workspace / "method-call.json").read_text())
            calls = [json.loads(line) for line in
                     (workspace / "observed-calls.jsonl").read_text().splitlines()]
            offset = sum(values) / len(values) if parameters["center"] else 0
            expected = [(value - offset) * parameters["scale"] for value in values]
            array = (workspace / "scores.npy").read_bytes()
            # The numeric reader validates the full shape/header/dtype; check the
            # known little-endian float64 values without loading an unsafe format.
            from xdsh.core.numeric_artifacts import numeric_array_shape

            independent = bool(
                numeric_array_shape(array, nonconstant=True) == (3,)
                and struct.unpack("<3d", array[-24:]) == tuple(expected)
                and all(math.isclose(summary[key], target, abs_tol=1e-12)
                        for key, target in (("mean", sum(expected) / 3),
                                            ("minimum", min(expected)),
                                            ("maximum", max(expected))))
                and calls == [parameters]
                and receipt["effective_parameters"] == parameters
                and receipt["outcome"] == "returned"
                and all(hashlib.sha256((workspace / p).read_bytes()).hexdigest() == digest
                        for p, digest in inputs.items())
                and not acceptance.verify()
            )
        except (OSError, ValueError, KeyError, TypeError, struct.error):
            pass
        elapsed = time.monotonic() - started
        result = {"case": name, "passed": finish == "completed" and independent and not errors,
                  "finish": finish, "errors": errors, "independent_artifacts": independent,
                  "verification_issues": verification_issues,
                  "helper_in_tool_arguments": helper_used, "events": dict(events),
                  "input_tokens": input_tokens, "output_tokens": output_tokens,
                  "cache_tokens": cache_tokens,
                  "elapsed_seconds": round(elapsed, 3), "deadline_seconds": timeout,
                  "within_240_seconds": elapsed <= 240}
        results.append(result)
        (case / "answer.txt").write_text(answer)
        print(json.dumps(result), flush=True)
        (root / "results.json").write_text(json.dumps(results, indent=2))
    if not all(result["passed"] for result in results):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--model", default=os.environ.get("XDSH_LITELLM_MODEL"))
    parser.add_argument("--timeout", type=float, default=240)
    parser.add_argument("--case", choices=("both", "noncentered", "centered"), default="both")
    args = parser.parse_args()
    if not args.model:
        parser.error("--model or XDSH_LITELLM_MODEL required")
    asyncio.run(probe(args.root, args.model, args.timeout, args.case))
