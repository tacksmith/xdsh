from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from xdsh.ops import qq as qq_service


def test_qq_check_reports_missing_env_file_with_init_hint(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "qq.env"

    assert qq_service.main(("--env-file", str(missing), "--check")) == 2

    error = capsys.readouterr().err
    assert "environment file does not exist" in error
    assert str(missing) in error
    assert "xdsh-qq --init" in error


def test_qq_init_creates_private_complete_template_without_overwriting(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    target = tmp_path / "config" / "qq.env"

    assert qq_service.main(("--init", "--env-file", str(target))) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["created"] is True
    assert first["path"] == str(target)
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    contents = target.read_text(encoding="utf-8")
    for name in (
        "XDSH_QQ_APP_ID",
        "XDSH_QQ_APP_SECRET",
        "XDSH_QQ_ALLOWED_USERS",
        "XDSH_DSH_RUNTIME_COMMAND",
        "XDSH_LITELLM_BASE_URL",
        "XDSH_LITELLM_API_KEY",
    ):
        assert f"{name}=" in contents
    assert "replace-with" not in contents

    target.write_text(contents + "# retained\n", encoding="utf-8")
    assert qq_service.main(("--init", "--env-file", str(target))) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["created"] is False
    assert target.read_text(encoding="utf-8").endswith("# retained\n")


def test_qq_check_reports_safe_missing_setting_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for name in (
        "XDSH_DSH_RUNTIME_COMMAND",
        "XDSH_LITELLM_BASE_URL",
        "XDSH_LITELLM_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    target = tmp_path / "qq.env"
    target.write_text(
        "XDSH_QQ_APP_ID=123456\n"
        "XDSH_QQ_APP_SECRET=synthetic-secret\n"
        "XDSH_QQ_ALLOWED_USERS=owner-openid\n",
        encoding="utf-8",
    )
    target.chmod(0o600)
    monkeypatch.setattr(qq_service, "require_qq_sdk", lambda: "1.2.2")

    assert qq_service.main(("--env-file", str(target), "--check")) == 2

    error = capsys.readouterr().err
    assert "XDSH_DSH_RUNTIME_COMMAND is required" in error
    assert "synthetic-secret" not in error


def test_qq_check_is_network_free_names_only_and_has_no_listener(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("XDSH_QQ_APP_ID", "123456")
    monkeypatch.setenv("XDSH_QQ_APP_SECRET", "never-print-this")
    monkeypatch.setenv("XDSH_QQ_ALLOWED_USERS", "owner-openid")
    monkeypatch.setenv("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4000")
    monkeypatch.setenv("XDSH_LITELLM_API_KEY", "gateway-secret")
    monkeypatch.setenv("XDSH_DSH_RUNTIME_COMMAND", "dsh-runtime")
    monkeypatch.setattr(qq_service, "_check_configuration", lambda *_: None)
    monkeypatch.setattr(qq_service, "require_qq_sdk", lambda: "1.2.2")

    assert qq_service.main(("--check",)) == 0
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert payload == {
        "channel": "qq",
        "note": "configuration-only check; no network, DSH, or provider call",
        "ready": True,
        "requires_public_https": False,
        "schema_version": 1,
        "sdk": "qqbot-agent-sdk==1.2.2",
        "transport": "websocket",
    }
    assert "never-print-this" not in output
    assert "gateway-secret" not in output


def test_qq_check_fails_without_explicit_allowed_user(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("XDSH_QQ_APP_ID", "123456")
    monkeypatch.setenv("XDSH_QQ_APP_SECRET", "never-print-this")
    monkeypatch.delenv("XDSH_QQ_ALLOWED_USERS", raising=False)
    monkeypatch.setattr(qq_service, "_check_configuration", lambda *_: None)
    monkeypatch.setattr(qq_service, "require_qq_sdk", lambda: "1.2.2")

    assert qq_service.main(("--check",)) == 2
    output = capsys.readouterr()
    assert "configuration failed" in output.err
    assert "never-print-this" not in output.err


def test_qq_long_tasks_have_no_wall_clock_timeout_unless_explicit() -> None:
    assert qq_service._task_timeout({}) is None
    assert qq_service._task_timeout({"XDSH_CHANNEL_TASK_TIMEOUT_SECONDS": "off"}) is None
    assert qq_service._task_timeout({"XDSH_CHANNEL_TASK_TIMEOUT_SECONDS": "7200"}) == 7200.0
    with pytest.raises(ValueError, match="out of bounds"):
        qq_service._task_timeout({"XDSH_CHANNEL_TASK_TIMEOUT_SECONDS": "90000"})
