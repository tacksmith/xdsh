from __future__ import annotations

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "deploy" / "systemd" / "wait-for-nvidia-ready"
DROP_IN = Path(__file__).parents[2] / "deploy" / "systemd" / "llama-local-gpu-ready.conf"


def _fake_nvidia_smi(path: Path, body: str) -> Path:
    path.write_text(f"#!/bin/sh\nset -eu\n{body}\n", encoding="utf-8")
    path.chmod(0o700)
    return path


def _run(fake: Path, **overrides: str) -> subprocess.CompletedProcess[str]:
    environment = {
        **os.environ,
        "XDSH_NVIDIA_SMI_BIN": str(fake),
        # Starting a subprocess plus the fake nvidia-smi can exceed two wall
        # seconds on a loaded macOS worker.  The probe's contract is bounded
        # retry-and-success, not a two-second SLA, so leave enough room for
        # that contract to remain deterministic under the full suite.
        "XDSH_GPU_READY_TIMEOUT_SECONDS": "5",
        "XDSH_GPU_READY_INTERVAL_SECONDS": "1",
        "XDSH_GPU_READY_INDEX": "0",
        "XDSH_GPU_READY_MIN_FREE_MIB": "23000",
        **overrides,
    }
    return subprocess.run(
        ["bash", str(SCRIPT)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
        env=environment,
    )


def test_gpu_readiness_accepts_a_ready_device(tmp_path: Path) -> None:
    fake = _fake_nvidia_smi(tmp_path / "nvidia-smi", "printf '24000\\n'")

    completed = _run(fake)

    assert completed.returncode == 0
    assert completed.stdout == "XDSH GPU readiness: GPU 0 ready (24000 MiB free)\n"
    assert completed.stderr == ""


def test_gpu_readiness_retries_then_succeeds(tmp_path: Path) -> None:
    count = tmp_path / "count"
    fake = _fake_nvidia_smi(
        tmp_path / "nvidia-smi",
        f'count=$(cat "{count}" 2>/dev/null || printf 0)\n'
        f'count=$((count + 1))\nprintf "%s" "$count" > "{count}"\n'
        "if [ \"$count\" -lt 2 ]; then exit 1; fi\nprintf '24000\\n'",
    )

    completed = _run(fake)

    assert completed.returncode == 0
    assert count.read_text(encoding="utf-8") == "2"


def test_gpu_readiness_fails_closed_when_memory_stays_low(tmp_path: Path) -> None:
    fake = _fake_nvidia_smi(tmp_path / "nvidia-smi", "printf '22000\\n'")

    completed = _run(fake, XDSH_GPU_READY_TIMEOUT_SECONDS="1")

    assert completed.returncode == 1
    assert "did not reach 23000 MiB free within 1 seconds" in completed.stderr


def test_gpu_readiness_rejects_unbounded_configuration(tmp_path: Path) -> None:
    fake = _fake_nvidia_smi(tmp_path / "nvidia-smi", "exit 99")

    completed = _run(fake, XDSH_GPU_READY_TIMEOUT_SECONDS="unlimited")

    assert completed.returncode == 2
    assert completed.stderr == "XDSH GPU readiness: invalid timeout\n"


def test_systemd_drop_in_uses_the_bounded_xdsh_owned_probe() -> None:
    text = DROP_IN.read_text(encoding="utf-8")

    assert "ExecStartPre=%h/.xdsh/bin/wait-for-nvidia-ready" in text
    assert "XDSH_GPU_READY_TIMEOUT_SECONDS=120" in text
    assert "XDSH_GPU_READY_MIN_FREE_MIB=23000" in text
    assert "/bin/sh" not in text
