"""Cutover is idle-only, and optional clock changes never touch credentials."""

import json
import runpy
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest


def test_offline_overlay_installs_executable_artifact_checker_entrypoint() -> None:
    directory = Path(__file__).resolve().parents[2] / "deploy/docker"
    wrapper = directory / "xdsh-verify-entry.py"
    assert wrapper.is_file()
    assert (
        "COPY --chmod=0555 xdsh-verify-entry.py /usr/local/bin/xdsh-verify"
        in (directory / "Dockerfile.rc2-offline-overlay").read_text()
    )
    result = subprocess.run(
        [sys.executable, str(wrapper), "--example"], capture_output=True, text=True,
        check=True, timeout=10,
    )
    assert json.loads(result.stdout)["arrays"][0]["shape"] == [None, 2]


@pytest.mark.parametrize("policy", ["no", "unless-stopped"])
def test_cutover_preserves_persistent_restart_policy(policy: str) -> None:
    spec = {"HostConfig": {"NetworkMode": "isolated", "RestartPolicy": {"Name": policy}},
            "Config": {}, "Mounts": []}
    args = module()["create_args"](spec, name="candidate", image="image")
    assert args[args.index("--restart") + 1] == policy


def test_cutover_refuses_always_restart_rollback_risk() -> None:
    spec = {"HostConfig": {"NetworkMode": "isolated", "RestartPolicy": {"Name": "always"}},
            "Config": {}, "Mounts": []}
    with pytest.raises(SystemExit, match="Restart policy"):
        module()["create_args"](spec, name="candidate", image="image")


def module() -> dict[str, Any]:
    return runpy.run_path(str(Path(__file__).resolve().parents[2]
                             / "deploy/docker/switch-test-bot-image.py"))


def test_progress_override_is_exact_and_other_environment_is_preserved() -> None:
    spec = {"HostConfig": {"NetworkMode": "isolated"}, "Mounts": [], "Config": {
        "Env": ["XDSH_TELEGRAM_PROGRESS_INTERVAL_SECONDS=20",
                "XDSH_TELEGRAM_PROGRESS_HEARTBEAT_SECONDS=30", "KEEP=unchanged"],
        "Entrypoint": ["python", "entry.py"], "Cmd": ["bot.py"],
    }}
    create = module()["create_args"]
    args = create(spec, name="candidate", image="image", progress_seconds=1)
    assert "XDSH_TELEGRAM_PROGRESS_INTERVAL_SECONDS=1" in args
    assert "XDSH_TELEGRAM_PROGRESS_HEARTBEAT_SECONDS=1" in args
    assert "KEEP=unchanged" in args
    assert not any("=20" in arg or "=30" in arg for arg in args)
    preserved = create(spec, name="candidate", image="image")
    assert "XDSH_TELEGRAM_PROGRESS_INTERVAL_SECONDS=20" in preserved
    assert args[-4:] == ["python", "image", "entry.py", "bot.py"]


@pytest.mark.parametrize("pending", ("[1, 0, 0]", "[0, 1, 0]", "[0, 0, 1]"))
def test_cutover_refuses_queue_and_recent_delivery(pending: str) -> None:
    check = module()["assert_cutover_safe"]
    check.__globals__["command"] = lambda *args, **kwargs: pending
    with pytest.raises(SystemExit, match="queued tasks or recent deliveries"):
        check({}, None)


def test_cutover_refuses_running_turn_and_allows_idle() -> None:
    check = module()["assert_cutover_safe"]
    outputs = iter(("[0, 0, 0]", '[["active", 123, 10]]'))
    check.__globals__["command"] = lambda *args, **kwargs: next(outputs)
    with pytest.raises(SystemExit, match="active task"):
        check({}, None)
    outputs = iter(("[0, 0, 0]", "[]"))
    check({}, None)


@pytest.mark.parametrize("host_tmpfs", ({}, {"Tmpfs": None}, {"Tmpfs": {}}))
def test_readonly_candidate_always_has_private_writable_tmp(host_tmpfs: dict[str, Any]) -> None:
    spec = {"HostConfig": {"NetworkMode": "isolated", **host_tmpfs},
            "Mounts": [], "Config": {}}
    args = module()["create_args"](spec, name="candidate", image="image")
    assert "--read-only" in args
    assert "--cap-drop" in args and "ALL" in args
    mounts = [args[index + 1] for index, value in enumerate(args) if value == "--tmpfs"]
    assert "/tmp:rw,noexec,nosuid,nodev,size=512m,mode=1777" in mounts
    assert sum(value.startswith("/tmp:") for value in mounts) == 1


def test_existing_tmpfs_limits_and_other_mounts_are_preserved() -> None:
    tmpfs = {"/tmp": "rw,noexec,nosuid,nodev,size=128m,mode=1777",
             "/scratch": "rw,size=16m,mode=0700"}
    spec: dict[str, Any] = {"HostConfig": {"NetworkMode": "isolated", "Tmpfs": tmpfs},
                            "Mounts": [], "Config": {}}
    args = module()["create_args"](spec, name="candidate", image="image")
    assert "/tmp:" + tmpfs["/tmp"] in args
    assert "/scratch:" + tmpfs["/scratch"] in args
    assert spec["HostConfig"]["Tmpfs"] == tmpfs


def test_cutover_rejects_readonly_tmpfs_instead_of_marking_bot_ready() -> None:
    spec = {"HostConfig": {"NetworkMode": "isolated", "Tmpfs": {"/tmp": "ro,size=64m"}},
            "Mounts": [], "Config": {}}
    with pytest.raises(SystemExit, match="/tmp"):
        module()["create_args"](spec, name="candidate", image="image")


def test_tmp_bind_mount_is_not_silently_replaced() -> None:
    spec = {"HostConfig": {"NetworkMode": "isolated"},
            "Mounts": [{"Type": "bind", "Source": "/operator-tmp", "Destination": "/tmp",
                        "RW": False}], "Config": {}}
    with pytest.raises(SystemExit, match="/tmp"):
        module()["create_args"](spec, name="candidate", image="image")


def test_execution_failure_after_heartbeat_restores_previous_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main = module()["main"]
    namespace = main.__globals__
    calls: list[tuple[str, ...]] = []
    canonical = "xdsh-tg-rc2-test"
    rollback = canonical + "-before-tmp-test"

    def inspect(name: str) -> dict[str, Any]:
        if name != canonical:
            raise subprocess.CalledProcessError(1, "docker inspect")
        return {"HostConfig": {"NetworkMode": "isolated"}, "Mounts": [], "Config": {}}

    def command(*args: str, **kwargs: object) -> str:
        calls.append(args)
        if args[:2] == ("exec", canonical):
            raise subprocess.CalledProcessError(1, "execution readiness")
        return ""

    @contextmanager
    def stopped(*args: object, **kwargs: object) -> Iterator[SimpleNamespace]:
        yield SimpleNamespace(wait=lambda timeout: 0)

    monkeypatch.setattr(sys, "argv", ["switch", "--image", "xdsh-test:0.2.2-rc.5-test",
                                    "--rollback-name", rollback])
    monkeypatch.setattr(subprocess, "Popen", stopped)
    namespace.update(inspect=inspect, command=command,
                     assert_cutover_safe=lambda *args: None,
                     heartbeat_path=lambda spec: Path("/unused"),
                     wait_for_heartbeat=lambda *args, **kwargs: None)
    with pytest.raises(subprocess.CalledProcessError):
        main()
    assert ("exec", canonical, "node", "-e", namespace["_EXECUTION_PROBE"]) in calls
    assert ("rename", rollback, canonical) in calls
    assert calls[-1] == ("start", canonical)
