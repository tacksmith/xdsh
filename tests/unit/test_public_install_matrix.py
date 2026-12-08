from __future__ import annotations

import stat
from pathlib import Path

import pytest

from scripts.public_install_matrix import (
    _BASE_ENTRY_POINTS,
    MatrixError,
    _artifacts,
    _optional_entry_point_names,
    _safe_environment,
    _write_matrix_environment,
)


def test_matrix_requires_exactly_one_wheel_and_sdist(tmp_path: Path) -> None:
    with pytest.raises(MatrixError, match="exactly one wheel and sdist"):
        _artifacts(tmp_path)
    (tmp_path / "xdsh.whl").write_bytes(b"wheel")
    (tmp_path / "xdsh.tar.gz").write_bytes(b"sdist")
    wheel, sdist = _artifacts(tmp_path)
    assert wheel.name == "xdsh.whl"
    assert sdist.name == "xdsh.tar.gz"


def test_matrix_subprocess_environment_filters_credentials() -> None:
    environment = _safe_environment()
    assert "PATH" in environment
    blocked = ("TOKEN", "API_KEY", "PASSWORD", "SECRET", "AUTH")
    assert all(
        not any(marker in key.upper() for marker in blocked)
        for key in environment
    )


def test_matrix_environment_file_is_owner_only_and_bounded(tmp_path: Path) -> None:
    path = tmp_path / "matrix.env"
    values = _write_matrix_environment(path, runtime_command="/tmp/dsh --version")
    assert values["XDSH_LITELLM_BASE_URL"] == "http://127.0.0.1:4000"
    assert values["XDSH_DSH_PLUGIN_COMMAND"] == "dsh"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    content = path.read_text(encoding="utf-8")
    assert "matrix-independent-key" in content
    assert "matrix-independent-bot-token" in content
    assert "XDSH_DSH_PLUGIN_COMMAND=dsh" in content


def test_matrix_keeps_frozen_entry_points_and_detects_new_optional_commands() -> None:
    assert "xdsh-telegram" in _BASE_ENTRY_POINTS
    assert _optional_entry_point_names(frozenset()) == ()
    assert _optional_entry_point_names(frozenset({"xdsh-canary"})) == ("xdsh-canary",)
    assert _optional_entry_point_names(frozenset({"xdsh-config"})) == ("xdsh-config",)
    assert _optional_entry_point_names(frozenset({"xdsh-qq"})) == ("xdsh-qq",)
    assert _optional_entry_point_names(
        frozenset({"xdsh-canary", "xdsh-config", "xdsh-qq"})
    ) == ("xdsh-canary", "xdsh-config", "xdsh-qq")
