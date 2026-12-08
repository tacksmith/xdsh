from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

import pytest

from xdsh.ops.canary import (
    CanaryController,
    CanaryError,
    CanaryRequest,
    CanaryTarget,
    DockerResult,
    build_docker_run_command,
    parse_image_inspect,
    validate_canary_env_file,
    validate_candidate_image,
    validate_loopback_url,
)


def _request(tmp_path: Path, *, run_id: str = "alpha2-test") -> CanaryRequest:
    home = tmp_path / "home"
    root = home / ".xdsh"
    config = root / "config"
    config.mkdir(parents=True, mode=0o700)
    root.chmod(0o700)
    env_file = config / f"telegram-canary-{run_id}.env"
    env_file.write_text("synthetic-values-never-read-by-xdsh\n", encoding="utf-8")
    env_file.chmod(0o600)
    return CanaryRequest(
        root=root,
        image="xdsh-telegram:dsh-alpha2-compat-test",
        env_file=env_file,
        run_id=run_id,
        model="ark-code-latest",
        home=home,
        uid=os.getuid(),
        gid=os.getgid(),
    )


def test_canary_request_rejects_production_image_and_shared_env(tmp_path: Path) -> None:
    request = _request(tmp_path)
    with pytest.raises(CanaryError, match="production/latest"):
        validate_candidate_image("xdsh-telegram:latest")
    with pytest.raises(CanaryError, match="production/latest"):
        validate_candidate_image("xdsh-telegram:0.2.2-rc.5")
    with pytest.raises(CanaryError, match="production/latest"):
        validate_candidate_image("xdsh-telegram:0.2.2rc5")
    with pytest.raises(CanaryError, match="preview/candidate"):
        validate_candidate_image("xdsh-telegram:stable")

    production_env = request.root / "config" / "telegram.env"
    production_env.write_text("not-read\n", encoding="utf-8")
    production_env.chmod(0o600)
    with pytest.raises(CanaryError, match="telegram-canary"):
        validate_canary_env_file(production_env, root=request.root)


def test_canary_request_rejects_non_loopback_proxy_and_reserved_root(tmp_path: Path) -> None:
    request = _request(tmp_path)
    with pytest.raises(CanaryError, match="loopback"):
        validate_loopback_url("http://10.0.0.5:7895")
    with pytest.raises(CanaryError, match="credentials"):
        validate_loopback_url("http://user:pass@127.0.0.1:7895")
    with pytest.raises(CanaryError, match="reserved"):
        CanaryRequest(
            root=request.root / ".xclaude",
            image=request.image,
            env_file=request.env_file,
            run_id="bad-root",
            home=tmp_path / "home",
        )


def test_canary_command_is_non_root_and_has_separate_mounts(tmp_path: Path) -> None:
    request = _request(tmp_path)
    image = parse_image_inspect(
        "sha256:" + "a" * 64 + "\t" + f"{request.uid}:{request.gid}\t"
        "xdsh-telegram@sha256:" + "b" * 64 + "\t0.2.2-rc.5",
        expected_user=f"{request.uid}:{request.gid}",
        expected_dsh_version=request.expected_dsh_version,
    )
    command = build_docker_run_command(request, image)
    assert command[0:2] == ("docker", "run")
    assert "--pull=never" in command
    assert "--read-only" in command
    assert command[command.index("--user") + 1] == f"{request.uid}:{request.gid}"
    assert "--cap-drop" in command and command[command.index("--cap-drop") + 1] == "ALL"
    assert "--network" in command and command[command.index("--network") + 1] == "host"
    assert "--name" in command and request.container_name in command
    assert command[command.index("--name") + 1] != "xdsh-telegram"
    assert str(request.state_root) in " ".join(command)
    assert str(request.workspace_root) in " ".join(command)
    assert "synthetic-values-never-read-by-xdsh" not in " ".join(command)


class _FakeDocker:
    def __init__(self, request: CanaryRequest, image_id: str) -> None:
        self.request = request
        self.image_id = image_id
        self.calls: list[tuple[str, ...]] = []
        self.running = False

    def __call__(
        self,
        args: Sequence[str],
        _timeout: float,
        check: bool,
    ) -> DockerResult:
        call = tuple(args)
        self.calls.append(call)
        if call[:2] == ("image", "inspect"):
            return DockerResult(
                0,
                f"{self.image_id}\t{self.request.uid}:{self.request.gid}\t"
                "\t0.2.2-rc.5",
            )
        if call[:2] == ("container", "inspect") and "--format" not in call:
            return DockerResult(0 if self.running else 1)
        if call[:2] == ("container", "inspect") and "--format" in call:
            if not self.running:
                return DockerResult(1)
            return DockerResult(
                0,
                f"telegram-canary\t{self.request.run_id}\trunning\t{self.image_id}\n",
            )
        if call[:1] == ("run",):
            self.running = True
            return DockerResult(0, "container-id\n")
        if call[:1] == ("stop",):
            self.running = False
            return DockerResult(0, "")
        if call[:3] == ("container", "rm", "--force"):
            self.running = False
            return DockerResult(0, "")
        if check:
            return DockerResult(1, stderr="unexpected fake docker call")
        return DockerResult(1)


def test_canary_lifecycle_records_running_and_rollback_without_production_touch(
    tmp_path: Path,
) -> None:
    request = _request(tmp_path)
    image_id = "sha256:" + "c" * 64
    fake = _FakeDocker(request, image_id)
    controller = CanaryController(docker=fake, clock=lambda: 1_700_000_000.0)

    with pytest.raises(CanaryError, match="confirm"):
        controller.start(request)
    started = controller.start(request, confirm=True)
    assert started["status"] == "running"
    assert started["container"] == request.container_name
    assert request.manifest_path.stat().st_mode & 0o777 == 0o600
    assert request.manifest_path.read_text(encoding="utf-8").find("synthetic-values") == -1

    target = CanaryTarget(request.root, request.run_id, home=request.home)
    status = controller.status(target)
    assert status["container_status"] == "running"
    rolled_back = controller.rollback(target, confirm=True)
    assert rolled_back["status"] == "rolled_back"
    assert fake.running is False
    assert all(
        call[call.index("--name") + 1] != "xdsh-telegram"
        for call in fake.calls
        if "--name" in call
    )
    assert all(
        not (call[:2] == ("container", "inspect") and "--format" not in call)
        for call in fake.calls
    )


def test_canary_status_fails_closed_when_docker_daemon_is_unavailable(
    tmp_path: Path,
) -> None:
    request = _request(tmp_path, run_id="daemon-check")
    image_id = "sha256:" + "d" * 64
    fake = _FakeDocker(request, image_id)
    controller = CanaryController(docker=fake)
    controller.start(request, confirm=True)

    def unavailable(
        args: Sequence[str], timeout: float, check: bool
    ) -> DockerResult:
        if args[:2] == ("container", "inspect") and "--format" in args:
            return DockerResult(125, stderr="daemon unavailable")
        return fake(args, timeout, check)

    with pytest.raises(CanaryError, match="could not inspect"):
        CanaryController(docker=unavailable).status(
            CanaryTarget(request.root, request.run_id, home=request.home)
        )


def test_dockerfile_publishes_the_runtime_attestation_label() -> None:
    dockerfile = Path(__file__).parents[2] / "deploy" / "docker" / "Dockerfile"
    content = dockerfile.read_text(encoding="utf-8")
    assert 'com.xdsh.dsh-runtime-version="${DSH_RUNTIME_VERSION}"' in content
