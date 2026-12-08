"""Record request shape only for an isolated synthetic smoke, never request content."""
import json
import runpy
import sys

import litellm

from xdsh.core.providers import ProviderError
from xdsh.ops.model_gateway import LiteLlmMessagesBackend

original = litellm.anthropic.messages.acreate
backend_original = LiteLlmMessagesBackend._create


async def sdk_create(**kwargs):
    print(json.dumps({"sdk_fields": sorted(kwargs),
                      "effort": kwargs.get("reasoning_effort")}), flush=True)
    try:
        return await original(**kwargs)
    except Exception as error:
        print(json.dumps({"sdk_error_type": type(error).__name__,
                          "status": getattr(error, "status_code", None)}), flush=True)
        raise


async def backend_create(self, route, payload, key):
    thinking = payload.get("thinking", {})
    print(json.dumps({
        "payload_fields": sorted(payload),
        "thinking_fields": sorted(thinking) if isinstance(thinking, dict) else [],
        "budget": thinking.get("budget_tokens") if isinstance(thinking, dict) else None,
        "display": thinking.get("display") if isinstance(thinking, dict) else None,
        "thinking_type": thinking.get("type") if isinstance(thinking, dict) else None,
    }), flush=True)
    try:
        return await backend_original(self, route, payload, key)
    except ProviderError:
        print("local_adapter_validation_failed", flush=True)
        raise


litellm.anthropic.messages.acreate = sdk_create
LiteLlmMessagesBackend._create = backend_create
sys.argv = ["/opt/xdsh/rc2-test-entry.py", *sys.argv[1:]]
runpy.run_path(sys.argv[0], run_name="__main__")
