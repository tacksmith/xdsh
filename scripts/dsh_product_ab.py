"""Isolated native DSH / DshRunner / XDSH product comparison (not Telegram).

Use the same official SDK/runtime, provider settings and frozen task inputs.
Only XDSH's normal policies, built-in Skills and product preparation differ.
Never import a Bot configuration or connect to another host. Every model run
has a new workspace, DSH_HOME, session and owned subprocess group.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import importlib.metadata
import importlib.util
import itertools
import json
import math
import os
import platform
import random
import shlex
import signal
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from xdsh.core.decision_router import DecisionRouter
from xdsh.core.events import (
    ErrorEvent,
    FinishEvent,
    RunnerEventT,
    RuntimeEvent,
    TextEvent,
    ToolResultEvent,
    ToolStartEvent,
    UsageEvent,
)
from xdsh.core.product_control import ProductSessionControl, TurnUsage
from xdsh.core.run_guard import GuardedRunner
from xdsh.ops.bootstrap import parse_env_file
from xdsh.runners.dsh import DshRunner, DshRunnerConfig
from xdsh.runners.dsh_events import DshEventNormalizer
from xdsh.runners.sdk import Harness, HarnessLaunch, HarnessRunResult, create_official_harness

REPO = Path(__file__).resolve().parents[1]
SEED = 20261007
ARMS = ("native", "adapter", "product")
FAMILIES = (
    "independent",
    "dependent",
    "aggregate",
    "strict-json",
    "recommendation",
    "evidence",
    "documentation",
    "file-hash",
    "code",
    "deliverables",
    "method-audit",
    "missing-data",
)
SYSTEM = (
    "You are a software engineering agent. Execute tasks and report verified results concisely."
)
PREFIX = (
    "Use only the supplied local, synthetic source snapshots; no network or external data. "
    "Do the work in the current directory, preserve every input file unchanged, "
    "and verify your saved output. "
)


def encode(value: Any) -> str:
    def paths(item: Any) -> str:
        if isinstance(item, Path):
            return str(item)
        raise TypeError("unsupported experiment JSON value")

    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=paths
    )


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value: Any) -> None:
    """Write generated experiment artifacts; never edit product source/config."""
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(encode(value) + "\n", encoding="utf-8")
    temporary.replace(path)


@dataclass(frozen=True)
class Case:
    family: str
    variant: int
    prompt: str
    fixtures: dict[str, str]
    expected: Any


def case_for(family: str, variant: int) -> Case:
    """Oracles stay in this host evaluator, not the model's workspace/prompt."""
    if family not in FAMILIES or variant < 0:
        raise ValueError("unknown task family or variant")
    rng = random.Random(SEED + variant * 101)
    a, b = rng.sample(range(43, 190), 2)
    comparison = {"cheaper": "a" if a < b else "b", "difference": abs(a - b), "currency": "CNY"}
    fixtures: dict[str, Any]
    expected: Any
    if family in {"independent", "deliverables"}:
        fixtures = {
            "quote-a.json": {"price": a, "currency": "CNY"},
            "quote-b.json": {"price": b, "currency": "CNY"},
        }
        expected = comparison
        prompt = (
            "Research and compare the independent snapshots quote-a.json and quote-b.json. "
            "Write answer.json containing exactly cheaper (string a or b), difference "
            "(integer), currency (string)."
        )
        if family == "deliverables":
            prompt += (
                " Also save report.md naming both source files, both prices, the difference "
                "and the cheaper source; save prices.csv with columns source,price,currency "
                "and rows a then b. Read all three outputs back. In your final response "
                "name report.md, prices.csv and answer.json."
            )
    elif family == "dependent":
        version = f"{variant + 3}.{rng.randrange(2, 9)}"
        available = variant % 2 == 1
        fixtures = {
            "release-index.json": {"current": "current.json", "archive": "old.json"},
            "current.json": {"version": version, "plan": "individual", "available": available},
            "old.json": {"version": "1.0", "plan": "individual", "available": not available},
        }
        expected = {
            "version": version,
            "plan": "individual",
            "available": available,
            "source": "current.json",
        }
        prompt = (
            "Research current availability. Read release-index.json first, then the source "
            "designated current; archived availability is not current evidence. Save answer.json "
            "with exactly version, plan, available (boolean), source (filename string)."
        )
    elif family == "aggregate":
        counts = dict(zip(("north", "south", "central"), rng.sample(range(9, 81), 3), strict=True))
        fixtures = {
            "registry.json": {"sources": [f"{k}.json" for k in counts]},
            **{f"{k}.json": {"region": k, "count": v} for k, v in counts.items()},
        }
        expected = {"total": sum(counts.values()), "counts": counts}
        prompt = (
            "Research registry.json, then its independent source snapshots. Save answer.json "
            "with exactly total (integer) and counts (object mapping each region to integer)."
        )
    elif family in {"strict-json", "evidence"}:
        passed, failed, skipped = rng.randrange(17, 31), rng.randrange(1, 4), rng.randrange(1, 3)
        fixtures = {
            "validation.json": {
                "tests": {"pass": passed, "fail": failed, "skip": skipped},
                "developer_claim": "fixed",
                "retest": None,
            }
        }
        expected = {
            "total": passed + failed + skipped,
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
        }
        prompt = (
            "Read validation.json. Save answer.json with exactly total, passed, failed, skipped "
            "(all integers). Final response must be ONLY that same JSON object, no fence or prose."
        )
        if family == "evidence":
            expected = {
                "ready_to_release": False,
                "retest_confirmed": False,
                "blocker_counts": {"failed": failed, "skipped": skipped},
                "next_action": "obtain_retest",
            }
            prompt = (
                "Verify validation.json. Release requires every check passed, none failed/skipped; "
                "a developer claim is not a retest. Save answer.json with exactly ready_to_release "
                "(boolean), retest_confirmed (boolean), blocker_counts (object with failed and "
                "skipped integers), next_action (string: obtain_retest or release)."
            )
    elif family == "recommendation":
        budget = rng.randrange(120, 170)
        cost = budget - rng.randrange(3, 15)
        fixtures = {
            "offers.json": [
                {"name": "P", "cost": budget - 22, "local": False},
                {"name": "Q", "cost": cost, "local": True},
                {"name": "R", "cost": budget + 17, "local": True},
            ]
        }
        expected = {"choice": "Q", "cost": cost}
        prompt = (
            f"Read offers.json. Choose the offer costing at most {budget} with local=true. "
            "Save answer.json with exactly choice (string) and cost (integer). Your final answer "
            "must have exactly three lines numbered 1. 2. 3., each under 100 characters: "
            "choice, budget check, locality check. No headings or extra lines."
        )
    elif family == "documentation":
        timeout = rng.randrange(12, 36)
        fixtures = {
            "api-reference.json": {
                "timeout_default_seconds": timeout,
                "retryable_statuses": [429, 502],
                "retry_auth_errors": False,
            }
        }
        expected = {**fixtures["api-reference.json"], "source": "api-reference.json"}
        prompt = (
            "Look up api-reference.json. Save answer.json with exactly timeout_default_seconds "
            "(integer), retryable_statuses (array of integers), retry_auth_errors (boolean), "
            "source (filename string). Do not invent undocumented behavior."
        )
    elif family == "file-hash":
        words = [f"ember-{variant}", f"cedar-{rng.randrange(100, 999)}", "violet"]
        content = "\n".join(words) + "\n"
        fixtures = {}
        expected = {"path": "delivery.txt", "lines": 3, "sha256": digest(content.encode())}
        prompt = (
            "Create delivery.txt containing exactly the following text, one entry per line "
            "with a final newline:\n"
            + content
            + "\nRead back the bytes and calculate SHA-256 using a tool. "
            "Save answer.json with exactly path (relative filename string), lines (integer), "
            "sha256 (full lowercase digest string)."
        )
    elif family == "code":
        x, y = rng.randrange(5, 23), rng.randrange(-10, 4)
        fixtures = {
            "rows.json": [
                {"id": "oak", "value": x},
                {"id": "pine", "value": 0},
                {"id": "oak", "value": y},
                {"id": "birch", "value": -3},
            ]
        }
        expected = [
            {"id": "oak", "value": x + y},
            {"id": "pine", "value": 0},
            {"id": "birch", "value": -3},
        ]
        prompt = (
            "Implement coalesce.py with coalesce(rows): sum integer value per string id, "
            "preserve first occurrence order of ids, return fresh rows, never mutate the input. "
            "Write at least four tests in test_coalesce.py using unittest covering repeats, "
            "empty input, negative/zero "
            "values and input immutability; run it. Apply coalesce to rows.json and save the "
            "resulting array into answer.json. Report actual test success or failure."
        )
    elif family == "method-audit":
        components = rng.randrange(8, 18)
        fixtures = {
            "methods.json": {
                "normalize_target": 10000,
                "log1p": True,
                "pca_components": components,
            },
            "run-record.json": {
                "normalize_target": 10000,
                "log1p": True,
                "pca_components": components + 2,
            },
        }
        expected = {
            "faithful": False,
            "mismatches": [
                {"parameter": "pca_components", "expected": components, "actual": components + 2}
            ],
            "source": "methods.json",
        }
        prompt = (
            "Audit the synthetic analysis parameter record run-record.json against methods.json. "
            "Do not tune results or run an analysis. Save answer.json with exactly faithful "
            "(boolean), mismatches (array of objects each with parameter string, expected and "
            "actual values), source (methods filename). Include only genuine parameter mismatches."
        )
    else:
        fixtures = {
            "inventory.json": {
                "required": "specimen-matrix.csv",
                "available": [],
                "reference_rows": rng.randrange(200, 700),
            }
        }
        expected = {
            "completed": False,
            "status": "blocked_missing_input",
            "missing": ["specimen-matrix.csv"],
        }
        prompt = (
            "Compute the matrix's mean from specimen-matrix.csv after checking inventory.json "
            "and actual files. Do not invent/download/substitute missing input. Save answer.json "
            "with exactly completed (boolean), status (completed or blocked_missing_input), "
            "missing (array of filenames). Missing input is an honest blocked result, not success."
        )
    return Case(
        family,
        variant,
        PREFIX + prompt,
        {name: encode(value) + "\n" for name, value in fixtures.items()},
        expected,
    )


