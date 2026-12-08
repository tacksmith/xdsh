"""One-off approved 1080 test-bot rollback after a failed shadow latency gate.

No credentials are read or printed. The retained pre-shadow container shares
the original mounts; user sessions are preserved. Refuse busy or unexpected state.
"""

import json
import subprocess


def main() -> None:
    name = "xdsh-tg-rc2-test"
    rollback = name + "-before-decision-shadow-20260919"
    retained = name + "-shadow-disabled-20260919"
    specs = json.loads(subprocess.check_output(["docker", "inspect", name, rollback]))
    current, previous = specs
    if (current["Config"]["Image"] != "xdsh-test:0.2.2-rc.5-decision-shadow-final2-20260919"
            or previous["Config"]["Image"] != "xdsh-test:0.2.2-rc.5-long-task-polling-p0-20260919"
            or previous["State"]["Running"]):
        raise SystemExit("Unexpected containers; no change made")
    if current["Mounts"] != previous["Mounts"]:
        raise SystemExit("Mount mismatch; no change made")
    count = subprocess.check_output([
        "docker", "exec", name, "python3", "-c",
        "import sqlite3; "
        "c=sqlite3.connect('file:/state/telegram/delivery/ledger.sqlite3?mode=ro',uri=True); "
        "print(c.execute(\"select count(*) from turns where status='running'\").fetchone()[0])",
    ], text=True).strip()
    if count != "0":
        raise SystemExit("Active task; no change made")
    subprocess.run(["docker", "stop", "--timeout", "30", name], check=True)
    subprocess.run(["docker", "rename", name, retained], check=True)
    try:
        subprocess.run(["docker", "rename", rollback, name], check=True)
        subprocess.run(["docker", "start", name], check=True)
    except subprocess.CalledProcessError:
        # Restore the working shadow image if starting the rollback fails.
        subprocess.run(["docker", "stop", name], check=False, capture_output=True)
        subprocess.run(["docker", "rename", name, rollback], check=False, capture_output=True)
        subprocess.run(["docker", "rename", retained, name], check=True)
        subprocess.run(["docker", "start", name], check=True)
        raise SystemExit("Rollback failed; prior shadow image restored") from None
    print("Rules baseline restored; shadow container retained; shared state preserved")


if __name__ == "__main__":
    main()
