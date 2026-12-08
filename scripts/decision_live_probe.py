"""Small real-provider decision probe; never starts a runner or Telegram task.

Run inside the isolated gateway wrapper; credentials are environment references.
Only synthetic bounded facts leave the process. No response bodies are printed.
This is a prerequisite check, NOT an end-to-end agent quality benchmark.
"""

from __future__ import annotations

import json
import os
import time
from urllib.parse import urlsplit

import httpx

from xdsh.core.decision_router import DecisionMode, DecisionRouter, LlmDecisionAdapter
from xdsh.core.retrieval import plan_retrieval, retrieval_decision_request


def main() -> None:
    base = os.environ["XDSH_LITELLM_BASE_URL"]
    parsed = urlsplit(base)
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("probe requires an IPv4 loopback gateway")
    tasks = (
        "search official documentation then follow its release link",
        "search multiple independent official sources",
        "search the registry then compare multiple source pages",
    )
    rows = []
    with httpx.Client(trust_env=False, follow_redirects=False) as client:
        for repeat in range(2):
            for index, task in enumerate(tasks):
                usage: dict[str, int] = {}
                status: list[int] = []

                def transport(
                    body: bytes,
                    timeout: float,
                    usage: dict[str, int] = usage,
                    status: list[int] = status,
                ) -> bytes:
                    with client.stream(
                        "POST",
                        base.rstrip("/") + "/v1/messages",
                        content=body,
                        headers={
                            "Authorization": "Bearer " + os.environ["XDSH_LITELLM_API_KEY"],
                            "Content-Type": "application/json",
                            "anthropic-version": "2023-06-01",
                        },
                        timeout=timeout,
                    ) as response:
                        status.append(response.status_code)
                        response.raise_for_status()
                        data = bytearray()
                        for chunk in response.iter_bytes():
                            data.extend(chunk)
                            if len(data) > 32000:
                                raise ValueError("bounded response exceeded")
                    payload = json.loads(data)
                    for name in ("input_tokens", "output_tokens"):
                        value = payload.get("usage", {}).get(name)
                        if type(value) is int:
                            usage[name] = value
                    return bytes(data)

                plan = plan_retrieval(task)
                assert plan is not None
                request = retrieval_decision_request(task, plan)
                # Alternate arm order to reduce warm-up/order effects.
                arms: tuple[DecisionMode, DecisionMode] = (
                    ("rules", "active") if repeat == 0 else ("active", "rules")
                )
                for arm in arms:
                    router = DecisionRouter(
                        mode=arm,
                        llm=LlmDecisionAdapter(
                            model=os.environ["XDSH_LITELLM_MODEL"],
                            transport=transport,
                        ),
                    )
                    started = time.monotonic()
                    result = router.decide(request)
                    rows.append(
                        {
                            "case": index,
                            "repeat": repeat,
                            "arm": arm,
                            "wall_ms": round((time.monotonic() - started) * 1000),
                            "source": result.source,
                            "choice": result.choice,
                            "reason": result.reason_code,
                            "usage": dict(usage) if arm == "active" else {},
                            "http_status": status[-1] if status and arm == "active" else None,
                        }
                    )
    print(json.dumps({"scope": "decision_only_not_agent_quality", "rows": rows}))


if __name__ == "__main__":
    main()
