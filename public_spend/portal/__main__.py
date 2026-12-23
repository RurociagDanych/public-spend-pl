"""Serve the portal: ``python -m public_spend.portal``."""

from __future__ import annotations

import argparse
import io
import os
import sys
from pathlib import Path
from socketserver import ThreadingMixIn
from wsgiref.simple_server import ServerHandler, WSGIRequestHandler, WSGIServer, make_server

from public_spend.marts.publish import PUBLISHED
from public_spend.portal.app import SECURITY_HEADERS, Portal


class _Server(ThreadingMixIn, WSGIServer):
    daemon_threads = True

    def handle_error(self, request: object, client_address: object) -> None:
        """Stay silent: the default prints the address of the client."""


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


def serve(app: Portal, host: str, port: int) -> WSGIServer:
    """A bound server that has not started yet."""
    return make_server(host, port, app, server_class=_Server, handler_class=_Request)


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
    app = Portal(Path(data_dir) / PUBLISHED, os.environ.get("PUBLIC_SPEND_CONTACT_URL"))
    with serve(app, args.host, args.port) as server:
        print(f"portal: http://{args.host}:{args.port}/")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
