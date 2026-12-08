"""Expose the authorized Docker egress proxy on container loopback only.

No credentials or payloads are inspected/logged. This deployment wrapper keeps
Telegram's existing loopback-only proxy validation intact. It is not a public
listener and never changes host networking or sibling services.
"""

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


class Relay(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        if not isinstance(self.server, Server):
            return
        try:
            with socket.create_connection(self.server.upstream, timeout=15) as upstream:
                self.request.settimeout(30)
                upstream.settimeout(30)
                peers = {self.request: upstream, upstream: self.request}
                while True:
                    ready, _, _ = select.select(list(peers), [], [], self.server.idle_seconds)
                    if not ready:
                        return
                    for source in ready:
                        data = source.recv(65_536)
                        if not data:
                            return
                        peers[source].sendall(data)
        except OSError:
            return


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 8

    def __init__(
        self, upstream: tuple[str, int] = ("172.30.108.1", 17897),
        *, port: int = 0, idle_seconds: int = 60,
    ) -> None:
        self.slots = threading.BoundedSemaphore(8)
        self.upstream = upstream
        self.idle_seconds = idle_seconds
        super().__init__(("127.0.0.1", port), Relay)

    def process_request(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: object,
    ) -> None:
        if not isinstance(request, socket.socket):
            raise TypeError("TCP sockets only")
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(
        self,
        request: socket.socket | tuple[bytes, socket.socket],
        client_address: object,
    ) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request: object, client_address: object) -> None:
        pass  # Never log connection payloads or token-bearing request paths.


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("Pass an explicit child command")
    server = Server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    environment = dict(os.environ)
    environment["XDSH_TELEGRAM_PROXY_URL"] = f"http://127.0.0.1:{server.server_address[1]}"
    if environment.get("XDSH_PUBLIC_WEB_ENABLED") == "1":
        environment.update(
            XDSH_PUBLIC_WEB_PROXY_URL=environment["XDSH_TELEGRAM_PROXY_URL"],
            XDSH_INTERNAL_MCP_ENABLED="1",
            XDSH_INTERNAL_MCP_CREDENTIAL_ENV="XDSH_INTERNAL_WEB_TOKEN",
            XDSH_INTERNAL_WEB_TOKEN=secrets.token_urlsafe(32),
            XDSH_INTERNAL_MCP_REQUEST_TIMEOUT_SECONDS="60",
        )
    speech_server = None
    speech_thread = None
    if environment.get("XDSH_STT_LOCAL_BRIDGE") == "1":
        path = Path("/run/secrets/xdsh-stt-token")
        if path.stat().st_size > 4096:
            raise SystemExit("Invalid STT token file")
        environment["XDSH_STT_LOCAL_KEY"] = path.read_text().strip()
        speech_server = Server(("speech-api", 8081), port=18081, idle_seconds=270)
        speech_thread = threading.Thread(target=speech_server.serve_forever, daemon=True)
        speech_thread.start()
        environment.update(
            XDSH_STT_LOCAL_URL="http://127.0.0.1:18081/transcribe",
            XDSH_STT_LOCAL_MODEL="small",
            XDSH_STT_LOCAL_PROTOCOL="raw",
        )
    try:
        return subprocess.run(sys.argv[1:], env=environment, check=False).returncode
    finally:
        if speech_server is not None and speech_thread is not None:
            speech_server.shutdown()
            speech_server.server_close()
            speech_thread.join(timeout=5)
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
