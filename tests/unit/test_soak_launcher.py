from __future__ import annotations

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "deploy" / "docker" / "run-local-llm-soak.sh"


def _write_executable(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\nset -eu\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


def _launcher_environment(tmp_path: Path) -> tuple[dict[str, str], Path]:
    home = tmp_path / "home"
    config = home / ".xdsh" / "config"
    config.mkdir(parents=True)
    env_file = config / "telegram.env"
    env_file.write_text(
        "XDSH_LITELLM_API_KEY=test-placeholder\n"
        "XDSH_TELEGRAM_BOT_TOKEN=test-placeholder\n"
        "XDSH_TELEGRAM_ALLOWED_USERS=123\n"
        "XDSH_DSH_RUNTIME_COMMAND=/runtime/node /runtime/dsh.js\n",
        encoding="utf-8",
    )
    env_file.chmod(0o600)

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
    printf '0.2.2-rc.5\\n'
    exit 0
fi
printf '%s\\n' "$@" >"${XDSH_TEST_DOCKER_LOG}"
""".strip(),
    )
    _write_executable(fake_bin / "curl", "exit 0")
    _write_executable(
        fake_bin / "nvidia-smi",
        """
case "$*" in
    *--query-gpu=name*) printf 'NVIDIA GeForce RTX 3090\\n' ;;
    *--query-compute-apps=process_name,used_memory*) printf 'llama-server, 23150\\n' ;;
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
    return environment, docker_log


def test_soak_launcher_is_isolated_resumable_and_local_gpu_bound(tmp_path: Path) -> None:
    environment, docker_log = _launcher_environment(tmp_path)

    completed = subprocess.run(
        [str(SCRIPT), "xdsh-telegram:soak-candidate", "acceptance-10h", "10"],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )

    assert completed.returncode == 0, completed.stderr
    arguments = docker_log.read_text(encoding="utf-8").splitlines()
    joined = "\n".join(arguments)
    assert arguments[:2] == ["run", "--detach"]
    assert "com.xdsh.role=local-llm-soak" in arguments
    assert "on-failure:3" in arguments
    assert "host" in arguments
    assert "XDSH_TELEGRAM_BOT_TOKEN=" in arguments
    assert "XDSH_TELEGRAM_ALLOWED_USERS=" in arguments
    assert "XDSH_LITELLM_BASE_URL=http://127.0.0.1:4000" in arguments
    assert "XDSH_LITELLM_MODEL=qwen-3.8-27b-draft-mtp" in arguments
    assert "python" in arguments
    assert "xdsh.ops.soak" in arguments
    assert "--duration-hours" in arguments
    assert "10" in arguments
    assert "--resume" in arguments
    assert "/var/run/docker.sock" not in joined
    assert "test-placeholder" not in joined

    run_root = tmp_path / "home" / ".xdsh" / "soak" / "acceptance-10h"
    assert run_root.is_dir()
    assert run_root.stat().st_mode & 0o777 == 0o700


def test_soak_launcher_rejects_less_than_ten_hours_before_docker(tmp_path: Path) -> None:
    environment, docker_log = _launcher_environment(tmp_path)

    completed = subprocess.run(
        [str(SCRIPT), "xdsh-telegram:soak-candidate", "too-short", "9"],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
    )

    assert completed.returncode == 2
    assert "10 and 168" in completed.stderr
    assert not docker_log.exists()
