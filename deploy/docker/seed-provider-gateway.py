"""Seed only XDSH's new registry; never read the shared gateway's files.

Run in the candidate image with an independently prepared two-key environment
file, no Telegram token, and ~/.xdsh/config/providers mounted at /providers.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from xdsh.core.providers import ProviderConnection, ProviderRegistry

registry = ProviderRegistry(Path("/providers"))
existing = {route.model for route in registry.connections()}
routes = [ProviderConnection(
    model, "volc-coding", "anthropic", "https://ark.cn-beijing.volces.com/api/coding",
    "VOLCENGINE_CODING_PLAN_API_KEY",
) for model in ("deepseek-v4-flash", "ark-code-latest")]
request = Request("http://127.0.0.1:4000/model/info", headers={
    "Authorization": "Bearer " + os.environ["XDSH_LITELLM_API_KEY"],
})
with build_opener(ProxyHandler({})).open(request, timeout=5) as response:
    data = json.load(response)
for item in data["data"]:
    name = item.get("model_name", "")
    if not name or "*" in name or name in {route.model for route in routes}:
        continue
    params = item.get("litellm_params", {})
    provider = "volc-coding" if "volces.com" in params.get("api_base", "") else "local-llama"
    routes.append(ProviderConnection(
        name, provider, "anthropic", "http://127.0.0.1:4000", "XDSH_LITELLM_API_KEY",
    ))
for route in routes:
    if route.model not in existing:
        registry.add(route, approved=True)
print(json.dumps({"registered_models": [route.model for route in registry.connections()],
                  "wildcards": False, "bot_credential": False}))
