"""Two diagnostic completions with a longer OFFLINE cap, not rollout permission."""

import json
import os
import time
from typing import Any

import httpx

from xdsh.core.decision_router import LlmDecisionAdapter
from xdsh.core.retrieval import plan_retrieval, retrieval_decision_request


def main() -> None:
    plan = plan_retrieval("search multiple official sources")
    assert plan is not None
    request = retrieval_decision_request("search multiple official sources", plan)
    for limit in (64, 256):
        summary: dict[str, Any] = {"max_tokens": limit, "diagnostic_timeout_seconds": 20}

        def transport(
            body: bytes,
            _timeout: float,
            summary: dict[str, Any] = summary,
        ) -> bytes:
            with httpx.Client(trust_env=False, follow_redirects=False, timeout=20) as client:
                response = client.post(
                    os.environ["XDSH_LITELLM_BASE_URL"] + "/v1/messages",
                    content=body,
                    headers={
                        "Authorization": "Bearer " + os.environ["XDSH_LITELLM_API_KEY"],
                        "Content-Type": "application/json",
                        "anthropic-version": "2023-06-01",
                    },
                )
                response.raise_for_status()
                payload = response.json()
                summary.update(
                    stop_reason=payload.get("stop_reason"),
                    block_types=[b.get("type") for b in payload.get("content", [])],
                    usage=payload.get("usage", {}),
                )
                return response.content

        started = time.monotonic()
        try:
            result = LlmDecisionAdapter(
                model=os.environ["XDSH_LITELLM_MODEL"], transport=transport, max_tokens=limit
            ).choose(request)
            summary["accepted_by_current_decoder"] = result is not None
        except Exception as error:
            summary["error_type"] = type(error).__name__
        summary["wall_ms"] = round((time.monotonic() - started) * 1000)
        print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