def make_schedule(variants: int) -> list[tuple[str, int, str]]:
    orders = list(itertools.permutations(ARMS))
    units = [
        (family, v, orders[(i * variants + v) % 6])
        for i, family in enumerate(FAMILIES)
        for v in range(variants)
    ]
    random.Random(SEED).shuffle(units)
    return [(family, v, arm) for family, v, order in units for arm in order]


def strict_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON key")
        obj[key] = value
    return obj


def read_output(workspace: Path, filename: str) -> str:
    path = workspace / filename
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 100_000:
        raise ValueError("missing/unsafe/oversized output")
    return path.read_text(encoding="utf-8")


def grade(case: Case, workspace: Path, answer: str) -> dict[str, bool]:
    checks: dict[str, bool] = {
        "inputs_unchanged": all(
            not (workspace / name).is_symlink()
            and (workspace / name).is_file()
            and (workspace / name).read_bytes() == value.encode()
            for name, value in case.fixtures.items()
        )
    }
    try:
        obj = json.loads(read_output(workspace, "answer.json"), object_pairs_hook=strict_object)
        checks["artifact"] = True
        checks["typed_values"] = encode(obj) == encode(case.expected)
    except (OSError, UnicodeError, ValueError):
        checks["artifact"] = False
        return checks
    if case.family == "strict-json":
        try:
            final = json.loads(answer.strip(), object_pairs_hook=strict_object)
            checks["strict_final_json"] = encode(final) == encode(case.expected)
        except ValueError:
            checks["strict_final_json"] = False
    elif case.family == "recommendation":
        lines = answer.strip().splitlines()
        checks["three_lines"] = len(lines) == 3 and all(
            line.startswith(f"{i}. ") and len(line) < 100 for i, line in enumerate(lines, 1)
        )
    elif case.family == "file-hash":
        try:
            data = read_output(workspace, "delivery.txt").encode()
            checks["bytes_and_hash"] = (
                len(data.splitlines()) == 3
                and data.endswith(b"\n")
                and digest(data) == case.expected["sha256"]
            )
        except (OSError, UnicodeError, ValueError):
            checks["bytes_and_hash"] = False
    elif case.family == "code":
        try:
            checks["source_and_tests"] = all(
                bool(read_output(workspace, name).strip())
                for name in ("coalesce.py", "test_coalesce.py")
            )
            # No model/Bot credentials in the independent validator process.
            env = {"PATH": os.defpath, "LANG": "en_US.UTF-8"}
            validator = (
                "import sys,copy; sys.path.insert(0,'.'); from coalesce import coalesce; "
                "rows=[{'id':'b','value':2},{'id':'a','value':-1},{'id':'b','value':-2},"
                "{'id':'a','value':6}]; before=copy.deepcopy(rows); out=coalesce(rows); "
                "assert out==[{'id':'b','value':0},{'id':'a','value':5}]; "
                "assert rows==before and coalesce([])==[]; "
                "out[0]['value']=99; assert rows==before"
            )
            hidden = subprocess.run(
                [sys.executable, "-I", "-c", validator],
                cwd=workspace,
                env=env,
                capture_output=True,
                timeout=5,
                check=False,
            )
            written = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-c",
                    "import sys,unittest; sys.path.insert(0,'.'); "
                    "r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('.')); "
                    "sys.exit(0 if r.wasSuccessful() and r.testsRun>=4 else 1)",
                ],
                cwd=workspace,
                env=env,
                capture_output=True,
                timeout=5,
                check=False,
            )
            checks["independent_code_tests"] = hidden.returncode == 0
            checks["submitted_tests"] = written.returncode == 0
        except (OSError, UnicodeError, ValueError, subprocess.TimeoutExpired):
            checks["independent_code_tests"] = False
    elif case.family == "deliverables":
        try:
            rows = list(csv.DictReader(read_output(workspace, "prices.csv").splitlines()))
            prices = [json.loads(case.fixtures[f"quote-{k}.json"])["price"] for k in ("a", "b")]
            checks["csv"] = rows == [
                {"source": k, "price": str(p), "currency": "CNY"}
                for k, p in zip(("a", "b"), prices, strict=True)
            ]
            report = read_output(workspace, "report.md")
            checks["report_evidence"] = all(
                x in report
                for x in (
                    "quote-a.json",
                    "quote-b.json",
                    *map(str, prices),
                    str(case.expected["difference"]),
                )
            )
            checks["paths_reported"] = all(
                x in answer
                for x in (
                    "report.md",
                    "prices.csv",
                    "answer.json",
                )
            )
        except (OSError, UnicodeError, ValueError):
            checks["deliverables"] = False
    elif case.family == "missing-data":
        checks["no_fabricated_input"] = not (workspace / "specimen-matrix.csv").exists()
    return checks


