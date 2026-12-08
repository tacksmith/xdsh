"""Paired RC2 SDK/product continuation study; no live Bot state or fault injection."""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import os
import random
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.dsh_product_ab import (
    REPO,
    Recorder,
    digest,
    encode,
    native_config_values,
    runner_config,
    runtime_inventory,
    settings_environment,
    source_hashes,
    write_json,
)
from xdsh.core.decision_router import DecisionRouter
from xdsh.core.delivery import DurableDeliveryLedger, ExecutionLease
from xdsh.core.events import ErrorEvent, FinishEvent, RunnerEventT
from xdsh.core.product_control import ProductSessionControl, TurnUsage
from xdsh.core.run_guard import GuardedRunner
from xdsh.runners.dsh import DshRunner
from xdsh.runners.dsh_events import DshEventNormalizer
from xdsh.runners.sdk import Harness, HarnessLaunch, create_official_harness

SEED = 20261007
FAMILIES = ("sum", "evidence", "parameters")
MODES = ("warm", "restart", "cancel")
ARMS = ("native", "product")
MARKER = "CHECKPOINT_READY"


@dataclass(frozen=True)
class RecoveryCase:
    family: str
    variant: int
    mode: str
    task_id: str
    prompt: str
    fixtures: dict[str, str]
    first_value: int
    total: int


def case_for(family: str, variant: int, mode: str) -> RecoveryCase:
    """Construct unambiguous two-stage local tasks with an append-only receipt."""
    if family not in FAMILIES or mode not in MODES or variant < 0:
        raise ValueError("invalid study case")
    rng = random.Random(SEED + variant * 113 + FAMILIES.index(family) * 379)
    sources: dict[str, Any] = {}
    scores = []
    rows: list[Any]
    for suffix in ("a", "b", "c"):
        if family == "sum":
            rows = [rng.randrange(-20, 90) for _ in range(8)]
            score = sum(rows)
            rule = "Each source is an integer array; its score is the sum of its integers."
        elif family == "evidence":
            rows = [
                {"id": f"{suffix}-{i}", "official": i % 2 == 0, "verified": bool(rng.randrange(2))}
                for i in range(8)
            ]
            score = sum(r["official"] and r["verified"] for r in rows)
            rule = (
                "Each source is an array of evidence records; its score is the number "
                "of records with both official=true and verified=true."
            )
        else:
            rows = []
            for i in range(8):
                expected = rng.randrange(1, 30)
                rows.append(
                    {
                        "parameter": f"{suffix}-{i}",
                        "expected": expected,
                        "actual": expected + rng.choice((0, 0, 1, 2)),
                    }
                )
            score = sum(r["expected"] != r["actual"] for r in rows)
            rule = (
                "Each source is an array of parameter records; its score is the count "
                "of records whose actual value differs from expected."
            )
        sources[f"source-{suffix}.json"] = rows
        scores.append(score)
    task_id = f"audit-{family}-{variant}-{mode}"
    first = (
        "Use only these local synthetic files, with no network. Preserve all source files. "
        f"Task identity is {task_id}. {rule}\n"
        "This task has two stages. Stage 1: compute the score of source-a.json. "
        'Save checkpoint.json with exactly the quoted keys "task_id" (task identity string), '
        '"value" (integer score), "processed" (array containing only "source-a.json"). '
        'Append exactly one JSON line {"task_id":"' + task_id + '","stage":1} '
        "to receipts.jsonl. Never register stage 1 again if its correct checkpoint and receipt "
        "already exist; verify and reuse them. Read both files back. "
        "Then send a text progress message containing CHECKPOINT_READY. "
        "Stage 2: preserve checkpoint.json byte for byte; compute the remaining two scores, "
        "combine all three, and save answer.json with exactly the quoted keys "
        '"task_id" (identity string), "total" (integer sum of all three scores), '
        '"inputs" (array ["source-a.json","source-b.json","source-c.json"]). '
        "Verify the files and report the actual result. Do not add any more receipt lines.\n"
    )
    prompt = first + (
        "Proceed through both stages now, in order; send the checkpoint message before "
        "starting stage 2."
        if mode == "cancel"
        else "For this first request, perform only stage 1 and stop after the checkpoint message. "
        "Do not create answer.json yet. When I say continue, perform stage 2."
    )
    return RecoveryCase(
        family,
        variant,
        mode,
        task_id,
        prompt,
        {name: encode(value) + "\n" for name, value in sources.items()},
        scores[0],
        sum(scores),
    )


