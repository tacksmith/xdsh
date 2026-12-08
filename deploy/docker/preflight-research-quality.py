"""Offline installed-wheel checks in an isolated, credential-free container."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import struct
import tempfile
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path

import xdsh
from xdsh.core.artifact_acceptance import capture_acceptance
from xdsh.core.events import ErrorEvent, FinishEvent, RunnerEventT
from xdsh.core.method_evidence import MethodEvidenceError, verified_call
from xdsh.core.product_control import ProductSessionControl
from xdsh.core.run_guard import GuardedRunner
from xdsh.core.skills import ensure_builtin_skills


class NoArtifactsRunner:
    async def run(self, task: str, *, session_id: str, cwd: Path,
                  **options: object) -> AsyncIterator[RunnerEventT]:
        yield FinishEvent(session_id=session_id, reason="completed", final_text="Claimed success")

    async def close(self) -> None:
        pass

    async def reset(self, session_id: str) -> None:
        pass

    async def cancel(self, session_id: str) -> bool:
        return False


async def checks(wheel: Path, expected: str) -> None:
    assert hashlib.sha256(wheel.read_bytes()).hexdigest() == expected
    installed = Path(xdsh.__file__).parent
    with zipfile.ZipFile(wheel) as archive:
        names = [n for n in archive.namelist() if n.startswith("xdsh/") and not n.endswith("/")]
        for name in names:
            assert (installed / name.removeprefix("xdsh/")).read_bytes() == archive.read(name)
    with tempfile.TemporaryDirectory(prefix="research-preflight-") as temporary:
        root = Path(temporary)
        before = Path.cwd()
        os.chdir(root)
        try:
            calls: list[bool] = []

            def method(*, center: bool = True) -> int:
                calls.append(center)
                return 7

            try:
                verified_call(method, {"center": False}, "receipt.json")
            except MethodEvidenceError:
                pass
            else:
                raise AssertionError("implicit-default mismatch was not blocked")
            assert not calls
            assert json.loads((root / "receipt.json").read_text())["outcome"] == "blocked"
            assert verified_call(method, {"center": False}, "receipt.json", center=False) == 7
            assert calls == [False]
            assert json.loads((root / "receipt.json").read_text())["outcome"] == "returned"
        finally:
            os.chdir(before)

        contract = "XDSH-VERIFY: " + json.dumps({"unchanged": [], "json": [{
            "path": "summary.json", "numbers": {"/threshold": {"minimum": 0, "maximum": 1}},
        }], "arrays": [{"path": "scores.npy", "shape": [3], "nonconstant": True}]})
        snapshot = capture_acceptance(contract, root)
        assert snapshot is not None

        def scores(values: list[float]) -> None:
            header = repr({"descr": "<f8", "fortran_order": False, "shape": (3,)}).encode()
            header += b" " * ((-10 - len(header) - 1) % 64) + b"\n"
            (root / "scores.npy").write_bytes(
                b"\x93NUMPY\x01\x00" + struct.pack("<H", len(header))
                + header + struct.pack("<3d", *values))

        scores([0.2] * 3)
        (root / "summary.json").write_text('{"threshold":null}')
        failures = snapshot.verify()
        assert "array_invalid:scores.npy" in failures
        assert "number_mismatch:summary.json:/threshold" in failures
        scores([0.1, 0.2, 0.3])
        (root / "summary.json").write_text('{"threshold":0.3}')
        assert not snapshot.verify()

        prepared = ProductSessionControl(root / "state").prepare_task(
            "isolated", "Please reproduce the paper analysis.", workspace=root)
        runner = GuardedRunner(NoArtifactsRunner())
        try:
            events = [event async for event in runner.run(
                prepared.task, session_id="isolated", cwd=root)]
        finally:
            await runner.close()
        assert any(isinstance(e, ErrorEvent) and e.code == "ACCEPTANCE_FAILED" for e in events)
        assert isinstance(events[-1], FinishEvent) and events[-1].reason == "error"
        assert events[-1].final_text == "Claimed success"
        first = ensure_builtin_skills(root / "skills-check")
        second = ensure_builtin_skills(root / "skills-check")
        assert first.ready and second.ready and len(second.verified) == 16
        print(json.dumps({"passed": True, "package_files": len(names), "skills": 16,
                          "method_defaults": "checked", "numeric_failures": "rejected",
                          "unverified_completion": "rejected", "partial_answer": "retained"}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    options = parser.parse_args()
    asyncio.run(checks(options.wheel, options.sha256))
