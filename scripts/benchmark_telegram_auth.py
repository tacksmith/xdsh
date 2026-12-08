"""Authorize a dedicated benchmark user client; never send messages or list chats.

Run login yourself in a local terminal. API credentials come only from environment
variables; phone, code and 2FA password are entered without echo. Status never
initiates login. The session is equivalent to an account credential.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any


def credentials() -> tuple[int, str]:
    api_id = os.environ.get("XDSH_BENCH_TELEGRAM_API_ID", "")
    api_hash = os.environ.get("XDSH_BENCH_TELEGRAM_API_HASH", "")
    if not api_id.isascii() or not api_id.isdigit() or int(api_id) <= 0:
        raise ValueError("valid XDSH_BENCH_TELEGRAM_API_ID is required")
    if not re.fullmatch(r"[0-9a-fA-F]{32}", api_hash):
        raise ValueError("valid XDSH_BENCH_TELEGRAM_API_HASH is required")
    return int(api_id), api_hash


def session_path(directory: Path) -> Path:
    """Refuse links, shared directories, and existing over-permissive sessions."""
    directory = directory.absolute()
    if any(p.is_symlink() for p in (directory, *directory.parents)):
        raise ValueError("session directory must not contain symbolic links")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError("session directory must be owner-only (0700)")
    target = directory / "benchmark-user.session"
    for path in (
        target,
        directory / "benchmark-user.session-journal",
        directory / "benchmark-user.session-wal",
        directory / "benchmark-user.session-shm",
    ):
        if path.is_symlink():
            raise ValueError("session files must not be symbolic links")
        if path.exists():
            info = path.stat()
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) & 0o077
            ):
                raise ValueError("session files must be owner-only regular files")
    return target


async def authorize(client: Any, login: bool, password_error: type[Exception]) -> bool:
    """No sign-up, Bot login, dialog reads, or outbound messages."""
    await asyncio.wait_for(client.connect(), timeout=20)
    if not await asyncio.wait_for(client.is_user_authorized(), timeout=20):
        if not login:
            return False
        phone = getpass.getpass("Telegram phone number (hidden): ")
        if not re.fullmatch(r"\+[0-9]{7,15}", phone):
            raise ValueError("international phone number required")
        sent = await asyncio.wait_for(client.send_code_request(phone), timeout=30)
        code = getpass.getpass("Telegram login code (hidden): ")
        try:
            await asyncio.wait_for(
                client.sign_in(phone, code, phone_code_hash=sent.phone_code_hash), timeout=30
            )
        except password_error:
            password = getpass.getpass("Telegram 2FA password (hidden): ")
            await asyncio.wait_for(client.sign_in(password=password), timeout=30)
    me = await asyncio.wait_for(client.get_me(), timeout=20)
    if me is None or me.bot:
        raise ValueError("a Telegram user account is required, not a Bot")
    return True


async def run(directory: Path, login: bool) -> bool:
    api_id, api_hash = credentials()
    if login and not sys.stdin.isatty():
        raise ValueError("login requires your interactive local terminal")
    # Optional dependency: benchmark tooling never changes runtime dependencies.
    from telethon import TelegramClient  # type: ignore[import-not-found]
    from telethon.errors import SessionPasswordNeededError  # type: ignore[import-not-found]

    target = session_path(directory)
    if not login and not target.exists():
        return False
    previous = os.umask(0o077)
    client = None
    try:
        client = TelegramClient(
            str(target),
            api_id,
            api_hash,
            request_retries=0,
            connection_retries=0,
            auto_reconnect=False,
            flood_sleep_threshold=0,
            receive_updates=False,
        )
        client.session.save_entities = False
        return await authorize(client, login, SessionPasswordNeededError)
    finally:
        try:
            if client is not None:
                await asyncio.wait_for(client.disconnect(), timeout=10)
        finally:
            os.umask(previous)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("login", "status"))
    parser.add_argument("--state-dir", type=Path, required=True)
    args = parser.parse_args()
    # Avoid library diagnostics containing phone numbers or account details.
    logging.disable(logging.CRITICAL)
    try:
        ready = asyncio.run(run(args.state_dir, args.command == "login"))
    except (Exception, KeyboardInterrupt):
        print("Authorization unavailable. Check local credentials, permissions and connectivity.")
        raise SystemExit(1) from None
    print("authorized_user=true" if ready else "authorized_user=false")
    if not ready:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
