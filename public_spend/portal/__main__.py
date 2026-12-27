"""Serve the portal: ``python -m public_spend.portal``."""

from __future__ import annotations

import argparse
import io
import os
import sys
import threading
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import urlsplit
from wsgiref.simple_server import ServerHandler, WSGIRequestHandler, WSGIServer, make_server

from public_spend.marts.publish import PUBLISHED
from public_spend.portal.app import SECURITY_HEADERS, Portal

MAX_WORKERS = 32
_BUSY_BODY = b"Server busy, please retry.\n"
_BUSY = (
    "HTTP/1.1 503 Service Unavailable\r\n"
    "Server: portal\r\n"
    "Content-Type: text/plain; charset=utf-8\r\n"
    f"Content-Length: {len(_BUSY_BODY)}\r\n"
    "Retry-After: 5\r\n"
    "Connection: close\r\n"
    + "".join(f"{name}: {value}\r\n" for name, value in SECURITY_HEADERS)
    + "\r\n"
).encode("ascii") + _BUSY_BODY


class _Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self._slots = threading.BoundedSemaphore(MAX_WORKERS)

    def handle_error(self, request: object, client_address: object) -> None:
        """Stay silent: the default prints the address of the client."""

    def process_request(self, request: object, client_address: object) -> None:
        """Reject excess connections with 503 without spawning a worker thread."""
        if not self._slots.acquire(blocking=False):
            try:
                # Drain any buffered request bytes so closing does not send a TCP RST on loopback.
                request.settimeout(0.05)
                try:
                    request.recv(8192)
                except OSError:
                    pass
                request.settimeout(0.05)
                request.sendall(_BUSY)
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request: object, client_address: object) -> None:
        """Release the worker slot once the request thread finishes."""
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


class _Handler(ServerHandler):
    server_software = "portal"


class _Request(WSGIRequestHandler):
    # An idle or trickling client must not hold a thread for ever.
    timeout = 15

    def log_message(self, format: str, *args: object) -> None:
        """No access log: it would hold addresses and search terms."""

    def end_headers(self) -> None:
        # Only the refusals of the server itself (400, 414, 501) pass through here.
        for name, value in SECURITY_HEADERS:
            self.send_header(name, value)
        super().end_headers()

    def version_string(self) -> str:
        return "portal"

    def handle(self) -> None:
        """One request per connection, without the server's Python version or error output."""
        self.raw_requestline = self.rfile.readline(8193)
        if len(self.raw_requestline) > 8192:
            self.requestline = self.request_version = self.command = ""
            self.send_error(414)
            return
        if not self.parse_request():
            return
        handler = _Handler(self.rfile, self.wfile, io.StringIO(), self.get_environ())
        handler.request_handler = self
        handler.run(self.server.get_app())


def serve(app: Portal, host: str, port: int, *, max_workers: int = MAX_WORKERS) -> WSGIServer:
    """A bound server that has not started yet."""
    if max_workers < 1:
        raise ValueError("max_workers must be at least 1")
    server = make_server(host, port, app, server_class=_Server, handler_class=_Request)
    server._slots = threading.BoundedSemaphore(max_workers)
    return server


def _contact(address: str) -> str | None:
    """The configured address, None when unset; raises ``ValueError`` when it is no contact."""
    if not address:
        return None
    parts = urlsplit(address)
    # urlsplit drops line breaks and outer spaces, so the address itself is checked for them.
    clean = address.isprintable() and " " not in address
    web = parts.scheme == "https" and parts.hostname
    mail = parts.scheme == "mailto" and "@" in parts.path
    if clean and (web or mail):
        return address
    raise ValueError("not a contact address")


def main(argv: list[str] | None = None) -> int:
    """Run until interrupted and return the exit status."""
    parser = argparse.ArgumentParser(prog="public_spend.portal")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    data_dir = os.environ.get("PUBLIC_SPEND_DATA_DIR")
    if not data_dir:
        print("set PUBLIC_SPEND_DATA_DIR", file=sys.stderr)
        return 2
    try:
        contact_url = _contact(os.environ.get("PUBLIC_SPEND_CONTACT_URL", ""))
    except ValueError:
        print("PUBLIC_SPEND_CONTACT_URL must be an https: or mailto: address", file=sys.stderr)
        return 2
    contractors = os.environ.get("PUBLIC_SPEND_CONTRACTORS") == "show"
    app = Portal(Path(data_dir) / PUBLISHED, contact_url, contractors=contractors)
    with serve(app, args.host, args.port) as server:
        print(f"portal: http://{args.host}:{args.port}/")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