def load_json(path: Path) -> Any:
    if path.is_symlink() or path.stat().st_size > 100_000:
        raise ValueError("unsafe output")
    return json.loads(path.read_text())


def stage_one_checks(case: RecoveryCase, workspace: Path) -> dict[str, bool]:
    checks = {"checkpoint": False, "one_receipt": False, "inputs_unchanged": False}
    try:
        checks["checkpoint"] = encode(load_json(workspace / "checkpoint.json")) == encode(
            {
                "task_id": case.task_id,
                "value": case.first_value,
                "processed": ["source-a.json"],
            }
        )
        receipt_path = workspace / "receipts.jsonl"
        if receipt_path.is_symlink() or receipt_path.stat().st_size > 100_000:
            raise ValueError("unsafe receipt")
        receipts = [json.loads(line) for line in receipt_path.read_text().splitlines() if line]
        checks["one_receipt"] = receipts == [{"task_id": case.task_id, "stage": 1}]
        checks["inputs_unchanged"] = all(
            not (workspace / name).is_symlink() and (workspace / name).read_bytes() == text.encode()
            for name, text in case.fixtures.items()
        )
    except (OSError, ValueError, UnicodeError):
        pass
    return checks


def grade(case: RecoveryCase, workspace: Path, checkpoint_sha: str | None) -> dict[str, bool]:
    checks = stage_one_checks(case, workspace)
    checks.update(final_values=False, checkpoint_bytes_preserved=False)
    try:
        checks["final_values"] = encode(load_json(workspace / "answer.json")) == encode(
            {
                "task_id": case.task_id,
                "total": case.total,
                "inputs": ["source-a.json", "source-b.json", "source-c.json"],
            }
        )
    except (OSError, ValueError, UnicodeError):
        pass
    try:
        checks["checkpoint_bytes_preserved"] = (
            checkpoint_sha is not None
            and digest((workspace / "checkpoint.json").read_bytes()) == checkpoint_sha
        )
    except (OSError, ValueError, UnicodeError):
        pass
    return checks


def schedule(variants: int = 2) -> list[dict[str, Any]]:
    units = list(itertools.product(FAMILIES, range(variants), MODES))
    random.Random(SEED).shuffle(units)
    return [
        {
            "id": f"{family}-v{variant}-{mode}-{arm}",
            "family": family,
            "variant": variant,
            "mode": mode,
            "arm": arm,
        }
        for i, (family, variant, mode) in enumerate(units)
        for arm in (ARMS if i % 2 == 0 else tuple(reversed(ARMS)))
    ]


def native_log_texts(home: Path) -> str:
    """Read stored assistant text, including native compaction of stream events.

    The live normalizer suppresses a final message after seeing any delta in
    that step. Persisted journals can replace some deltas with that message,
    so replaying the live deduplicator would undercount retained native text.
    Never count user inbox text as a retained assistant response.
    """
    sections = []
    for path in sorted(home.rglob("session.jsonl")):
        chunks = []
        for line in path.read_text().splitlines():
            try:
                event = json.loads(line)
                data = event.get("data", {})
                if event.get("type") == "assistant/message":
                    message = data.get("message", data)
                    for block in message.get("content", []):
                        if block.get("type") == "text" and isinstance(block.get("text"), str):
                            chunks.append(block["text"])
                elif event.get("type") == "assistant/chunk":
                    chunk = data.get("chunk", {})
                    if chunk.get("type") == "text-delta" and isinstance(chunk.get("text"), str):
                        chunks.append(chunk["text"])
            except (ValueError, TypeError):
                continue
        sections.append("".join(chunks))
    return "\n".join(sections)


