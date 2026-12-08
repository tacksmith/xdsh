"""Isolated provider probe; never prints credentials, headers or response text."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from typing import cast

import httpx

from xdsh.core.product_control import safe_exception_text
from xdsh.core.providers import ProviderConnection
from xdsh.ops.model_gateway import LiteLlmMessagesBackend


def main() -> None:
    key = os.environ["VOLCENGINE_API_KEY"]
    base = "https://ark.cn-beijing.volces.com/api/coding/v3"
    started = time.monotonic()
    with httpx.Client(timeout=45, trust_env=False, follow_redirects=False) as client:
        response = client.post(
            base + "/chat/completions",
            headers={"Authorization": "Bearer " + key},
            json={
                "model": "deepseek-v4-flash-ga",
                "messages": [{"role": "user", "content": "Reply OK only."}],
                "max_tokens": 64,
                "stream": False,
            },
        )
    document = response.json()
    error = document.get("error", {})
    # Only known schema atoms; never echo upstream free-form error messages.
    code = str(error.get("code", "")) if isinstance(error, dict) else ""
    print(
        json.dumps(
            {
                "status": response.status_code,
                "error_code": code if code.replace("_", "").isalnum() else "",
                "has_choices": bool(document.get("choices")),
                "elapsed_seconds": round(time.monotonic() - started, 2),
            }
        )
    )
    backend = LiteLlmMessagesBackend()
    try:
        with (
            httpx.Client(timeout=45, trust_env=False) as client,
            client.stream(
                "POST",
                base + "/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json={
                    "model": "deepseek-v4-flash-ga",
                    "max_tokens": 64,
                    "stream": True,
                    "messages": [{"role": "user", "content": "Reply OK only."}],
                },
            ) as response,
        ):
            chunks = sum(1 for line in response.iter_lines() if line.startswith("data:"))
            print(
                json.dumps(
                    {"direct_stream_status": response.status_code, "direct_stream_chunks": chunks}
                ),
                flush=True,
            )
        route = ProviderConnection(
            "deepseek-v4-flash-ga", "test", "openai", base, "VOLCENGINE_API_KEY"
        )
        result = backend.create(
            route,
            {
                "model": route.model,
                "max_tokens": 64,
                "stream": True,
                "messages": [{"role": "user", "content": "Reply OK only."}],
            },
            key,
        )
        count = sum(1 for _ in cast(Iterator[object], result))
        print(json.dumps({"adapter_stream_events": count}))
    except Exception as error:
        safe = str(error).replace(key, "[REDACTED]")
        print(
            json.dumps(
                {
                    "adapter_error": type(error).__name__,
                    "reason": safe_exception_text(Exception(safe)),
                }
            )
        )
        raise SystemExit(1) from None
    finally:
        backend.close()


if __name__ == "__main__":
    main()