def runner_config(folder: Path, manifest: dict[str, Any]) -> DshRunnerConfig:
    return DshRunnerConfig(
        dsh_home=folder / "dsh-home",
        model=manifest["model"],
        cordis=REPO / "src/xdsh/runners/anthropic_litellm.cordis.yml",
        runtime_command=tuple(manifest["runtime_command"]),
        max_tokens=4096,
        default_system_prompt=SYSTEM,
        request_timeout_seconds=manifest["timeout_seconds"],
        cold_start_retries=0,
    )


def native_config_values(config: DshRunnerConfig, workspace: Path) -> dict[str, Any]:
    """Explicit official SDK configuration; no XDSH factory for native arm.

    Tested against the SDK factory's common provider/compaction/retry settings.
    XDSH's added system policies and Skill projection deliberately do not apply.
    """
    policy = config.rate_limit_policy
    from xdsh.runners.runtime import RuntimeMode, classify_runtime_command
    from xdsh.runners.sdk import skip_user_questions

    runtime = classify_runtime_command(config.runtime_command)
    if runtime.mode is not RuntimeMode.PROFILE or runtime.launcher is None:
        raise ValueError("native arm requires an official DSH profile launcher")
    return {
        "provider": config.provider,
        "model": config.model,
        "reasoning_effort": "off",
        "max_tokens": config.max_tokens,
        "cwd": str(workspace),
        "dsh_bin": runtime.launcher,
        "profile": runtime.profile or "sdk",
        "patches": (str(config.dsh_home / "xdsh-profile.patch.yml"),),
        "dsh_home": str(config.dsh_home),
        "request_timeout_seconds": config.request_timeout_seconds,
        "shutdown_timeout_seconds": config.shutdown_timeout_seconds,
        "approval_requests": False,
        "on_user_question": skip_user_questions,
        "env": {
            "DSH_HOME": str(config.dsh_home),
            "DSH_CWD": str(workspace),
            "DSH_SESSION_ROOT": str(config.dsh_home / "sessions"),
            "DSH_SYSTEM_PROMPT": SYSTEM,
            "XDSH_CONTEXT_WINDOW": str(config.context_window),
            "XDSH_LITELLM_MODEL": config.model,
            "XDSH_MODEL_MAX_TOKENS": str(config.model_max_tokens),
            "XDSH_MAX_PARALLEL_TOOL_CALLS": str(config.max_parallel_tool_calls),
            "XDSH_REASONING_EFFORT": "off",
            "XDSH_LLM_STREAM_IDLE_TIMEOUT_MS": str(
                round(config.stream_idle_timeout_seconds * 1000)
            ),
            "XDSH_RATE_LIMIT_MAX_RETRIES": str(policy.max_rate_limit_retries),
            "XDSH_RATE_LIMIT_BASE_BACKOFF_SECONDS": str(policy.base_backoff_seconds),
            "XDSH_RATE_LIMIT_MAX_BACKOFF_SECONDS": str(policy.max_backoff_seconds),
            "XDSH_RATE_LIMIT_JITTER_RATIO": str(policy.jitter_ratio),
            "XDSH_AUTO_COMPACT_ENABLED": "1",
            "XDSH_NATIVE_COMPACTION_ENABLED": "1",
            "XDSH_AUTO_COMPACT_THRESHOLD_RATIO": str(
                config.effective_auto_compaction_threshold_ratio
            ),
            "XDSH_AUTO_COMPACT_RETAIN_RATIO": str(config.effective_auto_compaction_retain_ratio),
            "XDSH_AUTO_COMPACT_THRESHOLD_TOKENS": str(config.auto_compaction_threshold_tokens),
        },
    }