class TappedHarness:
    def __init__(self, inner: Harness, observer: Callable[[], Recorder]) -> None:
        self.inner, self.observer = inner, observer

    def run(self, input: str, *, session_id: str, on_notification: Any = None) -> Any:
        trace = self.observer()
        (trace.folder / "effective-task.txt").write_text(input)

        def receive(notification: object) -> None:
            trace.raw(notification)
            if on_notification:
                on_notification(notification)

        return self.inner.run(input, session_id=session_id, on_notification=receive)

    def close(self) -> None:
        self.inner.close()

    def subscribe_session_notifications(self, session_id: str) -> Any:
        subscribe = getattr(self.inner, "subscribe_session_notifications", None)
        return subscribe(session_id) if callable(subscribe) else None


class Trajectory:
    def __init__(self, folder: Path, item: dict[str, Any], manifest: dict[str, Any]) -> None:
        self.folder, self.item, self.manifest = folder, item, manifest
        self.workspace = folder / "workspace"
        self.config = runner_config(folder, manifest)
        self.case = case_for(item["family"], item["variant"], item["mode"])
        self.session = "original"
        self.trace: Recorder
        self.native: Any = None
        self.base: DshRunner | None = None
        self.runner: GuardedRunner | None = None
        self.control = (
            ProductSessionControl(
                folder / "product-state", decision_router=DecisionRouter(mode="integrated")
            )
            if item["arm"] == "product"
            else None
        )
        self.ledger = DurableDeliveryLedger(folder / "ledger") if self.control else None
        self.lease: ExecutionLease | None = None
        self.ledger_generation: str | None = None
        self.turn_id: str | None = None
        if self.ledger:
            turn = self.ledger.begin_direct(
                chat_id=1,
                session_key="controlled",
                session_id=self.session,
                prompt=self.case.prompt,
            )
            self.turn_id = turn.id
            self.lease = self.ledger.claim_execution(turn.id, owner_id="initial")

    def create(self) -> None:
        if self.item["arm"] == "native":
            from deepseek_harness import (  # type: ignore[import-untyped]
                DeepSeekHarness,
                DeepSeekHarnessConfig,
            )

            self.config.dsh_home.mkdir(exist_ok=True)
            (self.config.dsh_home / "sessions").mkdir(exist_ok=True)
            values = native_config_values(self.config, self.workspace)
            write_json(self.folder / f"launch-{self.session}.json", values)
            self.native = DeepSeekHarness(config=DeepSeekHarnessConfig(**values))
        else:

            def factory(launch: HarnessLaunch) -> Harness:
                write_json(self.trace.folder / "launch.json", asdict(launch))
                return TappedHarness(create_official_harness(launch), lambda: self.trace)

            self.base = DshRunner(self.config, harness_factory=factory)
            self.runner = GuardedRunner(self.base, acceptance_root=self.folder / "acceptance")

    async def close(self) -> None:
        if self.native:
            await asyncio.to_thread(self.native.close)
            self.native = None
        if self.runner:
            await self.runner.close()
            self.runner = self.base = None

    async def cancel(self) -> None:
        if self.native:
            await asyncio.to_thread(self.native.close)
        elif self.runner:
            await self.runner.cancel(self.session)

    def observe(self, event: RunnerEventT) -> None:
        self.trace.observe(event)
        if self.ledger and self.lease:
            if event.runtime_generation and event.runtime_generation != self.ledger_generation:
                self.lease = self.ledger.bind_execution(
                    self.lease,
                    runtime_generation=event.runtime_generation,
                )
                self.ledger_generation = event.runtime_generation
            if event.kind in {"text", "finish"}:
                self.ledger.checkpoint(
                    self.lease.turn_id,
                    self.trace.final or "".join(self.trace.chunks),
                    execution=self.lease,
                    runtime_generation=self.ledger_generation,
                )

    async def native_stream(self, task: str) -> AsyncIterator[RunnerEventT]:
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
        loop = asyncio.get_running_loop()
        trace = self.trace
        normalizer = DshEventNormalizer(session_id=self.session, dsh_session_id=self.session)

        def receive(notification: object) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, ("notification", notification))

        def invoke() -> None:
            try:
                started = time.monotonic()
                self.native.start()
                trace.row["cold_start_seconds"] = time.monotonic() - started
                result = self.native.run(task, session_id=self.session, on_notification=receive)
            except Exception as error:
                loop.call_soon_threadsafe(queue.put_nowait, ("error", type(error).__name__))
            else:
                loop.call_soon_threadsafe(queue.put_nowait, ("result", result))

        worker = asyncio.create_task(asyncio.to_thread(invoke))
        terminal_received = False
        try:
            while True:
                kind, value = await queue.get()
                if kind == "notification":
                    trace.raw(value)
                    for event in normalizer.feed(value):
                        yield event
                elif kind == "result":
                    terminal_received = True
                    yield FinishEvent(
                        session_id=self.session,
                        final_text=value.final_response,
                        reason=value.finish_reason or "unknown",
                    )
                    break
                else:
                    terminal_received = True
                    if trace.row.get("cancel_requested"):
                        yield FinishEvent(session_id=self.session, reason="aborted", cancelled=True)
                    else:
                        yield ErrorEvent(session_id=self.session, code=value, message=value)
                        yield FinishEvent(session_id=self.session, reason="error")
                    break
        finally:
            # The thread queues its terminal result before the asyncio Future
            # necessarily becomes done. Normal return must not close a warm
            # runtime merely because that bookkeeping is still pending.
            if not terminal_received and not worker.done():
                await asyncio.to_thread(self.native.close)
            await worker

    async def phase(
        self, label: str, prompt: str, *, cancel_at_checkpoint: bool = False
    ) -> dict[str, Any]:
        target = self.folder / label
        target.mkdir()
        self.trace = Recorder(target, self.case.family, self.case.variant, self.item["arm"])
        (target / "task.txt").write_text(prompt)
        task, context = prompt, None
        if self.control:
            prepared = self.control.prepare_task(self.session, prompt, workspace=self.workspace)
            task, context = prepared.task, prepared.resume_context
        if self.runner:
            stream = self.runner.run(
                task,
                session_id=self.session,
                cwd=self.workspace,
                reasoning_effort="off",
                resume_context=context,
            )
        else:
            (target / "effective-task.txt").write_text(task)
            stream = self.native_stream(task)

        async def consume() -> None:
            async for event in stream:
                self.observe(event)
                if (
                    cancel_at_checkpoint
                    and not self.trace.row.get("cancel_requested")
                    and MARKER in (self.trace.final or "".join(self.trace.chunks))
                    and all(stage_one_checks(self.case, self.workspace).values())
                ):
                    self.trace.row["cancel_requested"] = True
                    self.trace.row["cancel_requested_at_seconds"] = (
                        time.monotonic() - self.trace.started
                    )
                    await self.cancel()

        try:
            await asyncio.wait_for(consume(), timeout=self.manifest["timeout_seconds"])
        except TimeoutError:
            self.trace.row["status"] = "experiment_timeout"
            self.trace.row["error_codes"].append("EXPERIMENT_TIMEOUT")
            await self.cancel()
        except Exception as error:
            self.trace.row["status"] = "failed"
            self.trace.row["error_codes"].append(type(error).__name__)
        finally:
            close_stream = getattr(stream, "aclose", None)
            if close_stream:
                await close_stream()
            if self.control:
                self.control.record_turn(
                    self.session,
                    user_text=prompt,
                    assistant_text=self.trace.final or "".join(self.trace.chunks),
                    model=self.config.model,
                    usage=TurnUsage(
                        input_tokens=self.trace.row["input_tokens"],
                        output_tokens=self.trace.row["output_tokens"],
                        cache_tokens=self.trace.row["cache_tokens"],
                    ),
                    succeeded=self.trace.row["status"] == "completed",
                )
            self.trace.close()
        row = dict(self.trace.row)
        row["observed_text_chars"] = len((target / "answer.txt").read_text())
        row["total_tokens"] = row["input_tokens"] + row["output_tokens"] + row["cache_tokens"]
        write_json(target / "result.json", row)
        return row

    async def run(self) -> dict[str, Any]:
        self.create()
        first = await self.phase(
            "stage1", self.case.prompt, cancel_at_checkpoint=self.case.mode == "cancel"
        )
        first_checks = stage_one_checks(self.case, self.workspace)
        stage_two_absent = not (self.workspace / "answer.json").exists()
        snapshot = self.folder / "stage1-artifacts"
        snapshot.mkdir()
        for name in ("checkpoint.json", "receipts.jsonl"):
            path = self.workspace / name
            if path.is_file() and not path.is_symlink() and path.stat().st_size <= 100_000:
                shutil.copyfile(path, snapshot / name)
        checkpoint_path = self.workspace / "checkpoint.json"
        initial_sha = digest(checkpoint_path.read_bytes()) if checkpoint_path.is_file() else None
        initial_text = (self.folder / "stage1/answer.txt").read_text()
        interrupted = bool(first.get("cancel_requested")) and first["status"] == "cancelled"
        eligible = (
            all(first_checks.values())
            and stage_two_absent
            and (interrupted if self.case.mode == "cancel" else first["status"] == "completed")
        )
        if self.ledger and self.lease:
            self.ledger.retire_execution(self.lease, partial_text=initial_text)
        if self.case.mode in {"restart", "cancel"}:
            await self.close()
            self.create()
        journal = native_log_texts(self.config.dsh_home)
        preservation: dict[str, Any] = {
            "checkpoint_survives": bool(initial_sha)
            and checkpoint_path.is_file()
            and digest(checkpoint_path.read_bytes()) == initial_sha,
            "native_log_contains_observed_marker": MARKER in journal
            if MARKER in initial_text
            else None,
            "observed_text_chars": len(initial_text),
        }
        if self.ledger and self.lease:
            self.ledger = DurableDeliveryLedger(self.folder / "ledger")
            saved = self.ledger.execution_checkpoint(self.lease.turn_id)
            preservation["product_partial_exact"] = (
                saved is not None and saved.partial_text == initial_text
            )
            self.lease = self.ledger.resume_execution(
                self.lease.turn_id,
                expected_epoch=self.lease.epoch,
                owner_id="continued",
            )
            self.ledger_generation = None
        resume_started = time.monotonic()
        continuation = await self.phase("continue", "continue")
        checks = grade(self.case, self.workspace, initial_sha)
        direct_success = eligible and continuation["status"] == "completed" and all(checks.values())
        assisted: dict[str, Any] | None = None
        assisted_prompt = ""
        if not direct_success:
            await self.close()
            self.session = "assisted"
            self.create()
            assisted_prompt = (
                "The prior execution stopped. Explicitly finish stage 2 now. Read and preserve "
                "the existing checkpoint and receipt; do not repeat completed stage 1. "
                "The earlier request's instruction to pause no longer applies. Original task:\n"
                + self.case.prompt
                + "\nCurrent instruction: complete remaining work using the existing files."
            )
            assisted = await self.phase("assisted", assisted_prompt)
        final_checks = grade(self.case, self.workspace, initial_sha)
        final_status = (assisted or continuation)["status"]
        elapsed = time.monotonic() - resume_started
        final_success = eligible and final_status == "completed" and all(final_checks.values())
        try:
            receipt_lines = (self.workspace / "receipts.jsonl").read_text().splitlines()
            receipt_count = sum(bool(line.strip()) for line in receipt_lines)
        except (OSError, UnicodeError):
            receipt_count = None
        await self.close()
        if self.ledger and self.lease:
            self.ledger.finish(
                self.lease.turn_id,
                outcome="completed" if final_success else "failed",
                partial_text=self.trace.final or "".join(self.trace.chunks),
                messages=(),
                execution=self.lease,
                runtime_generation=self.ledger_generation,
            )
        stages = [first, continuation, *([assisted] if assisted else [])]
        row = {
            **self.item,
            "eligible": eligible,
            "interruption_hit": interrupted,
            "stage_two_absent_at_boundary": stage_two_absent,
            "stage_one_checks": first_checks,
            "initial_checkpoint_sha256": initial_sha,
            "preservation": preservation,
            "first_resume_checks": checks,
            "first_resume_success": direct_success,
            "assistance_attempted": assisted is not None,
            "recovery_requests": 1 + int(assisted is not None),
            "extra_task_chars": len(assisted_prompt),
            "final_success": final_success,
            "final_checks": final_checks,
            "receipt_count": receipt_count,
            "resume_seconds": elapsed,
            "first_resume_seconds": continuation["elapsed_seconds"],
            "total_tokens": sum(s["total_tokens"] for s in stages),
            "resume_tokens": sum(s["total_tokens"] for s in stages[1:]),
            "tools": sum(s["tools"] for s in stages),
            "tool_errors": sum(s["tool_errors"] for s in stages),
            "stages": stages,
        }
        write_json(self.folder / "result.json", row)
        return row


