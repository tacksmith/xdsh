"""Synthetic, content-free live route check; never sends Telegram traffic."""

from __future__ import annotations

import json
import os
import time
from urllib.request import ProxyHandler, Request, build_opener


def main() -> None:
    base = os.environ.get("XDSH_LITELLM_BASE_URL", "http://127.0.0.1:4001")
    if base != "http://127.0.0.1:4001":
        raise SystemExit("This probe only targets the new private loopback gateway")
    headers = {"x-api-key": os.environ["XDSH_LITELLM_API_KEY"]}
    opener = build_opener(ProxyHandler({}))
    with opener.open(Request(base + "/model/info", headers=headers), timeout=5) as response:
        routes = json.load(response)["data"]
    route = next(item for item in routes if item["model_name"] == "deepseek-v4-flash")
    assert all(item["model_name"] != "*" for item in routes)
    headers["Content-Type"] = "application/json"
    payload = {
        "model": "deepseek-v4-flash",
        "max_tokens": 128,
        "stream": True,
        "messages": [{"role": "user", "content": "Reply only READY. Do not call tools."}],
    }
    started = time.monotonic()
    first_event = first_text = None
    actual_model = ""
    count = 0
    stopped = False
    with opener.open(
        Request(base + "/v1/messages", data=json.dumps(payload).encode(), headers=headers),
        timeout=90,
    ) as response:
        route_id = response.headers.get("x-litellm-model-id")
        assert route_id == route["model_info"]["id"]
        for line in response:
            if not line.startswith(b"data: "):
                continue
            event = json.loads(line[6:])
            count += 1
            elapsed = round(time.monotonic() - started, 3)
            if first_event is None:
                first_event = elapsed
            if event.get("type") == "message_start":
                actual_model = event.get("message", {}).get("model", "")
            if event.get("delta", {}).get("type") == "text_delta" and first_text is None:
                first_text = elapsed
            if event.get("type") == "message_stop":
                stopped = True
            if event.get("type") == "error":
                raise SystemExit("Structured provider error; no response body disclosed")
    assert actual_model.startswith("deepseek-v4-flash-") and stopped and first_text is not None
    print(json.dumps({
        "status": "passed", "actual_model": actual_model,
        "route_id": route_id, "exact_routes": len(routes),
        "first_event_seconds": first_event, "first_text_seconds": first_text,
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "sse_events": count, "message_stop": stopped,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