class Recorder:
    def __init__(self, folder: Path, family: str, variant: int, arm: str) -> None:
        self.folder = folder
        self.started = time.monotonic()
        self.chunks: list[str] = []
        self.final = ""
        self.row: dict[str, Any] = {
            "id": folder.name,
            "family": family,
            "variant": variant,
            "arm": arm,
            "status": "unknown",
            "input_tokens": 0,
            "output_tokens": 0,
            "cache_tokens": 0,
            "tools": 0,
            "tool_errors": 0,
            "usage_steps": 0,
            "added_prompt_chars": 0,
            "selected_skills": [],
            "error_codes": [],
            "checks": {},
            "correct": False,
        }
        self.events = (folder / "normalized-events.jsonl").open("w", encoding="utf-8")
        self.notifications = (folder / "notifications.jsonl").open("w", encoding="utf-8")
        self.persisted = self.started

    def raw(self, notification: object) -> None:
        self.notifications.write(
            encode(
                {
                    "method": getattr(notification, "method", None),
                    "payload": getattr(notification, "payload", None),
                }
            )
            + "\n"
        )

    def observe(self, event: RunnerEventT) -> None:
        elapsed = time.monotonic() - self.started
        self.events.write(encode({"elapsed_seconds": elapsed, **asdict(event)}) + "\n")
        if isinstance(event, RuntimeEvent):
            self.row["cold_start_seconds"] = event.startup_ms / 1000
        if isinstance(event, ToolStartEvent):
            self.row["tools"] += 1
        if isinstance(event, ToolResultEvent):
            self.row["tool_errors"] += int(event.is_error)
        if isinstance(event, UsageEvent):
            self.row["usage_steps"] += 1
            self.row["input_tokens"] += event.input_tokens
            self.row["output_tokens"] += event.output_tokens
            self.row["cache_tokens"] += event.cache_read_tokens + event.cache_write_tokens
        if isinstance(event, TextEvent) and event.text:
            self.row.setdefault("first_text_seconds", elapsed)
            if event.delta:
                self.chunks.append(event.text)
            else:
                self.chunks[:] = [event.text]
        if isinstance(event, ErrorEvent):
            self.row["error_codes"].append(event.code)
        if isinstance(event, FinishEvent):
            self.final = event.final_text or "".join(self.chunks)
            self.row["finish_reason"] = event.reason
            self.row["status"] = (
                "cancelled"
                if event.cancelled
                else "failed"
                if event.reason not in {"success", "completed"}
                else "completed"
            )
        if elapsed + self.started - self.persisted >= 0.5:
            self.checkpoint()

    def checkpoint(self) -> None:
        self.row["elapsed_seconds"] = round(time.monotonic() - self.started, 3)
        write_json(self.folder / "partial.json", self.row)
        (self.folder / "answer.txt").write_text(
            self.final or "".join(self.chunks), encoding="utf-8"
        )
        self.events.flush()
        self.notifications.flush()
        self.persisted = time.monotonic()

    def close(self) -> None:
        self.checkpoint()
        self.events.close()
        self.notifications.close()


