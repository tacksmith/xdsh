from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from xdsh.telegram.state import TelegramInstanceLock, TelegramStateError


def test_preserved_process_lock_requires_a_distinct_state_checkpoint(tmp_path: Path) -> None:
    original = tmp_path / "original"
    original.mkdir()
    lock = original / "poller.lock"
    with TelegramInstanceLock(lock):
        with pytest.raises(TelegramStateError, match="owns the state root"):
            with TelegramInstanceLock(lock):
                pytest.fail("same-root candidate must not bypass the active lock")
        checkpoint = tmp_path / "checkpoint"
        shutil.copytree(original, checkpoint)
        with TelegramInstanceLock(checkpoint / "poller.lock"):
            # Copying state creates a new inode; it does not release/delete
            # the preserved process's lock or permit another original poller.
            with pytest.raises(TelegramStateError, match="owns the state root"):
                with TelegramInstanceLock(lock):
                    pytest.fail("preserved root must remain locked")
