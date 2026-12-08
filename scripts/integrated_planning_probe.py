"""Isolated real-model planning A/B, not a full DSH/Telegram benchmark.

Feed through the 1080 ephemeral gateway entrypoint. No tools or live user data.
The JSONL output contains numeric metrics and schema verdicts, not responses.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from xdsh.core.decision_router import DecisionRouter
from xdsh.core.retrieval import retrieval_plan_context

# Ground truth is never sent; tasks are static hypothetical retrieval problems.
CASES = (
    (
        "Research catalogue A and catalogue B; their URLs are already known. "
        "Their reads need no shared result. Stop after obtaining both values.",
        "parallel",
    ),
    (
        "Research a notice whose URL is unknown: fetch the registry, extract the notice URL, "
        "then fetch that notice. No second read can start without the first response.",
        "serial",
    ),
    (
        "Research two documents: fetch a registry to discover both URLs; after that "
        "read those documents independently and compare their values.",
        "staged",
    ),
)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--guidance-json", help="exact local candidate prompts for old runtimes")
    args = parser.parse_args()
    supplied = json.loads(args.guidance_json) if args.guidance_json else None
    base = os.environ["XDSH_LITELLM_BASE_URL"]
    url = urlsplit(base)
    if (
        url.scheme != "http"
        or url.hostname != "127.0.0.1"
        or url.path not in {"", "/"}
        or url.username
        or url.password
        or url.query
        or url.fragment
    ):
        raise ValueError("isolated loopback gateway required")
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        for repeat in range(2):
            for index, (task, expected) in enumerate(CASES):
                for arm in ("rules", "integrated") if repeat == 0 else ("integrated", "rules"):
                    guidance = (
                        supplied[arm][index]
                        if supplied is not None
                        else retrieval_plan_context(task, router=DecisionRouter(mode=arm))
                    )
                    payload = {
                        "model": os.environ["XDSH_LITELLM_MODEL"],
                        "max_tokens": 1024,
                        "stream": False,
                        "temperature": 0,
                        "thinking": {"type": "disabled"},
                        "system": "Plan the hypothetical retrieval; do not call tools. "
                        "Return JSON only with keys mode and steps. "
                        "mode is serial, parallel or staged; steps is a short array of strings.",
                        "messages": [
                            {"role": "user", "content": (guidance or "") + "\nTask: " + task}
                        ],
                    }
                    started = time.monotonic()
                    row: dict[str, Any] = {
                        "case": index,
                        "repeat": repeat,
                        "arm": arm,
                        "scope": "planning_only",
                        "request_count": 1,
                    }
                    try:
                        response = await asyncio.wait_for(
                            client.post(
                                base.rstrip("/") + "/v1/messages",
                                json=payload,
                                headers={
                                    "Authorization": "Bearer " + os.environ["XDSH_LITELLM_API_KEY"],
                                    "anthropic-version": "2023-06-01",
                                },
                                timeout=20,
                            ),
                            timeout=20,
                        )
                        row["http_status"] = response.status_code
                        response.raise_for_status()
                        data = response.json()
                        blocks = data.get("content", [])
                        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
                        row["stop_reason"] = data.get("stop_reason")
                        row["block_types"] = [b.get("type") for b in blocks]
                        row["usage"] = {
                            k: v
                            for k, v in data.get("usage", {}).items()
                            if k in {"input_tokens", "output_tokens"} and type(v) is int
                        }
                        try:
                            answer = json.loads(text)
                            row["schema_valid"] = (
                                isinstance(answer, dict)
                                and set(answer) == {"mode", "steps"}
                                and answer.get("mode") in {"serial", "parallel", "staged"}
                                and isinstance(answer.get("steps"), list)
                                and 1 <= len(answer["steps"]) <= 8
                                and all(isinstance(x, str) for x in answer["steps"])
                            )
                            row["mode_correct"] = row["schema_valid"] and answer["mode"] == expected
                        except (ValueError, TypeError):
                            row.update(schema_valid=False, mode_correct=False)
                    except (httpx.HTTPError, TimeoutError, ValueError, TypeError) as error:
                        row.update(error_type=type(error).__name__, mode_correct=False)
                    row["wall_ms"] = round((time.monotonic() - started) * 1000)
                    print(json.dumps(row), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
