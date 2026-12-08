import subprocess
from unittest.mock import patch

import pytest

from xdsh.ops.execution_readiness import require_local_sandbox


def test_nested_mac_sandbox_fails_before_bot_start() -> None:
    with patch("xdsh.ops.execution_readiness.platform.system", return_value="Darwin"), patch(
        "xdsh.ops.execution_readiness.subprocess.run",
        return_value=subprocess.CompletedProcess([], 71),
    ):
        with pytest.raises(ValueError, match="normal host terminal"):
            require_local_sandbox()


def test_probe_is_bounded_and_does_not_change_sandbox_policy() -> None:
    with patch("xdsh.ops.execution_readiness.platform.system", return_value="Darwin"), patch(
        "xdsh.ops.execution_readiness.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0),
    ) as run:
        require_local_sandbox()
    assert "(deny file-write*)" in run.call_args.args[0][2]
    assert run.call_args.kwargs["timeout"] == 5
    assert run.call_args.kwargs["env"] == {"PATH": "/usr/bin:/bin"}


@pytest.mark.parametrize("failure", [FileNotFoundError(), subprocess.TimeoutExpired("probe", 5)])
def test_unavailable_or_hung_probe_fails_closed(failure: Exception) -> None:
    with patch("xdsh.ops.execution_readiness.platform.system", return_value="Darwin"), patch(
        "xdsh.ops.execution_readiness.subprocess.run", side_effect=failure,
    ):
        with pytest.raises(ValueError, match="sandbox"):
            require_local_sandbox()


def test_other_platforms_are_not_claimed_verified() -> None:
    with patch("xdsh.ops.execution_readiness.platform.system", return_value="Linux"), patch(
        "xdsh.ops.execution_readiness.subprocess.run",
    ) as run:
        require_local_sandbox()
    run.assert_not_called()