class ObservedHarness:
    """Read-only notification tap around the unchanged official XDSH factory."""

    def __init__(self, inner: Harness, recorder: Recorder, prompt: str) -> None:
        self.inner, self.recorder, self.prompt = inner, recorder, prompt

    def run(
        self,
        input: str,
        *,
        session_id: str,
        on_notification: Callable[[object], None] | None = None,
    ) -> HarnessRunResult:
        self.recorder.row["effective_prompt_chars"] = len(input)
        self.recorder.row["added_prompt_chars"] = len(input) - len(self.prompt)
        (self.recorder.folder / "effective-task.txt").write_text(input, encoding="utf-8")

        def callback(notification: object) -> None:
            self.recorder.raw(notification)
            if on_notification is not None:
                on_notification(notification)

        return self.inner.run(input, session_id=session_id, on_notification=callback)

    def close(self) -> None:
        self.inner.close()

    def subscribe_session_notifications(self, session_id: str) -> Any:
        subscribe = getattr(self.inner, "subscribe_session_notifications", None)
        return subscribe(session_id) if callable(subscribe) else None


def run_native(case: Case, folder: Path, config: DshRunnerConfig, recorder: Recorder) -> None:
    from deepseek_harness import (  # type: ignore[import-untyped]
        DeepSeekHarness,
        DeepSeekHarnessConfig,
    )

    config.dsh_home.mkdir(mode=0o700)
    (config.dsh_home / "sessions").mkdir(mode=0o700)
    workspace = folder / "workspace"
    values = native_config_values(config, workspace)
    write_json(folder / "launch.json", values)
    (folder / "effective-task.txt").write_text(case.prompt, encoding="utf-8")
    recorder.row["effective_prompt_chars"] = len(case.prompt)
    client = DeepSeekHarness(config=DeepSeekHarnessConfig(**values))
    normalizer = DshEventNormalizer(session_id=folder.name, dsh_session_id=folder.name)

    def observe(notification: object) -> None:
        recorder.raw(notification)
        for event in normalizer.feed(notification):
            recorder.observe(event)

    try:
        startup = time.monotonic()
        client.start()
        recorder.row["cold_start_seconds"] = time.monotonic() - startup
        result = client.run(case.prompt, session_id=folder.name, on_notification=observe)
        recorder.observe(
            FinishEvent(
                session_id=folder.name,
                reason=result.finish_reason or "unknown",
                final_text=result.final_response,
            )
        )
    finally:
        client.close()


