from __future__ import annotations

import asyncio
import stat
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from xdsh.ops.bootstrap import BootstrapError, parse_env_file
from xdsh.ops.qq import _QQ_ENV_TEMPLATE
from xdsh.ops.qq_setup import create_qq_environment, onboard_qq_environment


def _private(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o600)
    return path


def test_setup_copies_route_only_and_keeps_qq_state_isolated(tmp_path: Path) -> None:
    source = _private(tmp_path / "telegram.env", (
        'XDSH_DSH_RUNTIME_COMMAND="node /runtime path/main.js"\n'
        "XDSH_LITELLM_MODEL=flash\n"
        "XDSH_LITELLM_API_KEY=old-placeholder\n"
        "XDSH_TELEGRAM_BOT_TOKEN=never-copy-this\n"
        "XDSH_TELEGRAM_ALLOWED_USERS=123\n"
        "XDSH_DSH_HOME=/telegram/state\n"
    ))
    gateway = _private(tmp_path / "gateway.env", "XDSH_LITELLM_API_KEY=synthetic-access\n")
    target = tmp_path / "mac/config/qq.env"
    assert create_qq_environment(target, _QQ_ENV_TEMPLATE, (source, gateway))
    values = parse_env_file(target)
    assert values["XDSH_LITELLM_API_KEY"] == "synthetic-access"
    assert values["XDSH_DSH_RUNTIME_COMMAND"] == "node /runtime path/main.js"
    assert values["XDSH_LITELLM_MODEL"] == "flash"
    assert "XDSH_TELEGRAM_BOT_TOKEN" not in values
    assert "XDSH_DSH_HOME" not in values
    assert values["XDSH_CHANNEL_DSH_HOME"] == str(tmp_path / "mac/qq/dsh-home")
    before = target.read_bytes()
    assert not create_qq_environment(target, _QQ_ENV_TEMPLATE)
    assert target.read_bytes() == before


def test_explicit_route_import_preserves_existing_qq_identity_and_comments(tmp_path: Path) -> None:
    target = _private(tmp_path / "config/qq.env", _QQ_ENV_TEMPLATE.replace(
        "XDSH_QQ_APP_SECRET=", "XDSH_QQ_APP_SECRET=existing-secret",
    ) + "# keep this comment\n")
    source = _private(tmp_path / "gateway.env", "XDSH_LITELLM_API_KEY=synthetic-access\n")
    assert not create_qq_environment(target, _QQ_ENV_TEMPLATE, (source,))
    values = parse_env_file(target)
    assert values["XDSH_QQ_APP_SECRET"] == "existing-secret"
    assert values["XDSH_LITELLM_API_KEY"] == "synthetic-access"
    assert "# keep this comment" in target.read_text()


def test_scan_saves_private_credentials_without_printing_them(tmp_path: Path) -> None:
    target = _private(tmp_path / "config/qq.env", _QQ_ENV_TEMPLATE)
    urls: list[str] = []

    async def scanner(
        *, on_qr_ready: Callable[[str], None], poll_timeout: float,
    ) -> SimpleNamespace:
        assert poll_timeout == 300.0
        on_qr_ready("https://q.qq.com/qqbot/openclaw/login?task_id=synthetic")
        return SimpleNamespace(app_id="123456", client_secret="synthetic-secret",
                               user_openid="owner-openid")

    result = asyncio.run(onboard_qq_environment(target, on_url=urls.append, onboard=scanner))
    assert result == ("XDSH_QQ_APP_ID", "XDSH_QQ_APP_SECRET", "XDSH_QQ_ALLOWED_USERS")
    assert "synthetic-secret" not in repr(urls) + repr(result)
    assert parse_env_file(target)["XDSH_QQ_APP_SECRET"] == "synthetic-secret"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_scan_refuses_existing_credentials_and_concurrent_changes(tmp_path: Path) -> None:
    target = _private(tmp_path / "qq.env", _QQ_ENV_TEMPLATE)

    async def scanner(**kwargs: object) -> SimpleNamespace:
        target.write_text(_QQ_ENV_TEMPLATE + "# user edited while scanning\n", encoding="utf-8")
        return SimpleNamespace(app_id="123456", client_secret="synthetic-secret",
                               user_openid="owner-openid")

    with pytest.raises(BootstrapError, match="changed during scan"):
        asyncio.run(onboard_qq_environment(target, on_url=lambda _: None, onboard=scanner))
    assert "synthetic-secret" not in target.read_text()
    _private(target, "XDSH_QQ_APP_SECRET=existing-secret\n")
    with pytest.raises(BootstrapError, match="already configured"):
        asyncio.run(onboard_qq_environment(target, on_url=lambda _: None, onboard=scanner))
    assert parse_env_file(target)["XDSH_QQ_APP_SECRET"] == "existing-secret"


def test_scan_failure_does_not_persist_or_echo_sdk_secrets(tmp_path: Path) -> None:
    target = _private(tmp_path / "qq.env", _QQ_ENV_TEMPLATE)
    before = target.read_bytes()

    async def scanner(**kwargs: object) -> SimpleNamespace:
        raise RuntimeError("synthetic-secret in upstream response")

    with pytest.raises(BootstrapError) as caught:
        asyncio.run(onboard_qq_environment(target, on_url=lambda _: None, onboard=scanner))
    assert "synthetic-secret" not in str(caught.value)
    assert target.read_bytes() == before


def test_setup_rejects_public_source_and_symlink_targets(tmp_path: Path) -> None:
    source = _private(tmp_path / "source.env", "XDSH_LITELLM_API_KEY=synthetic\n")
    source.chmod(0o644)
    target = tmp_path / "config/qq.env"
    with pytest.raises(BootstrapError, match="owner-only"):
        create_qq_environment(target, _QQ_ENV_TEMPLATE, (source,))
    assert not target.exists()
    link = tmp_path / "alias"
    link.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(BootstrapError, match="symlinks"):
        create_qq_environment(link / "qq.env", _QQ_ENV_TEMPLATE)


def test_invalid_binding_url_is_rejected_even_when_sdk_swallows_callback_error(
    tmp_path: Path,
) -> None:
    target = _private(tmp_path / "qq.env", _QQ_ENV_TEMPLATE)
    urls: list[str] = []

    async def scanner(
        *, on_qr_ready: Callable[[str], None], poll_timeout: float,
    ) -> SimpleNamespace:
        try:
            on_qr_ready("https://example.invalid/bind")
        except BootstrapError:
            pass  # The official SDK logs/swallows on_qr_ready errors.
        return SimpleNamespace(app_id="123456", client_secret="synthetic-secret",
                               user_openid="owner-openid")

    with pytest.raises(BootstrapError, match="non-official URL"):
        asyncio.run(onboard_qq_environment(target, on_url=urls.append, onboard=scanner))
    assert not urls
    assert not parse_env_file(target)["XDSH_QQ_APP_SECRET"]
