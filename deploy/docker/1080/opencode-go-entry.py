from __future__ import annotations

import os
import secrets
import select
import socket
import socketserver
import subprocess
import sys
import threading
from pathlib import Path

from xdsh.core.providers import ProviderConnection, ProviderRegistry
from xdsh.ops.model_gateway import ModelGatewayServer


def _start_model_relay(
    local_port: int,
    upstream_port: int,
    upstream_host: str = "172.30.108.1",
) -> None:
    class Relay(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            try:
                upstream_address = (upstream_host, upstream_port)
                with socket.create_connection(upstream_address, timeout=15) as upstream:
                    self.request.settimeout(1800)
                    upstream.settimeout(1800)
                    peers = {self.request: upstream, upstream: self.request}
                    while True:
                        ready, _, _ = select.select(list(peers), [], [], 1800)
                        if not ready:
                            return
                        for source in ready:
                            data = source.recv(65536)
                            if not data:
                                return
                            peers[source].sendall(data)
            except OSError:
                return

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True
        allow_reuse_address = True
        request_queue_size = 32

    try:
        server = Server(("127.0.0.1", local_port), Relay)
    except OSError:
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()


def _start_retrieval_stack() -> None:
    for candidate in ("/opt/xdsh-search/start_stack.sh", "/workspace/webstack/start_stack.sh"):
        stack = Path(candidate)
        if stack.exists():
            try:
                subprocess.Popen([str(stack)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
            return


def main() -> int:
    os.environ["OPENCODE_GO_API_KEY"] = Path("/run/secrets/opencode_go_api_key").read_text().strip()
    os.environ.setdefault("STRATA_LOCAL_KEY", "local-model-no-auth")
    if os.environ.get("VOLCENGINE_API_KEY"):
        os.environ.setdefault(
            "VOLCENGINE_CODING_API_KEY",
            os.environ["VOLCENGINE_API_KEY"],
        )
    os.umask(0o077)
    temp_root = Path("/state/tmp")
    temp_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.environ.setdefault("TMPDIR", str(temp_root))
    _start_model_relay(18090, 18090)
    _start_model_relay(18091, 18091)
    # Local Bot API server on the host Docker bridge; XDSH reaches its
    # loopback relay because the Telegram API base URL must stay loopback.
    _start_model_relay(18092, 8082)
    registry = ProviderRegistry(Path("/state/config/providers"))
    opencode_route = ProviderConnection(
        model="deepseek-v4.1-flash",
        provider="opencode-go",
        engine="anthropic",
        base_url="https://opencode.ai/inference/go/anthropic",
        credential_env="OPENCODE_GO_API_KEY",
        headers=(
            ("x-opencode-session", "xdsh-1080-0-2-20261208"),
            ("User-Agent", "xdsh/0.2.2"),
        ),
    )
    existing = next(
        (item for item in registry.connections() if item.model == opencode_route.model),
        None,
    )
    if existing is None:
        registry.add(opencode_route, approved=True)
    local_route = ProviderConnection(
        model="inkling-2-mini-sq-10",
        provider="strata-local",
        engine="openai",
        base_url="http://127.0.0.1:18090/v1",
        credential_env="STRATA_LOCAL_KEY",
    )
    if not any(item.model == local_route.model for item in registry.connections()):
        registry.add(local_route, approved=True, credential="local-model-no-auth")
    qwen_route = ProviderConnection(
        model="qwen4-35b-a3b-ud-iq4_xs",
        provider="strata-qwen",
        engine="openai",
        base_url="http://127.0.0.1:18091/v1",
        credential_env="STRATA_LOCAL_KEY",
    )
    if not any(item.model == qwen_route.model for item in registry.connections()):
        registry.add(qwen_route, approved=True, credential="local-model-no-auth")
    token = secrets.token_urlsafe(32)
    server = ModelGatewayServer(registry, token=token, port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    environment = dict(os.environ)
    environment.update(
        XDSH_LITELLM_API_KEY=token,
        XDSH_LITELLM_BASE_URL=f"http://127.0.0.1:{server.port}",
        XDSH_LITELLM_MODEL="deepseek-v4.1-flash",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        XDSH_PROVIDERS_ROOT=str(registry.root),
        XDSH_SETTINGS_PATH="/state/config/settings.json",
        DSH_HOME="/state/dsh-home-0.2",
        XDSH_DSH_HOME="/state/dsh-home-0.2",
    )
    _start_retrieval_stack()
    try:
        return subprocess.run(sys.argv[1:], env=environment, check=False).returncode
    finally:
        server.close()


if __name__ == "__main__":
    raise SystemExit(main())