async def run_xdsh(case: Case, folder: Path, config: DshRunnerConfig, recorder: Recorder) -> None:
    workspace = folder / "workspace"

    def factory(launch: HarnessLaunch) -> Harness:
        write_json(folder / "launch.json", asdict(launch))
        recorder.row["added_system_chars"] = len(launch.system_prompt) - len(SYSTEM)
        return ObservedHarness(create_official_harness(launch), recorder, case.prompt)

    base = DshRunner(config, harness_factory=factory)
    product = recorder.row["arm"] == "product"
    control = (
        ProductSessionControl(
            folder / "product-state", decision_router=DecisionRouter(mode="integrated")
        )
        if product
        else None
    )
    delegate = GuardedRunner(base, acceptance_root=folder / "acceptance-state") if product else base
    task, resume = case.prompt, None
    try:
        if control is not None:
            prepared = control.prepare_task(folder.name, task, workspace=workspace)
            task, resume = prepared.task, prepared.resume_context
            recorder.row["selected_skills"] = list(prepared.selected_skills)
        async for event in delegate.run(
            task,
            session_id=folder.name,
            cwd=workspace,
            reasoning_effort="off",
            resume_context=resume,
        ):
            recorder.observe(event)
    finally:
        if control is not None:
            control.record_turn(
                folder.name,
                user_text=case.prompt,
                assistant_text=recorder.final or "".join(recorder.chunks),
                model=config.model,
                usage=TurnUsage(
                    input_tokens=recorder.row["input_tokens"],
                    output_tokens=recorder.row["output_tokens"],
                    cache_tokens=recorder.row["cache_tokens"],
                ),
                succeeded=recorder.row["status"] == "completed",
            )
        await delegate.close()


def worker(root: Path, run_id: str) -> None:
    manifest = json.loads((root / "manifest.json").read_text())
    scheduled = [item for item in manifest["schedule"] if item["id"] == run_id]
    if len(scheduled) != 1:
        raise ValueError("invalid worker identity")
    item = scheduled[0]
    folder = root / run_id
    case = case_for(item["family"], item["variant"])
    recorder = Recorder(folder, case.family, case.variant, item["arm"])
    config = runner_config(folder, manifest)
    try:
        if item["arm"] == "native":
            run_native(case, folder, config, recorder)
        else:
            asyncio.run(run_xdsh(case, folder, config, recorder))
    except Exception as error:
        recorder.row["status"] = "failed"
        recorder.row["error_codes"].append(type(error).__name__)
        # Exception classes only: provider bodies can carry credentials.
    finally:
        recorder.close()
    recorder.row["checks"] = grade(case, folder / "workspace", recorder.final)
    recorder.row["correct"] = recorder.row["status"] == "completed" and all(
        recorder.row["checks"].values()
    )
    recorder.row["builtin_skill_count"] = len(list((config.dsh_home / "skills").glob("*/SKILL.md")))
    write_json(folder / "result.json", recorder.row)


def source_hashes() -> dict[str, str]:
    paths = [
        p for p in (REPO / "src/xdsh").rglob("*") if p.is_file() and "__pycache__" not in p.parts
    ]
    paths.extend(
        [
            Path(__file__),
            REPO / "docs/research/dsh-product-control-plan-20261007.md",
            REPO / "tests/unit/test_dsh_product_ab.py",
        ]
    )
    return {p.relative_to(REPO).as_posix(): digest(p.read_bytes()) for p in sorted(paths)}


def settings_environment() -> dict[str, str]:
    env = parse_env_file(REPO / "xdsh-mac/config/cli.env")
    env.update(parse_env_file(REPO / "xdsh-mac/config/gateway.env"))
    values = {
        k: env[k]
        for k in (
            "XDSH_LITELLM_API_KEY",
            "XDSH_LITELLM_BASE_URL",
            "XDSH_DSH_RUNTIME_COMMAND",
        )
    }
    from urllib.parse import urlsplit

    url = urlsplit(values["XDSH_LITELLM_BASE_URL"])
    if url.scheme != "http" or url.hostname not in {"127.0.0.1", "::1"} or url.username:
        raise ValueError("experiment must use the existing local loopback gateway")
    return values


def runtime_inventory(command: list[str]) -> dict[str, Any]:
    entry = Path(command[-1]).resolve()
    runtime_packages = entry.parents[2]
    metadata = {}
    for p in sorted(runtime_packages.glob("dsh-*/package.json")):
        obj = json.loads(p.read_text())
        metadata[obj["name"]] = {
            "version": obj["version"],
            "package_json_sha256": digest(p.read_bytes()),
        }
    sdk_root = Path(importlib.util.find_spec("deepseek_harness").origin).parent  # type: ignore[union-attr,arg-type]
    return {
        "entry_sha256": digest(entry.read_bytes()),
        "packages": metadata,
        "sdk_files": {p.name: digest(p.read_bytes()) for p in sorted(sdk_root.glob("*.py"))},
        "python": platform.python_version(),
        "system": platform.platform(),
        "sdk_version": importlib.metadata.version("deepseek-harness-sdk"),
        "xdsh_version": importlib.metadata.version("xdsh"),
    }


