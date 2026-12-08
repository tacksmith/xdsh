from __future__ import annotations

import json

import pytest

from xdsh.ops.channels import main


def test_channel_catalog_cli_is_names_only(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(("list", "--json")) == 0
    output = capsys.readouterr().out
    payload = json.loads(output)
    assert payload["command"] == "list"
    names = {item["name"] for item in payload["channels"]}
    assert names == {"discord", "whatsapp", "dingtalk", "feishu", "wechat", "qq"}
    qq = next(item for item in payload["channels"] if item["name"] == "qq")
    assert qq["transport"] == "websocket"
    assert qq["requires_public_https"] is False
    assert "secret-value" not in output


def test_channel_check_reports_missing_names_without_network(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(("check", "--channel", "discord", "--json")) == 0
    payload = json.loads(capsys.readouterr().out)
    item = payload["channels"][0]
    assert item["ready"] is False
    assert "XDSH_DISCORD_APPLICATION_ID" in item["missing_required"]
