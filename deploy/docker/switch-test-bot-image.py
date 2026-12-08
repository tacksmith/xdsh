"""Atomically switch only the Ubuntu1080 RC2 test Bot with rollback.

The script copies the existing container's deployment contract in-memory. It
never prints environment values. The old container remains stopped as the
explicit rollback point. If the replacement cannot start, the old container is
restored under the canonical name and restarted.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from pathlib import Path
from typing import Any, cast

_NAME = "xdsh-tg-rc2-test"
_IMAGE = re.compile(r"^xdsh-test:0\.2\.2-rc\.5-[a-z0-9][a-z0-9._-]{0,100}$")
_DEFAULT_TMPFS = "rw,noexec,nosuid,nodev,size=512m,mode=1777"
_EXECUTION_PROBE = r"""
const fs = require('node:fs');
const os = require('node:os');
const {spawnSync} = require('node:child_process');
const root = fs.mkdtempSync(os.tmpdir() + '/xdsh-cutover-probe-');
try {
  const result = spawnSync('/bin/bash', ['--noprofile', '--norc', '-c',
    'printf XDSH_EXEC_READY'], {cwd: root, encoding: 'utf8', timeout: 10000});
  if (result.status !== 0 || result.stdout !== 'XDSH_EXEC_READY')
    throw new Error('Execution readiness failed');
} finally {
  fs.rmdirSync(root);
}
"""


def command(*args: str, output: bool = False) -> str:
    result = subprocess.run(
        ["docker", *args], check=True,
        stdout=subprocess.PIPE if output else subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    return result.stdout.strip() if output else ""


def inspect(name: str) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(command("inspect", name, output=True))[0])


def state_source(spec: dict[str, Any]) -> Path:
    state = next(
        mount for mount in spec["Mounts"]
        if mount["Type"] == "bind" and mount["Destination"] == "/state"
    )
    return Path(state["Source"])


def assert_cutover_safe(spec: dict[str, Any], stale_after: int | None) -> None:
    pending = command(
        "exec", _NAME, "python3", "-c",
        "import sqlite3,time,json;from pathlib import Path;"
        "c=sqlite3.connect('file:/state/telegram/delivery/ledger.sqlite3?mode=ro',uri=True);"
        "p=Path('/state/telegram/jobs/board.sqlite3');"
        "j=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True) if p.exists() else None;"
        "n=j.execute(\"select count(*) from jobs where status in ('running','queued')\")"
        ".fetchone()[0] if j else 0;"
        "print(json.dumps([c.execute(\"select count(*) from queue_items where status='queued'\")"
        ".fetchone()[0],c.execute(\"select count(*) from outbox where status in "
        "('pending','sending') and updated_at>?\",(time.time()-180,)).fetchone()[0],n]))",
        output=True,
    )
    if json.loads(pending) != [0, 0, 0]:
        raise SystemExit("Test Bot has queued tasks or recent deliveries; cutover refused")
    raw = command(
        "exec", _NAME, "python3", "-c",
        "import sqlite3;"
        "c=sqlite3.connect('file:/state/telegram/delivery/ledger.sqlite3?mode=ro',uri=True);"
        "import json;"
        "print(json.dumps(c.execute(\"select id,updated_at,length(partial_text) "
        "from turns where status='running'\").fetchall()))",
        output=True,
    )
    rows = cast(list[list[object]], json.loads(raw))
    if not rows:
        return
    if stale_after is None:
        raise SystemExit("Test Bot has an active task; cutover refused")
    cutoff = time.time() - stale_after
    if any(not isinstance(row[1], int | float) or row[1] > cutoff for row in rows):
        raise SystemExit("Test Bot has a recent active task; cutover refused")
    sessions = state_source(spec) / "dsh-home" / "sessions"
    mtimes = [path.stat().st_mtime for path in sessions.rglob("session.jsonl")]
    if not mtimes or max(mtimes) > cutoff:
        raise SystemExit("DSH session activity is recent; stale recovery refused")
    if any(not isinstance(row[2], int) or row[2] < 0 for row in rows):
        raise SystemExit("Stale turn partial-output metadata is invalid")


def create_args(
    spec: dict[str, Any], *, name: str, image: str, progress_seconds: int | None = None,
) -> list[str]:
    if progress_seconds is not None and not 1 <= progress_seconds <= 300:
        raise ValueError("Progress interval must be 1-300 seconds")
    host = spec["HostConfig"]
    config = spec["Config"]
    restart_policy = (host.get("RestartPolicy") or {}).get("Name", "no") or "no"
    if restart_policy not in {"no", "unless-stopped"}:
        raise SystemExit("Restart policy requires review to keep rollback containers stopped")
    args = [
        "create", "--name", name, "--read-only", "--user", "1000:1000",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
        "--cpus", "2", "--memory", "4g", "--pids-limit", "512",
        "--restart", restart_policy, "--log-opt", "max-size=10m", "--log-opt", "max-file=2",
        "--network", host["NetworkMode"],
    ]
    # A previous deployment may have used a writable image root without any
    # tmpfs. Copying that empty configuration while forcing --read-only breaks
    # every official DSH subprocess at mkdtemp(), even while heartbeat is healthy.
    # Never reuse a host /tmp bind or silently shadow an operator-owned mount.
    if any(mount["Destination"] == "/tmp" for mount in spec["Mounts"]):
        raise SystemExit("Explicit /tmp mounts require a separate audited migration")
    tmpfs = dict(host.get("Tmpfs") or {})
    tmpfs.setdefault("/tmp", _DEFAULT_TMPFS)
    if "ro" in tmpfs["/tmp"].split(","):
        raise SystemExit("A read-only /tmp cannot support DSH subprocess execution")
    for key, value in tmpfs.items():
        args += ["--tmpfs", key + ":" + value]
    for item in host.get("ExtraHosts") or []:
        args += ["--add-host", item]
    for mount in spec["Mounts"]:
        if mount["Type"] != "bind":
            raise SystemExit("Only audited bind mounts may be copied")
        value = f"type=bind,src={mount['Source']},dst={mount['Destination']}"
        args += ["--mount", value + ("" if mount["RW"] else ",readonly")]
    # Values stay inside Docker argv on the remote host and are never printed.
    progress_keys = {"XDSH_TELEGRAM_PROGRESS_INTERVAL_SECONDS",
                     "XDSH_TELEGRAM_PROGRESS_HEARTBEAT_SECONDS"}
    for value in config.get("Env") or []:
        if progress_seconds is not None and value.partition("=")[0] in progress_keys:
            continue
        args += ["--env", value]
    if progress_seconds is not None:
        for key in sorted(progress_keys):
            args += ["--env", f"{key}={progress_seconds}"]
    entrypoint = config.get("Entrypoint") or []
    cmd = config.get("Cmd") or []
    if entrypoint:
        args += ["--entrypoint", entrypoint[0], image, *entrypoint[1:], *cmd]
    else:
        args += ["--entrypoint", "", image, *cmd]
    return args


def heartbeat_path(spec: dict[str, Any]) -> Path:
    return state_source(spec) / "telegram" / "heartbeat"


def assert_execution_ready(name: str) -> None:
    """Probe temporary allocation and a child process; no model or Bot request."""
    command("exec", name, "node", "-e", _EXECUTION_PROBE)


def wait_for_heartbeat(path: Path, *, after: float, seconds: int = 60) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if path.stat().st_mtime > after:
                return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError("replacement heartbeat did not become fresh within 60 seconds")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--rollback-name", required=True)
    parser.add_argument("--progress-seconds", type=int, choices=range(1, 301))
    parser.add_argument(
        "--recover-stale-after-seconds", type=int,
        help="Allow startup reconciliation only when ledger and every DSH session are this stale",
    )
    args = parser.parse_args()
    if _IMAGE.fullmatch(args.image) is None:
        raise SystemExit("Image tag is outside the RC2 test namespace")
    if not re.fullmatch(r"xdsh-tg-rc2-test-before-[a-z0-9][a-z0-9._-]{0,80}",
                        args.rollback_name):
        raise SystemExit("Rollback name is outside the test Bot namespace")
    if args.recover_stale_after_seconds is not None and not (
        600 <= args.recover_stale_after_seconds <= 86_400
    ):
        raise SystemExit("Stale recovery threshold must use 600-86400 seconds")
    try:
        inspect(args.rollback_name)
    except subprocess.CalledProcessError:
        pass
    else:
        raise SystemExit("Rollback container name already exists; refusing overwrite")
    command("image", "inspect", args.image)
    spec = inspect(_NAME)
    assert_cutover_safe(spec, args.recover_stale_after_seconds)
    candidate = _NAME + "-candidate"
    try:
        inspect(candidate)
    except subprocess.CalledProcessError:
        pass
    else:
        raise SystemExit("Candidate container name already exists; inspect it manually")
    command(*create_args(spec, name=candidate, image=args.image,
                         progress_seconds=args.progress_seconds))
    stopped = False
    renamed = False
    try:
        # Re-check immediately before the only interruption window.
        assert_cutover_safe(spec, args.recover_stale_after_seconds)
        command("stop", "--time", "30", _NAME)
        stopped = True
        command("rename", _NAME, args.rollback_name)
        renamed = True
        command("rename", candidate, _NAME)
        command("start", _NAME)
        wait_for_heartbeat(heartbeat_path(spec), after=time.time())
        assert_execution_ready(_NAME)
    except BaseException:
        # Keep a failed candidate for diagnosis, but recover the canonical Bot.
        try:
            failed = _NAME + "-failed-answer-style"
            if renamed:
                with subprocess.Popen(
                    ["docker", "stop", "--time", "5", _NAME],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                ) as process:
                    process.wait(timeout=10)
                command("rename", _NAME, failed)
                command("rename", args.rollback_name, _NAME)
                command("start", _NAME)
            elif stopped:
                command("start", _NAME)
        finally:
            raise
    print("Test Bot switched; heartbeat and execution ready; previous container retained stopped")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        # Docker argv contains inherited environment values. Never emit its
        # CalledProcessError repr/traceback or the daemon's unfiltered stderr.
        raise SystemExit("Docker operation failed; command and environment withheld") from None
