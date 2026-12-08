from __future__ import annotations

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "deploy" / "docker" / "run-science-long-task.sh"
DOCKERFILE = Path(__file__).parents[2] / "deploy" / "docker" / "Dockerfile.science-benchmark"


def _write_executable(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\nset -eu\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def _environment(tmp_path: Path) -> tuple[dict[str, str], Path, Path]:
    home = tmp_path / "home"
    config = home / ".xdsh" / "config"
    config.mkdir(parents=True)
    source_env = config / "telegram.env"
    source_env.write_text(
        "XDSH_LITELLM_API_KEY=test-placeholder\n"
        "XDSH_TELEGRAM_BOT_TOKEN=must-not-copy\n"
        "XDSH_TELEGRAM_ALLOWED_USERS=123\n",
        encoding="utf-8",
    )
    source_env.chmod(0o600)

    task_root = (
        home
        / ".xdsh"
        / "benchmarks"
        / "terminal-bench-science-v0.1.0-f81afac"
        / "sparse-network-assimilation"
    )
    (task_root / "environment" / "data").mkdir(parents=True)
    files = {
        "instruction.md": b"instruction",
        "environment/Dockerfile": b"dockerfile",
        "environment/data/check_outputs.py": b"checker",
        "environment/data/proxy.npz": b"proxy",
        "environment/data/spec.json": b"spec",
    }
    for relative, content in files.items():
        (task_root / relative).write_bytes(content)

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    docker_log = tmp_path / "docker.args"
    _write_executable(
        fake_bin / "docker",
        """
if test "$1" = "container" && test "$2" = "inspect"; then
    exit 1
fi
if test "$1" = "image" && test "$2" = "inspect"; then
    labels='0.2.2-rc.5|terminal-bench-science/sparse-network-assimilation|'
    labels="${labels}f81afac4f11048e77a15dfc8fb1dbfb897fea0ce"
    printf '%s\n' "${labels}"
    exit 0
fi
printf '%s\n' "$@" >"${XDSH_TEST_DOCKER_LOG}"
""".strip(),
    )
    _write_executable(fake_bin / "curl", "exit 0")
    _write_executable(fake_bin / "sha256sum", "exit 0")
    _write_executable(
        fake_bin / "nvidia-smi",
        """
case "$*" in
    *--query-gpu=name*) printf 'NVIDIA GeForce RTX 3090\n' ;;
    *--query-compute-apps=process_name,used_memory*) printf 'llama-server, 23150\n' ;;
    *) exit 2 ;;
esac
""".strip(),
    )
    environment = dict(os.environ)
    environment.update(
        {
            "HOME": str(home),
            "PATH": f"{fake_bin}:{environment['PATH']}",
            "XDSH_TEST_DOCKER_LOG": str(docker_log),
        }
    )
    return environment, docker_log, task_root


def test_science_launcher_runs_one_isolated_18_hour_task(tmp_path: Path) -> None:
    environment, docker_log, _ = _environment(tmp_path)

    completed = subprocess.run(
        [str(SCRIPT), "xdsh-science-benchmark:candidate", "science-18h", "18"],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )

    assert completed.returncode == 0, completed.stderr
    arguments = docker_log.read_text(encoding="utf-8").splitlines()
    joined = "\n".join(arguments)
    assert arguments[:2] == ["run", "--detach"]
    assert "com.xdsh.role=science-long-task" in arguments
    assert "com.xdsh.benchmark-derived=long-horizon" in arguments
    assert "terminal-bench-science/sparse-network-assimilation" in joined
    assert "f81afac4f11048e77a15dfc8fb1dbfb897fea0ce" in joined
    assert "no" in arguments
    assert "host" in arguments
    assert "2" in arguments
    assert "4g" in arguments
    user_index = arguments.index("--user")
    assert arguments[user_index + 1] == f"{os.getuid()}:{os.getgid()}"
    assert arguments[user_index + 1] != "0:0"
    assert "XDSH_TELEGRAM_BOT_TOKEN=" in arguments
    assert "XDSH_TELEGRAM_ALLOWED_USERS=" in arguments
    assert "XDSH_LITELLM_MODEL=qwen-3.8-27b-draft-mtp" in arguments
    assert "xdsh.ops.benchmark" in arguments
    assert "--task-timeout" in arguments
    timeout_index = arguments.index("--task-timeout")
    assert arguments[timeout_index + 1] == "0"
    idle_timeout_index = arguments.index("--stream-idle-timeout")
    assert arguments[idle_timeout_index + 1] == "900"
    assert "--status-file" in arguments
    assert "/var/run/docker.sock" not in joined
    assert "solution" not in joined
    assert "gold" not in joined
    assert "must-not-copy" not in joined
    assert "test-placeholder" not in joined

    run_root = tmp_path / "home" / ".xdsh" / "benchmarks" / "runs" / "science-18h"
    gateway_env = run_root / "gateway.env"
    assert run_root.stat().st_mode & 0o777 == 0o700
    assert gateway_env.stat().st_mode & 0o777 == 0o600
    assert gateway_env.read_text(encoding="utf-8") == (
        "XDSH_LITELLM_API_KEY=test-placeholder\n"
    )
    metadata = (run_root / "run.meta").read_text(encoding="utf-8")
    assert "expected_duration_hours=18" in metadata
    assert "hard_timeout=disabled" in metadata
    assert "stream_idle_timeout_seconds=900" in metadata


def test_science_launcher_rejects_out_of_range_duration(tmp_path: Path) -> None:
    environment, docker_log, _ = _environment(tmp_path)

    completed = subprocess.run(
        [str(SCRIPT), "xdsh-science-benchmark:candidate", "too-long", "25"],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )

    assert completed.returncode == 2
    assert "10 and 24" in completed.stderr
    assert not docker_log.exists()


def test_science_overlay_keeps_task_python_and_uses_xdsh_python_sidecar() -> None:
    content = DOCKERFILE.read_text(encoding="utf-8")

    assert "FROM ${TASK_IMAGE}" in content
    assert "FROM ${XDSH_IMAGE} AS xdsh" in content
    assert "/usr/local/bin/python3.10" in content
    assert "com.xdsh.benchmark-id" in content
    assert "solution" not in content
    assert "tests/" not in content