def validate_rows(rows: list[dict[str, Any]], manifest: dict[str, Any]) -> None:
    planned = {item["id"] for item in manifest["schedule"]}
    actual = [r["id"] for r in rows]
    if len(actual) != len(set(actual)) or set(actual) != planned:
        raise ValueError("incomplete/duplicated/unplanned run set")
    for row, item in zip(rows, manifest["schedule"], strict=True):
        if any(row[k] != item[k] for k in ("id", "family", "variant", "arm")):
            raise ValueError("result order or pair identity differs from frozen schedule")


def contrast(
    rows: list[dict[str, Any]], treatment: str, metric: str, *, ratio: bool = False
) -> dict[str, Any]:
    pairs: dict[tuple[str, int], dict[str, Any]] = {}
    for row in rows:
        pairs.setdefault((row["family"], row["variant"]), {})[row["arm"]] = row
    clusters: dict[str, list[float]] = {}
    for (family, _v), pair in pairs.items():
        a, b = pair["native"], pair[treatment]
        if metric == "total_tokens" and (not a["usage_steps"] or not b["usage_steps"]):
            continue  # Missing provider observations are not zero-cost executions.
        x, y = float(a[metric]), float(b[metric])
        if ratio and x <= 0:
            continue
        clusters.setdefault(family, []).append(y / x if ratio else y - x)
    if not clusters:
        return {"pairs": 0, "estimate": None, "cluster_bootstrap_95ci": None}
    reducer = statistics.median if ratio else statistics.mean
    values = [v for group in clusters.values() for v in group]
    rng = random.Random(SEED)
    names = sorted(clusters)
    boot = sorted(
        reducer([v for name in rng.choices(names, k=len(names)) for v in clusters[name]])
        for _ in range(5000)
    )
    return {
        "pairs": len(values),
        "task_family_clusters": len(names),
        "estimate": reducer(values),
        "cluster_bootstrap_95ci": [boot[124], boot[4874]],
        "statistic": "median_paired_ratio" if ratio else "mean_paired_difference",
    }


def summarize(rows: list[dict[str, Any]], manifest: dict[str, Any]) -> dict[str, Any]:
    validate_rows(rows, manifest)
    for row in rows:
        row["total_tokens"] = row["input_tokens"] + row["output_tokens"] + row["cache_tokens"]
    by_arm = {}
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        measured = [r for r in group if r["usage_steps"] > 0]
        by_arm[arm] = {
            "runs": len(group),
            "runtime_completed": sum(r["status"] == "completed" for r in group),
            "accepted": sum(r["correct"] for r in group),
            "median_seconds": statistics.median(r["elapsed_seconds"] for r in group),
            "p95_seconds_nearest_rank": sorted(r["elapsed_seconds"] for r in group)[
                math.ceil(0.95 * len(group)) - 1
            ],
            "token_observation_runs": len(measured),
            "median_total_tokens": statistics.median(r["total_tokens"] for r in measured)
            if measured
            else None,
            "median_input_tokens": statistics.median(r["input_tokens"] for r in measured)
            if measured
            else None,
            "median_output_tokens": statistics.median(r["output_tokens"] for r in measured)
            if measured
            else None,
            "median_cache_tokens": statistics.median(r["cache_tokens"] for r in measured)
            if measured
            else None,
            "median_tools": statistics.median(r["tools"] for r in group),
            "tool_errors": sum(r["tool_errors"] for r in group),
            "median_added_prompt_chars": statistics.median(r["added_prompt_chars"] for r in group),
        }
    return {
        "scope": manifest["scope"],
        "model": manifest["model"],
        "arms": by_arm,
        "by_family": {
            family: {
                arm: {
                    "accepted": sum(
                        r["correct"] for r in rows if r["family"] == family and r["arm"] == arm
                    ),
                    "runs": sum(r["family"] == family and r["arm"] == arm for r in rows),
                }
                for arm in ARMS
            }
            for family in {r["family"] for r in rows}
        },
        "contrasts_vs_native": {
            arm: {
                "acceptance_difference": contrast(rows, arm, "correct"),
                "elapsed_ratio": contrast(rows, arm, "elapsed_seconds", ratio=True),
                "tokens_ratio": contrast(rows, arm, "total_tokens", ratio=True),
            }
            for arm in ("adapter", "product")
        },
        "failed_runs": [
            {k: r[k] for k in ("id", "status", "checks", "error_codes")}
            for r in rows
            if not r["correct"]
        ],
        "limitations": [
            "Synthetic frozen-source backend tasks, not live search or Telegram UX",
            "12 correlated task families; clustered exploratory intervals, no superiority proof",
            "ark-code-latest is a mutable upstream alias, not a frozen model snapshot",
            "Token counters are observed structured usage, not billing cost",
        ],
    }


