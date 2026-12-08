import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

spec = importlib.util.spec_from_file_location(
    "benchmark_telegram_auth", Path(__file__).parents[2] / "scripts/benchmark_telegram_auth.py"
)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_missing_credentials_do_not_leak(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDSH_BENCH_TELEGRAM_API_ID", "secret-value")
    with pytest.raises(ValueError) as error:
        module.credentials()
    assert "secret-value" not in str(error.value)


def test_session_permissions_and_links(tmp_path: Path) -> None:
    directory = tmp_path / "private"
    target = module.session_path(directory)
    assert directory.stat().st_mode & 0o777 == 0o700
    target.symlink_to(tmp_path / "elsewhere")
    with pytest.raises(ValueError):
        module.session_path(directory)


def test_shared_directory_refused(tmp_path: Path) -> None:
    directory = tmp_path / "shared"
    directory.mkdir(mode=0o755)
    directory.chmod(0o755)
    with pytest.raises(ValueError):
        module.session_path(directory)


async def test_status_never_requests_login() -> None:
    client = AsyncMock()
    client.is_user_authorized.return_value = False
    assert not await module.authorize(client, False, RuntimeError)
    client.send_code_request.assert_not_called()
    client.sign_in.assert_not_called()
    client.get_dialogs.assert_not_called()
    client.send_message.assert_not_called()


async def test_existing_user_no_code_or_messages() -> None:
    client = AsyncMock()
    client.is_user_authorized.return_value = True
    client.get_me.return_value = SimpleNamespace(bot=False)
    assert await module.authorize(client, True, RuntimeError)
    client.send_code_request.assert_not_called()
    client.send_message.assert_not_called()


async def test_bot_account_refused() -> None:
    client = AsyncMock()
    client.is_user_authorized.return_value = True
    client.get_me.return_value = SimpleNamespace(bot=True)
    with pytest.raises(ValueError):
        await module.authorize(client, False, RuntimeError)
