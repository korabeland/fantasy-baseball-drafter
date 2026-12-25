"""Serves the board page to this computer only."""

from __future__ import annotations

import json
import os
import socketserver
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from models.draft import LeagueFiles

from .app import BoardApp

HOST = "127.0.0.1"
USUAL_PORT = 8321
STATIC = Path(__file__).resolve().parent / "static"
STYLES = "vendor/basecoat/basecoat-nova.cdn.min.css"
# Only these are served, so no address can reach another file.
PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/board.css": ("board.css", "text/css; charset=utf-8"),
    "/host.js": ("host.js", "text/javascript; charset=utf-8"),
    "/board.js": ("board.js", "text/javascript; charset=utf-8"),
    f"/{STYLES}": (STYLES, "text/css; charset=utf-8"),
}
LARGEST_REQUEST = 10_000
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


class BoardServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows this setting would let a second program take over the same port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, app: BoardApp, port: int):
        self.app = app
        self.lock = threading.Lock()
        super().__init__((HOST, port), BoardHandler)

    def server_bind(self) -> None:
        # HTTPServer looks up this computer's network name here, which can hang offline.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.server_port}/"


class BoardHandler(BaseHTTPRequestHandler):
    server: BoardServer
    # A connection that sends nothing must not hold its thread for good.
    timeout = 30

    def do_GET(self) -> None:
        if not self._from_this_board():
            return
        address = urlsplit(self.path)
        if address.path == "/api/board":
            seen = parse_qs(address.query).get("version", [""])[0]
            self._answer(lambda app: (204, None) if seen == app.version() else (200, app.read()))
        elif address.path in PAGES:
            name, kind = PAGES[address.path]
            self._send(200, (STATIC / name).read_bytes(), kind)
        else:
            self._refuse(404, "There is no such page.")

    def do_POST(self) -> None:
        if not self._from_this_board(writes=True):
            return
        if urlsplit(self.path).path != "/api/board":
            self._refuse(404, "There is no such page.")
            return
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > LARGEST_REQUEST:
            self._refuse(413, "That request is too large.")
            return
        try:
            request = json.loads(self.rfile.read(int(length)))
        except ValueError:
            request = None
        if not isinstance(request, dict):
            self._refuse(400, "The board did not understand that.")
            return
        self._answer(lambda app: app.act(request))

    def _from_this_board(self, writes: bool = False) -> bool:
        """Refuse anything a page on another website could send from this browser."""
        port = self.server.server_port
        host = self.headers.get("Host", "")
        # A website can point its own name at this computer, so the name asked for must be ours.
        if host not in (f"{HOST}:{port}", f"localhost:{port}"):
            self._refuse(403, "The board only answers at its own address on this computer.")
            return False
        if self.headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin"):
            self._refuse(
                403, f"The board does not open from another page. Type {self.server.url} into the address bar."
            )
            return False
        if writes:
            if self.headers.get("Origin") != f"http://{host}":
                self._refuse(403, "The board only takes picks from its own page.")
                return False
            if self.headers.get_content_type() != "application/json":
                self._refuse(415, "The board did not understand that.")
                return False
        return True

    def _answer(self, ask) -> None:
        try:
            with self.server.lock:
                status, answer = ask(self.server.app)
        except (OSError, ValueError, KeyError) as error:
            status, answer = 500, {"error": f"The league's files could not be read or saved: {error}"}
        body = b"" if answer is None else json.dumps(answer).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _refuse(self, status: int, why: str) -> None:
        # Part of the request may still be unread, so the connection cannot be used again.
        self.close_connection = True
        self._send(status, json.dumps({"error": why}).encode("utf-8"), "application/json; charset=utf-8")

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        for name, value in HEADERS.items():
            self.send_header(name, value)
        if status != 204:
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        """Say nothing: a line for each request would bury the board's address."""


def missing_files(files: LeagueFiles) -> list[Path]:
    return [path for path in (files.config, files.derived, files.players) if not path.exists()]


def serve(files: LeagueFiles, command: str, port: int | None = None, open_browser: bool = True) -> None:
    """Serve the board until Ctrl+C. Without a port it takes the usual one, or any free one."""
    app = BoardApp(files, command)
    try:
        server = BoardServer(app, USUAL_PORT if port is None else port)
    except OSError:
        if port is not None:
            raise
        server = BoardServer(app, 0)
    print(f"The board is at {server.url}")
    print("It answers this computer only. Press Ctrl+C here to close it.", flush=True)
    if open_browser:
        # Some browsers only hand control back once they are closed.
        threading.Thread(target=webbrowser.open, args=(server.url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBoard closed. Your draft is saved.")
    finally:
        server.server_close()
