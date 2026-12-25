"""Runs a program that opens the draft board, the way a person starts it, and talks to its page."""

from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
from pathlib import Path


class OpenBoard:
    """The board while its program runs. Use it in a with statement, so the program always stops."""

    def __init__(self, program: Path, *options: str):
        self._process = subprocess.Popen(
            [sys.executable, str(program), *options, "--no-browser", "--port", "0"],
            cwd=str(program.parent), env={**os.environ, "PYTHONUTF8": "1"},
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8",
        )
        self.printed = ""
        for line in self._process.stdout:
            self.printed += line
            address = re.search(r"http://127\.0\.0\.1:(\d+)/", line)
            if address:
                self.port = int(address[1])
                return
        self.close()
        raise AssertionError(f"The board did not start:\n{self.printed}")

    def __enter__(self) -> "OpenBoard":
        return self

    def __exit__(self, *error) -> None:
        self.close()

    def close(self) -> None:
        self._process.terminate()
        self._process.wait(timeout=10)
        self._process.stdout.close()

    def ask(self, method: str, path: str, body: dict | None = None, **headers: str) -> tuple[int, bytes]:
        """Send one request with exactly these headers, as any website or program could."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            sent = {name.replace("_", "-"): value for name, value in headers.items()}
            connection.request(method, path, json.dumps(body) if body else None, sent)
            answer = connection.getresponse()
            return answer.status, answer.read()
        finally:
            connection.close()

    def board(self) -> dict:
        """What the page shows now."""
        status, body = self.ask("GET", "/api/board", Sec_Fetch_Site="same-origin")
        assert status == 200, body
        return json.loads(body)

    def own_headers(self) -> dict:
        """What a browser adds when the board's own page sends an action."""
        return {
            "Content_Type": "application/json",
            "Origin": f"http://127.0.0.1:{self.port}",
            "Sec_Fetch_Site": "same-origin",
        }

    def click(self, action: str, **details) -> dict:
        """Do what a button on the page does, and return what the page shows next."""
        request = {"action": action, "version": self.board()["version"], **details}
        status, body = self.ask("POST", "/api/board", request, **self.own_headers())
        assert status == 200, body
        return json.loads(body)["board"]