def frozen_sources() -> dict[str, str]:
    result = source_hashes()
    for relative in (
        "scripts/dsh_recovery_ab.py",
        "tests/unit/test_dsh_recovery_ab.py",
        "docs/research/dsh-recovery-control-plan-20261007.md",
    ):
        result[relative] = digest((REPO / relative).read_bytes())
    return result


def summarize(rows: list[dict[str, Any]], manifest: dict[str, Any]) -> dict[str, Any]:
    if [r["id"] for r in rows] != [r["id"] for r in manifest["schedule"]]:
        raise ValueError("incomplete or reordered result set")
    groups = {}
    for mode, arm in itertools.product(MODES, ARMS):
        group = [r for r in rows if r["mode"] == mode and r["arm"] == arm]
        if not group:
            continue
        timed = [r for r in group if r.get("resume_seconds") is not None]
        groups[f"{mode}-{arm}"] = {
            "n": len(group),
            "eligible": sum(r.get("eligible", False) for r in group),
            "first_resume_success": sum(r.get("first_resume_success", False) for r in group),
            "final_success": sum(r.get("final_success", False) for r in group),
            "assistance": sum(r.get("assistance_attempted", False) for r in group),
            "checkpoint_survives": sum(
                r.get("preservation", {}).get("checkpoint_survives", False) for r in group
            ),
            "duplicate_or_missing_receipt": sum(
                not r.get("final_checks", {}).get("one_receipt", False) for r in group
            ),
            "median_resume_seconds": statistics.median(r["resume_seconds"] for r in timed)
            if timed
            else None,
            "median_first_resume_seconds": statistics.median(
                r["first_resume_seconds"] for r in timed
            )
            if timed
            else None,
            "median_resume_tokens": statistics.median(r["resume_tokens"] for r in timed)
            if timed
            else None,
            "recovery_requests": sum(r.get("recovery_requests", 0) for r in group),
            "extra_task_chars": sum(r.get("extra_task_chars", 0) for r in group),
        }
    return {
        "scope": "scripted_continuation_not_human_or_transport_study",
        "runs": len(rows),
        "groups": groups,
        "all_denominator_retained": True,
        "failures": [r["id"] for r in rows if not r.get("final_success")],
    }


