"""Offline probe of the installed LiteLLM Messages-to-OpenAI reasoning contract."""
import asyncio
import json
import os
from unittest.mock import patch

os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"

import httpx
import litellm
from openai import AsyncOpenAI


async def main():
    litellm.suppress_debug_info = True
    litellm.use_chat_completions_url_for_anthropic_messages = True
    for allow in (False, True):
        seen = []

        def respond(request, seen=seen):
            body = json.loads(request.content)
            seen.append({"path": request.url.path, "keys": list(body),
                         "reasoning_effort": body.get("reasoning_effort"),
                         "reasoning": body.get("reasoning")})
            return httpx.Response(200, request=request, json={
                "id": "probe", "object": "chat.completion", "created": 1,
                "model": "deepseek-v4-flash-ga",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "OK"},
                             "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            })

        async def async_send(self, request, **kwargs):
            return respond(request)

        def sync_send(self, request, **kwargs):
            return respond(request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            client = AsyncOpenAI(api_key="synthetic-probe", http_client=http)
            try:
                with patch.object(httpx.AsyncClient, "send", async_send), patch.object(
                    httpx.Client, "send", sync_send
                ):
                    await litellm.anthropic.messages.acreate(
                        model="openai/deepseek-v4-flash-ga", api_key="synthetic-probe",
                        api_base="https://example.com/v1", num_retries=0,
                        client=client, max_tokens=128, stream=False,
                        messages=[{"role": "user", "content": "Reply OK."}],
                        thinking={"type": "enabled", "budget_tokens": 8192},
                        **({"allowed_openai_params": ["reasoning_effort"]} if allow else {}),
                    )
                print(json.dumps({"allow": allow, "ok": True, "requests": seen}))
            except Exception as error:
                print(json.dumps({"allow": allow, "ok": False,
                                  "error": type(error).__name__, "requests": seen,
                                  "message": str(error)[:500]}))


asyncio.run(main())