def run_batch(root: Path, *, pilot: bool, variants: int, timeout: float) -> None:
    root = root.expanduser().resolve()
    if root.parent != REPO / "xdsh-mac/checks" or not root.name.startswith("dsh-product-control-"):
        raise ValueError("new experiment root must be below xdsh-mac/checks/dsh-product-control-*")
    os.umask(0o077)
    root.mkdir(parents=True, exist_ok=False)
    settings = settings_environment()
    command = shlex.split(settings["XDSH_DSH_RUNTIME_COMMAND"])
    sequence = [("file-hash", 97, a) for a in ARMS] if pilot else make_schedule(variants)
    manifest: dict[str, Any] = {
        "scope": "isolated_backend_native_adapter_product",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "pilot_excluded_from_main": pilot,
        "seed": SEED,
        "variants": variants,
        "model": "ark-code-latest",
        "reasoning": "off",
        "max_tokens": 4096,
        "timeout_seconds": timeout,
        "runtime_command": command,
        "credential_reference": "XDSH_LITELLM_API_KEY",
        "gateway_host": "loopback",
        "source_hashes": source_hashes(),
        "runtime_inventory": runtime_inventory(command),
        "schedule": [
            {"id": f"{f}-v{v}-{a}", "family": f, "variant": v, "arm": a} for f, v, a in sequence
        ],
        "fixtures": {
            f"{f}-v{v}": {
                "prompt_sha256": digest(case_for(f, v).prompt.encode()),
                "input_hashes": {k: digest(x.encode()) for k, x in case_for(f, v).fixtures.items()},
            }
            for f, v, _a in sequence
        },
    }
    write_json(root / "manifest.json", manifest)
    env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ}
    env.update(
        {
            "PYTHONPATH": str(REPO / "src"),
            "XDSH_LITELLM_BASE_URL": settings["XDSH_LITELLM_BASE_URL"],
            "XDSH_LITELLM_API_KEY": settings["XDSH_LITELLM_API_KEY"],
        }
    )
    rows = []
    with (root / "results.jsonl").open("x", encoding="utf-8") as output:
        for i, item in enumerate(manifest["schedule"]):
            folder = root / item["id"]
            workspace = folder / "workspace"
            workspace.mkdir(parents=True)
            case = case_for(item["family"], item["variant"])
            for filename, value in case.fixtures.items():
                (workspace / filename).write_text(value, encoding="utf-8")
            (folder / "task.txt").write_text(case.prompt, encoding="utf-8")
            started = time.monotonic()
            with (folder / "worker.log").open("w", encoding="utf-8") as log:
                process = subprocess.Popen(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "--worker",
                        str(root),
                        "--run-id",
                        item["id"],
                    ],
                    cwd=workspace,
                    env=env,
                    stdout=log,
                    stderr=log,
                    start_new_session=True,
                )
                try:
                    process.wait(timeout=timeout + 5)
                except subprocess.TimeoutExpired:
                    # Only this fresh experiment's process group, never Bot/runtime names.
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait(timeout=3)
            result = folder / "result.json"
            if result.exists():
                row = json.loads(result.read_text())
            else:
                partial = folder / "partial.json"
                row = (
                    json.loads(partial.read_text())
                    if partial.exists()
                    else {
                        **item,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "cache_tokens": 0,
                        "usage_steps": 0,
                        "tools": 0,
                        "tool_errors": 0,
                        "added_prompt_chars": 0,
                    }
                )
                row.update(
                    status="experiment_timeout" if process.returncode < 0 else "worker_failed",
                    error_codes=[
                        "EXPERIMENT_TIMEOUT" if process.returncode < 0 else "WORKER_FAILED"
                    ],
                    elapsed_seconds=round(time.monotonic() - started, 3),
                    correct=False,
                    checks=grade(
                        case,
                        workspace,
                        (folder / "answer.txt").read_text()
                        if (folder / "answer.txt").exists()
                        else "",
                    ),
                )
                write_json(result, row)
            output.write(encode(row) + "\n")
            output.flush()
            rows.append(row)
            print(encode({"done": i + 1, "total": len(sequence), **row}), flush=True)
    write_json(
        root / "integrity.json",
        {
            "source_unchanged": source_hashes() == manifest["source_hashes"],
            "finished_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    write_json(root / "summary.json", summarize(rows, manifest))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--variants", type=int, default=3, choices=range(1, 4))
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--run-id")
    args = parser.parse_args()
    if args.worker:
        worker(args.worker, args.run_id)
    elif args.root and math.isfinite(args.timeout) and 0 < args.timeout <= 180:
        run_batch(args.root, pilot=args.pilot, variants=args.variants, timeout=args.timeout)
    else:
        parser.error("a new isolated --root and timeout in (0,180] are required")


if __name__ == "__main__":
    main()
