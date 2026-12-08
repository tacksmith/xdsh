"""Provision an explicit test Bot over an SSH terminal, without echoing secrets.

Accept one hidden JSON input containing token and owner_id. Credentials are
never CLI arguments, stdout, source constants, or Docker image/environment data.
Only the caller's new ~/.xdsh child directory is writable. Existing files and
webhook-based Bots are never overwritten or reconfigured.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shlex
import stat
from pathlib import Path
from typing import cast
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root.expanduser()
    allowed = Path.home() / ".xdsh"
    if root.parent != allowed or root.resolve() != root or root.exists():
        raise SystemExit("Use a new direct child of ~/.xdsh; existing paths are refused")
    print("READY_FOR_HIDDEN_CREDENTIAL_INPUT", flush=True)
    document = json.loads(getpass.getpass("Credential JSON (hidden): "))
    token, owner = document["token"], document["owner_id"]
    if not isinstance(token, str) or re.fullmatch(r"[0-9]{6,12}:[A-Za-z0-9_-]{20,}", token) is None:
        raise SystemExit("Invalid Bot credential format")
    if isinstance(owner, bool) or not isinstance(owner, int) or owner <= 0:
        raise SystemExit("Invalid owner ID")
    opener = build_opener(ProxyHandler({"https": "http://127.0.0.1:7897"}))

    def call(method: str) -> dict[str, object]:
        request = Request(
            "https://api.telegram.org/bot" + token + "/" + method,
            data=b"{}",
            headers={"Content-Type": "application/json"},
        )
        try:
            with opener.open(request, timeout=20) as response:
                result = json.load(response)
        except HTTPError as error:
            raise SystemExit(f"Telegram HTTP {error.code}; credential not saved") from None
        except (URLError, TimeoutError, OSError):
            raise SystemExit("Telegram transport failed; credential not saved") from None
        if not result.get("ok") or not isinstance(result.get("result"), dict):
            raise SystemExit("Telegram rejected check; credential not saved")
        return cast(dict[str, object], result["result"])

    identity = call("getMe")
    if call("getWebhookInfo").get("url"):
        raise SystemExit("Bot has an existing webhook; left unchanged")
    os.umask(0o077)
    root.mkdir(mode=0o700)
    for name in ("state", "workspace", "secrets"):
        (root / name).mkdir(mode=0o700)
    target = root / "secrets" / "telegram.env"
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        stream.write("XDSH_TELEGRAM_BOT_TOKEN=" + shlex.quote(token) + "\n")
        stream.write("XDSH_TELEGRAM_ALLOWED_USERS=" + str(owner) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(
        json.dumps(
            {
                "credential_saved": True,
                "username": identity.get("username"),
                "owner_count": 1,
                "mode": oct(stat.S_IMODE(target.stat().st_mode)),
                "webhook": False,
            }
        )
    )


if __name__ == "__main__":
    main()
