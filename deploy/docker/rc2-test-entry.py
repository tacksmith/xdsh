"""Run an explicit test command behind a private, ephemeral Messages gateway.

Invoke through the image's existing /app/entrypoint.py so the provider secret
is loaded directly into the process environment, never copied to this script.
No public listener, credential file, fallback route or production Bot is used.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from xdsh.core.providers import ProviderConnection, ProviderRegistry
from xdsh.ops.model_gateway import ModelGatewayServer


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("Pass a test command; no implicit model or Telegram task is run")
    if not os.environ.get("VOLCENGINE_API_KEY"):
        raise SystemExit("Missing provider environment reference")
    os.umask(0o077)
    # The Telegram test instance needs durable, shared onboarding. Other smoke
    # invocations retain ephemeral registries and cannot modify user routes.
    persistent = "xdsh-telegram" in sys.argv[1:]
    root = Path("/state") if persistent else Path(tempfile.mkdtemp(prefix="gateway-", dir="/state"))
    registry = ProviderRegistry(root / "providers")
    model = "deepseek-v4-flash-ga"
    initial = ProviderConnection(
        model=model,
        provider="volcengine-test",
        engine="openai",
        base_url="https://ark.cn-beijing.volces.com/api/coding/v3",
        credential_env="VOLCENGINE_API_KEY",
    )
    existing = next((route for route in registry.connections() if route.model == model), None)
    if existing is None:
        registry.add(initial, approved=True)
    elif existing != initial:
        raise SystemExit("Default route differs; refusing to overwrite a user route")
    key = secrets.token_urlsafe(32)
    server = ModelGatewayServer(registry, token=key, port=0)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    environment = dict(os.environ)
    environment.update(
        XDSH_LITELLM_API_KEY=key,
        XDSH_LITELLM_BASE_URL=f"http://127.0.0.1:{server.port}",
        XDSH_LITELLM_MODEL=model,
        LITELLM_LOCAL_MODEL_COST_MAP="True",
    )
    if persistent:
        environment["XDSH_PROVIDERS_ROOT"] = str(registry.root)
    try:
        return subprocess.run(sys.argv[1:], env=environment, check=False).returncode
    finally:
        server.close()
        worker.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
