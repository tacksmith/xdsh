"""Read-only interactive-container preflight; never emits user task content."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

from xdsh.telegram.state import TelegramState


def main() -> None:
    root = Path("/state")
    ledger = root / "telegram" / "delivery" / "ledger.sqlite3"
    connection = sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)
    counts = {}
    for table, statuses in (
        ("turns", ("running",)),
        ("queue_items", ("queued",)),
        ("outbox", ("pending", "sending")),
    ):
        counts[table] = {
            status: connection.execute(
                f"SELECT COUNT(*) FROM {table} WHERE status = ?", (status,),
            ).fetchone()[0]
            for status in statuses
        }
    recent_outbox = connection.execute(
        "SELECT COUNT(*) FROM outbox WHERE status IN ('pending','sending') AND updated_at > ?",
        (time.time() - 180,),
    ).fetchone()[0]
    connection.close()
    jobs_path = root / "telegram" / "jobs" / "board.sqlite3"
    active_jobs = 0
    if jobs_path.exists():
        with sqlite3.connect(jobs_path.as_uri() + "?mode=ro", uri=True) as jobs:
            active_jobs = jobs.execute(
                "SELECT COUNT(*) FROM jobs WHERE status IN ('running','queued')"
            ).fetchone()[0]
    processes = []
    for path in Path("/proc").iterdir():
        if not path.name.isdigit() or int(path.name) == os.getpid():
            continue
        try:
            args = (path / "cmdline").read_bytes().split(b"\0")
            executable = Path(args[0].decode()).name
            # No argv is printed: it could hold commands, prompts or credentials.
            role = "other"
            if b"xdsh.telegram.service" in args:
                role = "telegram"
            elif any(b"packaged-bin.js" in arg for arg in args):
                role = "dsh-runtime"
            elif executable == "docker-init":
                role = "init"
            processes.append({"pid": int(path.name), "executable": executable, "role": role})
        except (OSError, UnicodeError):
            continue
    print(json.dumps({
        "active": counts, "recent_outbox": recent_outbox,
        "active_jobs": active_jobs,
        "heartbeat_age_seconds": round(TelegramState(root).heartbeat_age(), 2),
        "providers_enabled": bool(os.environ.get("XDSH_PROVIDERS_ROOT")),
        "processes": processes,
    }, sort_keys=True))
    # Historical ambiguous records are preserved for the normal startup
    # reconciler, never deleted or manually marked delivered. They must not
    # make an otherwise idle service permanently undeployable.
    if (counts["turns"]["running"] or counts["queue_items"]["queued"]
            or recent_outbox or active_jobs):
        raise SystemExit(3)


if __name__ == "__main__":
    main()
