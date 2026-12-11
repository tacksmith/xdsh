#!/usr/bin/env python3
"""Expose Strata's loopback model endpoint on the XDSH Docker bridge.

Strata binds 127.0.0.1:8080. XDSH containers cannot reach host loopback, so
this relay listens only on the dedicated Docker bridge 172.30.108.1:18091.
"""
import select
import socket
import socketserver

BIND = ("172.30.108.1", 18091)
UPSTREAM = ("127.0.0.1", 8080)


class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            with socket.create_connection(UPSTREAM, timeout=10) as upstream:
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
        except (OSError, TimeoutError):
            return


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 32


if __name__ == "__main__":
    with Server(BIND, Relay) as server:
        server.serve_forever()
