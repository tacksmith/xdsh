from __future__ import annotations

import json
from pathlib import Path
from urllib.request import Request

import pytest

from xdsh.core.review import WorkspaceReviewError
from xdsh.ops.litellm_review import LiteLlmWorkspaceReviewer


def _response(text: str) -> bytes:
    return json.dumps({"content": [{"type": "text", "text": text}]}).encode()


async def test_workspace_reviewer_uses_redacted_bounded_no_tools_snapshot(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "app.py").write_text(
        'TOKEN="secret-secret-secret"\nprint("hello")\n',
        encoding="utf-8",
    )
    excluded = workspace / ".git"
    excluded.mkdir()
    (excluded / "config").write_text("private", encoding="utf-8")
    requests: list[Request] = []

    def transport(request: Request, timeout: float) -> bytes:
        assert timeout == 12.0
        requests.append(request)
        return _response("## Verdict\n\nNo actionable defect found.")

    monkeypatch.setenv("XDSH_LITELLM_API_KEY", "placeholder")
    reviewer = LiteLlmWorkspaceReviewer(
        base_url="http://127.0.0.1:4000",
        model="review-model",
        timeout_seconds=12.0,
        transport=transport,
    )

    result = await reviewer.review(workspace=workspace)

    assert result.files_reviewed == 1
    assert result.truncated is False
    assert result.markdown.startswith("## Verdict")
    request_data = requests[0].data
    assert isinstance(request_data, bytes)
    payload = json.loads(request_data.decode("utf-8"))
    assert "tools" not in payload
    content = payload["messages"][0]["content"]
    assert "app.py" in content
    assert "secret-secret-secret" not in content
    assert "[REDACTED]" in content
    assert ".git/config" not in content


async def test_workspace_reviewer_rejects_scope_escape_and_empty_evidence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("XDSH_LITELLM_API_KEY", "placeholder")
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    reviewer = LiteLlmWorkspaceReviewer(
        base_url="http://localhost:4000",
        model="review-model",
        transport=lambda _request, _timeout: _response("unused"),
    )

    with pytest.raises(WorkspaceReviewError, match="相對路徑"):
        await reviewer.review(workspace=workspace, scope="../outside")
    with pytest.raises(WorkspaceReviewError, match="沒有可讀"):
        await reviewer.review(workspace=workspace)


def test_workspace_reviewer_rejects_non_loopback_endpoint() -> None:
    with pytest.raises(ValueError, match="loopback"):
        LiteLlmWorkspaceReviewer(
            base_url="https://example.com",
            model="review-model",
        )