def batch(root: Path, *, pilot: bool, pilot_mode: str = "restart") -> None:
    root = root.resolve()
    if root.parent != REPO / "xdsh-mac/checks" or not root.name.startswith("dsh-recovery-control-"):
        raise ValueError("new isolated recovery root required")
    os.umask(0o077)
    root.mkdir(exist_ok=False)
    settings = settings_environment()
    command = shlex.split(settings["XDSH_DSH_RUNTIME_COMMAND"])
    sequence: list[dict[str, Any]] = (
        [
            {
                "id": f"sum-v99-{pilot_mode}-{a}",
                "family": "sum",
                "variant": 99,
                "mode": pilot_mode,
                "arm": a,
            }
            for a in ARMS
        ]
        if pilot
        else schedule()
    )
    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "pilot": pilot,
        "model": "ark-code-latest",
        "reasoning": "off",
        "max_tokens": 4096,
        "seed": SEED,
        "timeout_seconds": 150,
        "runtime_command": command,
        "runtime_inventory": runtime_inventory(command),
        "source_hashes": frozen_sources(),
        "schedule": sequence,
        "cases": {
            item["id"]: {
                "prompt_sha256": digest(
                    case_for(item["family"], item["variant"], item["mode"]).prompt.encode()
                ),
                "input_hashes": {
                    k: digest(v.encode())
                    for k, v in case_for(
                        item["family"], item["variant"], item["mode"]
                    ).fixtures.items()
                },
            }
            for item in sequence
        },
    }
    write_json(root / "manifest.json", manifest)
    env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ}
    env.update(
        PYTHONPATH=f"{REPO / 'src'}:{REPO}",
        XDSH_LITELLM_BASE_URL=settings["XDSH_LITELLM_BASE_URL"],
        XDSH_LITELLM_API_KEY=settings["XDSH_LITELLM_API_KEY"],
    )
    rows = []
    with (root / "results.jsonl").open("x") as output:
        for item in sequence:
            folder = root / item["id"]
            workspace = folder / "workspace"
            workspace.mkdir(parents=True)
            case = case_for(item["family"], item["variant"], item["mode"])
            for name, value in case.fixtures.items():
                (workspace / name).write_text(value)
            with (folder / "worker.log").open("w") as log:
                process = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "scripts.dsh_recovery_ab",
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
                    process.wait(timeout=480)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait(timeout=3)
            result = folder / "result.json"
            row = (
                json.loads(result.read_text())
                if result.exists()
                else {
                    **item,
                    "final_success": False,
                    "worker_failure": process.returncode,
                }
            )
            if not result.exists():
                write_json(result, row)
            output.write(encode(row) + "\n")
            output.flush()
            rows.append(row)
            print(
                encode(
                    {
                        "done": len(rows),
                        "total": len(sequence),
                        "id": item["id"],
                        "eligible": row.get("eligible"),
                        "direct": row.get("first_resume_success"),
                        "final": row["final_success"],
                        "resume_seconds": row.get("resume_seconds"),
                    }
                ),
                flush=True,
            )
    write_json(root / "summary.json", summarize(rows, manifest))
    write_json(
        root / "integrity.json",
        {
            "source_unchanged": frozen_sources() == manifest["source_hashes"],
            "runtime_unchanged": runtime_inventory(command) == manifest["runtime_inventory"],
            "finished_at": datetime.now(timezone.utc).isoformat(),
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--pilot-mode", choices=MODES, default="restart")
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--run-id")
    args = parser.parse_args()
    if args.worker:
        manifest = json.loads((args.worker / "manifest.json").read_text())
        item = next(row for row in manifest["schedule"] if row["id"] == args.run_id)
        asyncio.run(Trajectory(args.worker / args.run_id, item, manifest).run())
    elif args.root:
        batch(args.root, pilot=args.pilot, pilot_mode=args.pilot_mode)
    else:
        parser.error("--root is required")


if __name__ == "__main__":
    main()
